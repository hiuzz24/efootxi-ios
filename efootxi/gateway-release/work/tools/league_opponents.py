"""Use official current club slots and highest eligible existing other cards.

CPU references never enter owned inventory. Each prepared My League match
keeps its complete response; later catalogue/weekly changes affect new matches.
No AI Division or Sprint roster entry point calls this module.
"""
from __future__ import annotations

import copy
import json

import coach_affiliations
import cpu_coach_metadata
import cup_opponent_bindings as binding
import league_cup_cards
import official_weekly
import player_teams
import ziru_data


class NativeRosterFallback(binding.BindingError):
    pass


class NativeCoachUnavailable(NativeRosterFallback):
    pass


def _rows(conn, people):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone():
        return []
    marks = ','.join('?' for _ in people)
    query = ('SELECT card_id,payload,card_type,subtype FROM managed_cards '
             'WHERE (CAST(card_id AS INTEGER) & 262143) IN ('+marks+')')
    return [dict(card_id=str(cid), payload=json.loads(raw), kind=kind, subtype=subtype)
            for cid, raw, kind, subtype in conn.execute(query, sorted(people))]


def _blocked(conn):
    result = set()
    for table in ('efootxi_pending_cards', 'efootxi_selected_pending', 'efootxi_weekly_card_staging'):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            result.update(str(row[0]) for row in conn.execute('SELECT card_id FROM '+table))
    return result


def build(conn, team_id, *, mode='MYLEAGUE'):
    """Build only from validated source data; never substitute another club."""
    if type(team_id) is not int or team_id <= 0:
        raise binding.BindingError('invalid_league_opponent_team')
    if mode not in league_cup_cards.MODES:
        raise binding.BindingError('unsupported_official_roster_mode')
    if team_id == 6057:
        # Existing project custom team; retain its native roster unchanged.
        raise NativeRosterFallback('project_custom_team_keeps_its_native_roster')
    rosters = official_weekly.rosters()
    key = str(team_id)
    roster = rosters['teams'].get(key)
    national = mode in league_cup_cards.NATIONAL_MODES
    if not roster or roster.get('national') is not national:
        raise binding.BindingError('official_league_club_roster_unavailable')
    country = None
    if national:
        country = official_weekly.coherent('cup-editions.json').get('country_by_team', {}).get(key)
        if type(country) is not int or country <= 0:
            raise binding.BindingError('verified_national_country_missing')
    tactics = official_weekly.coherent('ai-native-tactics.json.gz')
    if (tactics.get('verification', {}).get('structure_validated') is not True
            or tactics.get('verification', {}).get('fixture_coordinate_encoding_corroborated') is not True):
        raise binding.BindingError('unreviewed_league_tactics')
    geometry = tactics.get('teams', {}).get(key)
    if geometry is None:
        raise binding.BindingError('official_league_tactics_unavailable')
    metadata = official_weekly.coherent('cup-card-metadata.json.gz')
    # Only the existing native structural wrapper is reused. All players,
    # captain, coordinates, coach and references are reconstructed below.
    templates = official_weekly.document('ai-opponent-template.json.gz')
    if templates.get('source', {}).get('native_sha256') != rosters['source']['native_sha256']:
        raise binding.BindingError('league_opponent_native_template_engine_mismatch')
    template = templates.get('template')
    if not isinstance(template,dict):
        raise binding.BindingError('reviewed_league_opponent_template_unavailable')
    coach_id = int(roster['native_coach_id'])
    coaches = official_weekly.document('efootxi-coach-shop.json.gz')
    coach = next((row['payload'] for row in coaches.get('coaches', [])
                  if row['payload']['coach_id']['id'] == coach_id), None)
    current = official_weekly.coherent('ai-native-coaches.json.gz')
    native = current.get('coaches', {}).get(str(coach_id), {}).get('payload')
    if (current.get('verification', {}).get('all_official_default_coaches') is not True
            or not isinstance(native,dict) or native.get('coach_id')!={'id':coach_id,'serial':0}):
        raise NativeCoachUnavailable('exact_current_native_coach_unavailable')
    if coach is None:
        coach = copy.deepcopy(native)
    else:
        coach = copy.deepcopy(coach)
        coach.update({field:copy.deepcopy(native[field]) for field in cpu_coach_metadata.FIELDS})
    if coach is None:
        raise NativeCoachUnavailable('exact_league_coach_unavailable')
    # Current raw metadata is independent of the earlier shop snapshot and
    # of the dated CPU correction sidecars used by existing cup defaults.
    coach = coach_affiliations.apply(coach)
    coach['initial_base_team_id'] = team_id
    retained=official_weekly.coherent('ai-preserved-native-cards.json.gz')
    if (retained.get('verification',{}).get('exact_formal_records_present_in_candidate') is not True
            or retained.get('verification',{}).get('exact_native_presence_index') is not True):
        raise binding.BindingError('retained_native_cards_not_reviewed')
    cards = dict(retained['cards']);cards.update(metadata['cards'])
    for cid in retained['absent_official_card_ids']:cards.pop(cid,None)
    people = {int(cid) & league_cup_cards.PERSON_MASK for cid in roster['player_ids']}
    selector = league_cup_cards.Selector(_rows(conn, people), native_card_ids=cards,
        national_team_ids=player_teams.NATIONAL_TEAM_IDS, blocked_ids=_blocked(conn),
        native_national_cards=[cid for cid, row in cards.items() if row.get('national_theme') is True])
    choices = selector.plan(mode, team_id, roster['player_ids'],country_id=country)
    names = ziru_data.team_names().get(key) or {}
    row = binding.build_team_binding(team_id, mode='UCL' if mode=='MYLEAGUE' else mode, roster=roster, choices=choices, tactics=geometry,
        base_players=rosters['base_players'], selector=selector, coach=coach,
        template=template, affiliation_resolver=player_teams.card_base_teams,
        display_name=ziru_data.team_label(team_id), short_name=names.get('short', ''))
    return copy.deepcopy(row['opponent']), dict(
        cpk_sha256=rosters['source']['cpk_sha256'],
        card_choices=row['card_choices'], native_coach_id=str(coach_id),
        native_binding_provenance=copy.deepcopy(row['provenance']),
        payload_sha256=binding.digest(row['opponent']),
        source='official_current_slots_highest_existing_eligible_other_card',
        device_verified=False)


def start_squad(opponent):
    squad = copy.deepcopy(opponent['squad_data'])
    squad['team_id'] = opponent['team_data']['base_team_id']
    squad['player_list'] = copy.deepcopy(opponent['player_list'])
    squad['coach'] = copy.deepcopy(opponent['coach_data'])
    return squad
