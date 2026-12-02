"""Shared CPU card catalogue and exact, eligible cup squads."""
from __future__ import annotations

from collections import defaultdict
import copy
from functools import lru_cache
from itertools import islice
import json
import sqlite3

import club_store
import cup_eligibility
import cup_opponent_bindings as binding
import developed_preview
from league_cup_cards import exact_id
import league_opponents
import managed_card_pool
import native_overall
import native_team_power
from opponent_squad import FORMATION_ROLE_CODES
import pending_cards
from player_identity import lineup_person_id
import player_teams
import recommended_allocation

# Native role order (GK..CF) maps to the separate 147-field aptitude order.
APTITUDE_INDEX = (13, 10, 11, 12, 6, 7, 8, 9, 5, 3, 4, 2, 1)
RESERVE_ROLES = (0, 1, 2, 3, 4, 5, 8, 9, 10, 12, 1, 5)
CPU_AUTO_MEMBER_CHANGE = 3  # Native Very Early setting.
INELIGIBLE_SCORE = -10_000
UNTRAINED_POSITION_PENALTY = 1000
DEFINITION_FIELDS = (('managed_cards', 'fingerprint'),
                     ('efootxi_diy_registry', 'payload_sha256'),
                     ('efootxi_weekly_card_registry', 'payload_sha256'))
DEFINITION_REVISION_TABLE = 'efootxi_cpu_definition_revision'
DEFINITION_ACTIONS = ('INSERT', 'UPDATE', 'DELETE')
DEFINITION_TRIGGER_PREFIX = 'efootxi_ai_'

# Standard menu choices selected for Cup and Division. Lines go from defence
# to attack, with roles within each line ordered from left to right.
BACK_FOUR = ('LB', 'CB', 'CB', 'RB')
BACK_THREE = ('CB', 'CB', 'CB')
MIDFIELD_THREE = ('CMF', 'DMF', 'CMF')
DOUBLE_PIVOT = ('DMF', 'DMF')
FRONT_THREE = ('LWF', 'CF', 'RWF')
TWO_STRIKERS = ('CF', 'CF')
STANDARD_FORMATIONS = {
    '4-4-2': (BACK_FOUR, ('LMF', 'CMF', 'CMF', 'RMF'), TWO_STRIKERS),
    '4-3-3': (BACK_FOUR, MIDFIELD_THREE, FRONT_THREE),
    '4-3-2-1': (BACK_FOUR, MIDFIELD_THREE, ('AMF', 'AMF'), ('CF',)),
    '4-3-1-2': (BACK_FOUR, MIDFIELD_THREE, ('AMF',), TWO_STRIKERS),
    '4-2-3-1': (BACK_FOUR, DOUBLE_PIVOT, ('LMF', 'AMF', 'RMF'), ('CF',)),
    '4-2-1-3': (BACK_FOUR, DOUBLE_PIVOT, ('AMF',), FRONT_THREE),
    '4-1-4-1': (BACK_FOUR, ('DMF',), ('LMF', 'CMF', 'CMF', 'RMF'), ('CF',)),
    '4-1-2-3': (BACK_FOUR, ('DMF',), ('CMF', 'CMF'), FRONT_THREE),
    '3-4-3': (BACK_THREE, ('LMF', 'CMF', 'CMF', 'RMF'), FRONT_THREE),
    '3-2-4-1': (BACK_THREE, DOUBLE_PIVOT, ('LMF', 'AMF', 'AMF', 'RMF'), ('CF',)),
    '3-2-3-2': (BACK_THREE, DOUBLE_PIVOT, ('LMF', 'AMF', 'RMF'), TWO_STRIKERS),
}
LINE_DEPTH = {3: (12, 28, 44), 4: (12, 21, 32, 44)}
LINE_WIDTH = {1: (52,), 2: (39, 65), 3: (29, 52, 75), 4: (16, 40, 64, 88)}


def _standard_geometry(lines):
    geometry = [dict(role=FORMATION_ROLE_CODES['GK'], position_x=3, position_y=52)]
    for depth, line in zip(LINE_DEPTH[len(lines)], lines):
        widths = (16, 52, 88) if line[0] in ('LMF', 'LWF') and len(line) == 3 else LINE_WIDTH[len(line)]
        geometry.extend(dict(role=FORMATION_ROLE_CODES[role], position_x=depth, position_y=width)
                        for role, width in zip(line, widths))
    return geometry


