"""Current-XI profiles for the single project AI model; no roster selection.

Only My League/the cups may consume the reviewed highest-existing-card cup
bindings. Sprint keeps its own roster policy and uses an explicit actual
payload, or the official base-roster reference. AI Division is not touched.
No missing team receives an invented 60/70/80 or an ID-derived strength.
All provenance here is internal; it must not become a player-facing label.
"""
from __future__ import annotations

import copy
from functools import lru_cache
import gzip
import json
from pathlib import Path
import sqlite3

import coach_catalog
import match_simulation

DATA = Path(__file__).resolve().parents[2]/'outputs/reference'
BASE = DATA/'ai-base-match-profiles.json.gz'
ROSTERS = DATA/'ai-official-rosters.json.gz'
BINDINGS = DATA/'cup-opponent-bindings.json.gz'
CARDS = DATA/'cup-card-metadata.json.gz'
COACHES = DATA/'efootxi-coach-shop.json.gz'
PERSON_MASK = (1 << 18)-1
UPGRADED_ROSTER_MODES = frozenset(('MY_LEAGUE', 'UCL', 'WORLD_CUP', 'EURO'))


class ProfileUnavailable(ValueError):
    pass


@lru_cache(maxsize=6)
def _read_cached(path, modified, size):
    if size > 16*1024**2:
        raise ProfileUnavailable('ai_profile_source_compressed_limit')
    with gzip.open(path, 'rb') as stream:
        raw = stream.read(64*1024**2+1)
    if len(raw) > 64*1024**2:
        raise ProfileUnavailable('ai_profile_source_expanded_limit')
    result = json.loads(raw)
    if not isinstance(result, dict) or result.get('schema') != 1:
        raise ProfileUnavailable('ai_profile_source_schema')
    return result


def _document(path):
    try:
        if path == ROSTERS:
            import official_weekly
            if path.parent == official_weekly.DATA:
                return official_weekly.rosters()
        stat = path.stat()
        return _read_cached(str(path), stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, TypeError) as error:
        raise ProfileUnavailable('ai_profile_source_unavailable:'+path.name) from error


def _identity(player):
    value = player.get('gameplayer_id')
    if not isinstance(value, dict) or any(type(value.get(key)) is not int for key in ('id', 'serial')):
        raise ProfileUnavailable('ai_profile_player_identity')
    return value['id'], value['serial']


def _grade(conn, card_id, kind=None, weekly=None):
    """Read-only weekly projection with exact-person user rules taking priority."""
    import official_weekly
    return official_weekly.effective_grade(card_id, kind=kind, weekly=weekly or {}, conn=conn)


def _kinds(conn, players):
    if conn is None:
        return {}
    ids = [str(_identity(player)[0]) for player in players]
    if not ids:
        return {}
    try:
        return {int(cid): ('BIG_TIME' if ''.join(c for c in str(subtype).lower() if c.isalnum())
                          in ('bt', 'bigtime') else kind) for cid, kind, subtype in conn.execute(
            'SELECT card_id,card_type,subtype FROM managed_cards WHERE card_id IN ('+','.join('?' for _ in ids)+')', ids)}
    except sqlite3.OperationalError as error:
        if 'no such table' not in str(error):
            raise
        return {}


def _weekly():
    # Recovered current official data takes precedence; no historical live-
    # data baseline is silently overlaid onto the new weekly snapshot.
    if ROSTERS.is_file():
        import official_weekly
        return official_weekly.grades()
    return _document(CARDS).get('weekly_grades', {}) if CARDS.is_file() else {}


def _coach_rating(coach):
    # Project expertise uses the best actual tactical proficiency; this is
    # the same convention as the cups, not a native manager modifier claim.
    ratings = [coach[key] for key in coach_catalog.TACTICS
               if type(coach.get(key)) in (int, float) and 0 <= coach[key] <= 100]
    return max(ratings) if ratings else None


def from_players(players, gameplan, *, coach=None, wrappers=None,
                 weekly_conditions=None, spirit=None, conn=None, estimate_spirit=False, sprint=False):
    """Profile actual order/roles; bench comes only from the actual plan.

    Weekly conditions are a separate, caller-filtered mapping by full card ID
    or native person ID. Current wrapper.condition strings are *not* A-E.
    ``spirit`` is explicitly normalized 0..100, never a schedule display value.
    """
    try:
        if not isinstance(players, list) or not 11 <= len(players) <= 40:
            raise ProfileUnavailable('ai_profile_incomplete_players')
        order = gameplan['match_plan_settings']['order']
        if not isinstance(order, list) or len(order) < 11:
            raise ProfileUnavailable('ai_profile_missing_order')
        selected = [value for value in order if value != 255]
        if (any(type(value) is not int or not 0 <= value < len(players) for value in selected)
                or len(set(selected)) != len(selected) or len(selected) < 11
                or 255 in order[:11]):
            raise ProfileUnavailable('ai_profile_invalid_actual_order')
        formation = next(row for row in gameplan['formation'] if row.get('use_multi_formation') == 'NO')
        positions = formation['formation_offensive']
        if not isinstance(positions, list) or len(positions) != 11:
            raise ProfileUnavailable('ai_profile_missing_actual_roles')
        roles = [position['role'] for position in positions]
        ordered = [players[index] for index in selected]
        if len({_identity(player) for player in ordered}) != len(ordered):
            raise ProfileUnavailable('ai_profile_duplicate_player_identity')
        fatigue = None
        if wrappers is not None:
            mapping = {_identity(row['gameplayer']): row for row in wrappers}
            fatigue = [mapping.get(_identity(player), {}).get('stamina') for player in ordered]
        weekly = _weekly() if weekly_conditions is None else weekly_conditions
        if not isinstance(weekly, dict):
            raise ProfileUnavailable('ai_profile_invalid_weekly_mapping')
        kinds = _kinds(conn, ordered)
        conditions = [_grade(conn, _identity(player)[0], kinds.get(_identity(player)[0]), weekly)
                      for player in ordered]
        parameters = [player['parameters'] for player in ordered]
        coach_rating = _coach_rating(coach or {})
        if estimate_spirit:
            import ml_synergy
            spirit = ml_synergy.opponent_value(parameters, roles, coach_rating)
        result = match_simulation.profile(parameters, roles=roles,
            conditions=conditions, stamina=fatigue, coach_rating=coach_rating, spirit=spirit)
        if sprint or estimate_spirit:
            import ml_synergy
            result = ml_synergy.with_cohesion(result, parameters, roles, spirit)
        return result
    except (KeyError, TypeError, StopIteration, ValueError) as error:
        if isinstance(error, ProfileUnavailable):
            raise
        raise ProfileUnavailable('ai_actual_lineup_profile_unavailable:'+str(error)) from error


def from_opponent(payload, *, weekly_conditions=None, spirit=None, conn=None, estimate_spirit=False):
    try:
        return from_players(payload['player_list'], payload['squad_data']['squad_gameplan'],
                            coach=payload.get('coach_data'), weekly_conditions=weekly_conditions,
                            spirit=spirit, conn=conn, estimate_spirit=estimate_spirit)
    except (KeyError, TypeError) as error:
        raise ProfileUnavailable('ai_actual_opponent_payload_incomplete') from error


def _base_lineup(team_key, source, *, sprint=False):
    rosters = _document(ROSTERS)
    if rosters.get('source', {}).get('cpk_sha256') != source.get('source', {}).get('cpk_sha256'):
        raise ProfileUnavailable('ai_base_profile_snapshot_version_mismatch')
    try:
        roster = rosters['teams'][team_key]
        evidence = source['lineup_evidence'][team_key]
        ids = [str(pid) for pid in roster['player_ids']]
        if ids != evidence['player_ids']:
            raise ProfileUnavailable('ai_base_profile_assignment_mismatch')
        parameters = [rosters['base_players'][pid]['parameters'] for pid in ids]
        coach = {}
        if COACHES.is_file():
            cid = str(roster.get('native_coach_id'))
            coach = next((row['payload'] for row in _document(COACHES).get('coaches', [])
                          if str(row['payload']['coach_id']['id']) == cid), {})
        if sprint and not coach:
            import cpu_coaches
            cid = roster.get('native_coach_id')
            if cid and cpu_coaches.DATA.is_file():
                cpk_sha = rosters['source']['cpk_sha256']
                if cpu_coaches.load_data()['source']['cpk_sha256'] == cpk_sha:
                    coach = cpu_coaches.resolve(cid, cpk_sha) or {}
        return ids, parameters, evidence['roles'], _coach_rating(coach)
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, ProfileUnavailable):
            raise
        raise ProfileUnavailable('ai_base_current_snapshots_unavailable:'+team_key) from error


def sprint_lineup(team_id):
    """Use the same verified original lineup for Sprint's AI stats and profile."""
    return _base_lineup(str(team_id), _document(BASE), sprint=True)