@lru_cache(maxsize=1)
def presets():
    """Return one independent CPU layout for each selected standard formation."""
    return tuple(_standard_geometry(lines) for lines in STANDARD_FORMATIONS.values())


def _geometry(payload):
    plan = payload['squad_data']['squad_gameplan']
    return next(row['formation_offensive'] for row in plan['formation']
                if row['use_multi_formation'] == 'NO')


def _table(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def _definition_signature(conn):
    return tuple((table, conn.execute(
        f"SELECT group_concat(quote(card_id) || ':' || quote({column}), ',') "
        f"FROM (SELECT card_id,{column} FROM {table} ORDER BY card_id)").fetchone()[0])
        for table, column in DEFINITION_FIELDS if _table(conn, table))


def _install_definition_observers(conn, schema_version):
    # The observer belongs to this connection. No tables or triggers are
    # persisted in the save, and a rollback restores its previous revision.
    conn.execute('SAVEPOINT cpu_definitions_watch')
    try:
        conn.execute(f'CREATE TEMP TABLE IF NOT EXISTS {DEFINITION_REVISION_TABLE}('
                     'singleton INTEGER PRIMARY KEY CHECK(singleton=1), schema_version INTEGER,'
                     ' source_schema TEXT, revision BLOB)')
        names = [table for table, _ in DEFINITION_FIELDS]
        placeholders = ','.join('?' for _ in names)
        sources = conn.execute(
            f"SELECT name,rootpage,sql FROM main.sqlite_master WHERE type='table' "
            f'AND name IN ({placeholders}) ORDER BY name', names).fetchall()
        source_schema = json.dumps(sources)
        expected = {(f'{DEFINITION_TRIGGER_PREFIX}{table}_{action.lower()}', table)
                    for table, _, _ in sources for action in DEFINITION_ACTIONS}
        installed = {(name, table) for name, table in conn.execute(
            "SELECT name,tbl_name FROM temp.sqlite_master WHERE type='trigger'")
            if name.startswith(DEFINITION_TRIGGER_PREFIX)}
        previous = conn.execute(f'SELECT source_schema FROM temp.{DEFINITION_REVISION_TABLE} '
                                'WHERE singleton=1').fetchone()
        if previous == (source_schema,) and expected == installed:
            # First entry of a different mode can create match tables. Those
            # schema changes leave the catalogue and its observer unchanged.
            conn.execute(f'UPDATE temp.{DEFINITION_REVISION_TABLE} SET schema_version=? WHERE singleton=1',
                         (schema_version,))
            return
        present = {table for table, _, _ in sources}
        for table in names:
            for action in DEFINITION_ACTIONS:
                name = f'{DEFINITION_TRIGGER_PREFIX}{table}_{action.lower()}'
                conn.execute(f'DROP TRIGGER IF EXISTS temp.{name}')
                if table in present:
                    # A rolled-back edit and a later edit get distinct
                    # tokens, even if their number of changed rows is equal.
                    conn.execute(f'CREATE TEMP TRIGGER {name} AFTER {action} ON main.{table} '
                                 f'BEGIN UPDATE {DEFINITION_REVISION_TABLE} '
                                 'SET revision=randomblob(16) WHERE singleton=1; END')
        conn.execute(f'INSERT OR REPLACE INTO temp.{DEFINITION_REVISION_TABLE} VALUES(1, ?, ?, randomblob(16))',
                     (schema_version, source_schema))
    except sqlite3.Error:
        conn.execute('ROLLBACK TO cpu_definitions_watch')
        raise
    finally:
        conn.execute('RELEASE cpu_definitions_watch')


def _definition_revision(conn):
    schema_version = conn.execute('PRAGMA main.schema_version').fetchone()[0]
    data_version = conn.execute('PRAGMA main.data_version').fetchone()[0]
    statement = f'SELECT schema_version,revision FROM temp.{DEFINITION_REVISION_TABLE} WHERE singleton=1'
    try:
        row = conn.execute(statement).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is None or row[0] != schema_version:
        try:
            _install_definition_observers(conn, schema_version)
        except sqlite3.OperationalError:
            return _definition_signature(conn)
        row = conn.execute(statement).fetchone()
    return data_version, row[1]


class CardPool:
    def __init__(self, conn, catalogue, native_cards, *, base_cards=None):
        self.conn = conn
        self.native_cards = native_cards
        self.base_cards = {} if base_cards is None else base_cards
        self.national_ids = frozenset(catalogue['national_team_ids'])
        self.countries = {int(team): country for team, country in catalogue['country_by_team'].items()}
        self.version = None
        self.cards = {}
        self.by_affiliation = None
        self.team_cards = {}

    def _registered_cards(self, blocked):
        conn = self.conn
        reviewed = {}
        for table in ('efootxi_diy_registry', 'efootxi_weekly_card_registry'):
            if _table(conn, table):
                reviewed.update(conn.execute('SELECT card_id,payload_sha256 FROM ' + table))
        rows = (conn.execute('SELECT card_id,payload,fingerprint FROM managed_cards')
                if _table(conn, 'managed_cards') else ())
        known = set()
        for cid, raw, fingerprint in rows:
            known.add(cid)
            try:
                card_id = exact_id(cid)
            except ValueError:
                continue
            if (cid in blocked or not card_id & binding.PERSON_MASK
                    or (card_id not in self.native_cards and (cid not in reviewed or reviewed[cid] != fingerprint))):
                continue
            try:
                card = managed_card_pool.project_definition(json.loads(raw))
            except (AttributeError, TypeError, ValueError):
                continue
            if _valid_card(card, card_id):
                yield card_id, card
        for payload in managed_card_pool.catalogue_additions(conn, known):
            try:
                card_id = exact_id(payload['gameplayer_id']['id'])
                if card_id not in self.native_cards or str(card_id) in blocked:
                    continue
                card = managed_card_pool.project_definition(payload)
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if _valid_card(card, card_id):
                yield card_id, card

    def _available_cards(self, blocked):
        cards = dict(self.base_cards)
        if self.conn is not None:
            cards.update(self._registered_cards(blocked))
        return {cid: card for cid, card in cards.items() if str(cid) not in blocked}

    def snapshot(self):
        """Read the same exact definitions for Division and Cup before filtering."""
        blocked, version = set(), ()
        if self.conn is not None:
            blocked = pending_cards.ids(self.conn) | league_opponents._blocked(self.conn)
            version = frozenset(blocked), _definition_revision(self.conn)
        if self.version != version:
            self.cards = self._available_cards(blocked)
            self.by_affiliation = None
            self.team_cards = {}
            self.version = version
        return self.version, self.cards

    def _index_affiliations(self, cards):
        by_affiliation = defaultdict(list)
        for card in cards.values():
            club, national = player_teams.card_base_teams(card)
            if club and club not in self.national_ids:
                by_affiliation['club', club].append(card)
            country = player_teams.card_country_id(card) or self.countries.get(national)
            if national in self.national_ids:
                by_affiliation['national', national].append(card)
            if country:
                by_affiliation['country', country].append(card)
        return by_affiliation

    def for_team(self, mode, team):
        _, cards = self.snapshot()
        if self.by_affiliation is None:
            self.by_affiliation = self._index_affiliations(cards)
        team_key = ('club' if mode == 'UCL' else 'national', team)
        if team_key in self.team_cards:
            return self.team_cards[team_key]
        if mode == 'UCL':
            candidates = self.by_affiliation.get(('club', team), ())
        else:
            candidates = [*self.by_affiliation.get(('country', self.countries.get(team)), ()),
                          *self.by_affiliation.get(('national', team), ())]
        eligible = {}
        for card in candidates:
            try:
                cup_eligibility.validate_card(mode, team, card,
                    affiliation_resolver=player_teams.card_base_teams,
                    country_resolver=player_teams.card_country_id,
                    national_team_ids=self.national_ids, country_by_team=self.countries)
            except cup_eligibility.EligibilityError:
                continue
            # The ranking must use the same exact stats and booster IDs the
            # native player converter receives, including legacy repairs.
            cid = card['gameplayer_id']['id']
            projected = club_store.wire_player(card, 'list')
            if _valid_card(projected, cid):
                eligible[cid] = projected
        self.team_cards[team_key] = eligible
        return eligible


def _valid_card(card, card_id):
    identity = card.get('gameplayer_id')
    return (isinstance(identity, dict) and identity.get('id') == card_id
            and identity.get('serial') == 0 and _valid_parameters(card.get('parameters')))


def _valid_parameters(parameters):
    return (isinstance(parameters, list) and len(parameters) == 147
            and all(type(value) is int for value in parameters)
            and 0 <= parameters[0] <= 12 and 100 <= parameters[47] <= 250
            and all(0 <= parameters[index] <= 150 for index in native_overall.PARAMETERS if index != 47))


def position_aptitude(parameters, role):
    return 2 if parameters[0] == role else parameters[APTITUDE_INDEX[role]]


def _training_position(parameters, role):
    return role if position_aptitude(parameters, role) else parameters[0]


@lru_cache(maxsize=4096)
def _trained_parameters(parameters, cap, role):
    return tuple(recommended_allocation.apply_to_parameters(
        parameters, role, developed_preview.budget_of(cap))[0])


@lru_cache(maxsize=32768)
def _strength(parameters, cap, role, coach_90):
    primary = parameters[0]
    if (primary == 0) != (role == 0):
        return INELIGIBLE_SCORE
    if cap > 1:
        parameters = _trained_parameters(parameters, cap, _training_position(parameters, role))
    aptitude = position_aptitude(parameters, role)
    penalty = 0 if aptitude == 2 else 8 if aptitude == 1 else UNTRAINED_POSITION_PENALTY
    adjusted = native_team_power.player_parameters(parameters, coach_90=coach_90)
    return native_overall.rating(adjusted, position=role) - penalty


def _maximum_assignment(scores):
    """Maximum-weight assignment of distinct columns to rows (Hungarian algorithm)."""
    rows, columns = len(scores), len(scores[0])
    if rows > columns:
        raise binding.BindingError('cup_cpu_pool_has_fewer_than_eleven_people')
    row_potential, column_potential = [0] * (rows + 1), [0] * (columns + 1)
    row_at_column, previous = [0] * (columns + 1), [0] * (columns + 1)
    for row in range(1, rows + 1):
        row_at_column[0] = row
        column = 0
        distances, used = [float('inf')] * (columns + 1), [False] * (columns + 1)
        while True:
            used[column] = True
            assigned_row = row_at_column[column]
            delta, next_column = float('inf'), 0
            for other in range(1, columns + 1):
                if used[other]:
                    continue
                cost = -scores[assigned_row - 1][other - 1] - row_potential[assigned_row] - column_potential[other]
                if cost < distances[other]:
                    distances[other], previous[other] = cost, column
                if distances[other] < delta:
                    delta, next_column = distances[other], other
            for other in range(columns + 1):
                if used[other]:
                    row_potential[row_at_column[other]] += delta
                    column_potential[other] -= delta
                else:
                    distances[other] -= delta
            column = next_column
            if not row_at_column[column]:
                break
        while column:
            parent = previous[column]
            row_at_column[column] = row_at_column[parent]
            column = parent
    assignment = [None] * rows
    for column, row in enumerate(row_at_column[1:]):
        if row:
            assignment[row - 1] = column
    return assignment


def _card_score(card, role, coach_90):
    info = card.get('level_info') or {}
    cap = developed_preview.cap_of(card) if info.get('level') == 1 else 1
    return _strength(tuple(card['parameters']), cap, role, coach_90)


def _best(cards, role, coach_90, *, compatible_only=True):
    options = ((_card_score(card, role, coach_90), card) for card in cards
               if not compatible_only or position_aptitude(card['parameters'], role))
    return max(options, key=lambda option: (option[0], -option[1]['gameplayer_id']['id']),
               default=(INELIGIBLE_SCORE, None))


def _starting_players(people, roles, coach_90, *, compatible_only):
    by_role = {role: [_best(cards, role, coach_90, compatible_only=compatible_only)
                     for cards in people.values()] for role in set(roles)}
    candidates = [by_role[role] for role in roles]
    scores = [[score for score, _ in cards] for cards in candidates]
    columns = _maximum_assignment(scores)
    if any(scores[row][column] == INELIGIBLE_SCORE for row, column in enumerate(columns)):
        return None
    return [(row[column][1], role) for row, column, role in zip(candidates, columns, roles)]


def _reserve_players(people, coach_90):
    for role in RESERVE_ROLES:
        if not people:
            return
        score, selected = _best((card for cards in people.values() for card in cards), role, coach_90)
        if score < 0:
            continue
        del people[lineup_person_id(selected['gameplayer_id']['id'])]
        yield selected, role
    while people:
        selected = max((card for cards in people.values() for card in cards),
                       key=lambda card: (_card_score(card, card['parameters'][0], coach_90),
                                         -card['gameplayer_id']['id']))
        del people[lineup_person_id(selected['gameplayer_id']['id'])]
        yield selected, selected['parameters'][0]


def build(template, *, library, team, geometries, seed, coach_90=True):
    """Freeze a position-aware XI and up to twelve reserves for one fixture."""
    people = defaultdict(list)
    for cid, card in sorted(library.items()):
        if not _valid_parameters(card.get('parameters')):
            continue
        people[lineup_person_id(cid)].append(card)
    if len(people) < 11:
        raise binding.BindingError('cup_cpu_pool_has_fewer_than_eleven_people')
    geometry = geometries[seed % len(geometries)]
    roles = [slot['role'] for slot in geometry]
    starters = _starting_players(people, roles, coach_90, compatible_only=True)
    # Small national teams may lack a trained role in this drawn geometry.
    # Retain the native ability to fill the shape while minimizing such slots.
    if starters is None:
        starters = _starting_players(people, roles, coach_90, compatible_only=False)
    if starters is None:
        raise binding.BindingError('cup_cpu_roster_missing_position_group')
    for card, _ in starters:
        del people[lineup_person_id(card['gameplayer_id']['id'])]
    reserves = _reserve_players(people, coach_90)
    selected = [*starters, *islice(reserves, 12)]

    players = []
    for card, role in selected:
        if (card.get('level_info') or {}).get('level') == 1:
            card = developed_preview.developed(card, position=_training_position(card['parameters'], role))
        players.append({key: value for key, value in card.items() if not key.startswith('_')})
    return project_squad(template, players, team, geometry)


def project_squad(template, selected, team, geometry):
    """Build the verified GET opponent payload from projected player copies."""
    roles = [slot['role'] for slot in geometry]
    result = copy.deepcopy(template)
    preferred_numbers = {card['gameplayer_id']['id']: number for card in selected
                         if type(number := card.get('uniform_number')) is int and 1 <= number <= 99}
    reserved = set(preferred_numbers.values())
    used = set()
    available = (number for number in range(1, 100) if number not in reserved)
    players, refs, ids = [], [], []
    for slot, card in enumerate(selected):
        cid = card['gameplayer_id']['id']
        identity = binding.player_identity(team, cid, slot)
        number = preferred_numbers.get(cid)
        if not number or number in used:
            number = next(available)
        used.add(number)
        player = club_store._wire_copy(card)
        player.update(gameplayer_id=identity, uniform_number=number, play_style=player['parameters'][61:63])
        players.append(player)
        refs.append(dict(gameplayer_id=identity.copy(), uniform_number=number))
        ids.append(cid)
    result['player_list'] = players
    squad = result['squad_data']
    squad['player_list'] = refs
    captain = next(slot for slot, role in enumerate(roles) if role != 0)
    assignments = [dict(slot=slot, captain=slot == captain) for slot in range(len(players))]
    coach = result['coach_data']
    gameplan = binding._gameplan(template, geometry, assignments, coach)
    gameplan['match_plan_settings']['auto_member_change'] = CPU_AUTO_MEMBER_CHANGE
    squad['squad_gameplan'] = gameplan
    binding.validate_payload(result, team, ids, coach['coach_id']['id'])
    return result