def team_profile(team_id, *, mode, actual=None, weekly_conditions=None, conn=None):
    """Prefer an explicit real payload; preserve each mode's roster policy."""
    if type(team_id) is not int or team_id <= 0:
        raise ProfileUnavailable('ai_profile_invalid_team_id')
    if actual is not None:
        return from_opponent(actual, weekly_conditions=weekly_conditions, conn=conn,
                             estimate_spirit=mode == 'SPRINT')
    if mode == 'MY_LEAGUE' and conn is not None:
        import league_opponents
        try:
            payload, _ = league_opponents.build(conn, team_id)
        except league_opponents.NativeRosterFallback:
            pass  # Same native/default roster fallback as the match endpoint.
        else:
            return from_opponent(payload, weekly_conditions=weekly_conditions, conn=conn)
    key = str(team_id)
    if mode in UPGRADED_ROSTER_MODES and BINDINGS.is_file():
        source = _document(BINDINGS)
        row = source.get('teams', {}).get(key)
        if row and all(row.get(flag) is True for flag in
                       ('official_roster_verified', 'native_tactics_verified', 'schema_validated')):
            return from_opponent(row['opponent'], weekly_conditions=weekly_conditions, conn=conn)
    source = _document(BASE)
    if source.get('model_id') != match_simulation.POLICY['id']:
        raise ProfileUnavailable('ai_profile_model_version_mismatch')
    value = source.get('profiles', {}).get(key)
    if value is None:
        raise ProfileUnavailable('ai_team_profile_unavailable:'+key)
    if ROSTERS.is_file():
        ids, parameters, roles, coach_rating = _base_lineup(key, source, sprint=mode == 'SPRINT')
        weekly = _weekly() if weekly_conditions is None else weekly_conditions
        conditions = [_grade(conn, int(pid), weekly=weekly) for pid in ids]
        spirit = None
        if mode == 'SPRINT':
            import ml_synergy
            spirit = ml_synergy.opponent_value(parameters, roles, coach_rating)
        result = match_simulation.profile(parameters, roles=roles, conditions=conditions,
                                          coach_rating=coach_rating, spirit=spirit)
        return (ml_synergy.with_cohesion(result, parameters, roles, spirit)
                if mode == 'SPRINT' else result)
    if mode == 'SPRINT':
        raise ProfileUnavailable('sprint_cohesion_needs_actual_snapshots:'+key)
    if weekly_conditions is not None or conn is not None:
        raise ProfileUnavailable('base_profile_needs_current_snapshots_to_apply_live_rules:'+key)
    # A profile is immutable source data to callers; never add fatigue or a
    # different coach to a cached base value without its actual snapshots.
    return copy.deepcopy(value)


def fixture_results(state, fixture, *, mode, conn=None):
    """Freeze one round's other-AI scores; played/cached scores always win.

    Unmarked 0:0 in a generated schedule is a pending placeholder. A real
    0:0 must have a played/cache/explicit result marker. Nonzero legacy
    schedule scores are preserved; no result is resampled after data updates.
    The caller persists the state in its existing transaction.
    """
    saved = state.get('played', {}).get(str(fixture['fixture']))
    if saved:
        return copy.deepcopy(saved['matches'])
    rows = copy.deepcopy(fixture['match_list'])
    signature = [[row['home_team_id'], row['away_team_id']] for row in rows]
    key = str(fixture['fixture'])
    cache = state.get('_ai_fixture_results', {})
    cached = cache.get(key)
    scope = json.dumps([mode, state['competition_id'], state['team_id'], state['season'], signature],
                       separators=(',', ':'))
    if cached is None and conn is not None:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_ai_fixture_results'").fetchone():
            row = conn.execute('SELECT result FROM efootxi_ai_fixture_results WHERE scope=? AND fixture=?',
                               (scope, fixture['fixture'])).fetchone()
            cached = json.loads(row[0]) if row else None
    if cached is not None:
        if (cached.get('season') != state['season'] or cached.get('schedule') != signature
                or cached.get('mode') != mode):
            raise ProfileUnavailable('ai_fixture_cache_schedule_mismatch')
        return copy.deepcopy(cached['matches'])
    for index, row in enumerate(rows):
        h, a = row['home_team_id'], row['away_team_id']
        if state['team_id'] in (h, a):
            # A pending real-user slot is never sent to the simulator.
            continue
        existing = any(row.get(name) in (True, 'YES', 'FINISHED', 'PLAYED')
                       for name in ('is_played', 'is_match_end', 'result_status', '_result_frozen'))
        if existing or row.get('home_goals', 0) != 0 or row.get('away_goals', 0) != 0:
            continue
        home = team_profile(h, mode=mode, conn=conn)
        away = team_profile(a, mode=mode, conn=conn)
        context = dict(id=f'{mode}:{state["competition_id"]}:{state["season"]}:{fixture["fixture"]}:{index}', mode=mode,
            stage='league', needs_extra_time=False, home_team_id=h, away_team_id=a,
            user_team_id=state['team_id'], simulation_scope='ai_v_ai')
        score = match_simulation.simulate(state.get('simulation_seed', 'efootxi-1.6'), context, home, away)
        row.update(home_goals=score['home_goals'], away_goals=score['away_goals'])
    frozen = dict(season=state['season'], mode=mode, schedule=signature,
                  model_id=match_simulation.simulation_policy_id(mode), matches=copy.deepcopy(rows))
    if conn is not None:
        # Keep preview caching outside business state: no change to season
        # progress, points, played ledger or inventory on a menu read.
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_ai_fixture_results('
                     'scope TEXT NOT NULL, fixture INTEGER NOT NULL, result TEXT NOT NULL,'
                     'PRIMARY KEY(scope,fixture))')
        conn.execute('INSERT OR IGNORE INTO efootxi_ai_fixture_results VALUES(?,?,?)',
                     (scope, fixture['fixture'], json.dumps(frozen, separators=(',', ':'))))
        # A concurrent preview may have committed first. Always return the
        # one stored result, even if the data refresh changed during sampling.
        stored = conn.execute('SELECT result FROM efootxi_ai_fixture_results WHERE scope=? AND fixture=?',
                              (scope, fixture['fixture'])).fetchone()
        return copy.deepcopy(json.loads(stored[0])['matches'])
    else:
        state.setdefault('_ai_fixture_results', {})[key] = frozen
    return rows
