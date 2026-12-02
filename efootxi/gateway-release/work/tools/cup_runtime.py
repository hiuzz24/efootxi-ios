"""Connect cup services to the local store through reviewed read-only inputs."""
from __future__ import annotations

import copy
from functools import lru_cache
import gzip
import json
from pathlib import Path

import cup_eligibility
import cup_defaults
import cpu_coach_metadata
from coach_catalog import TACTICS
from cup_service import CupError, CupService, SimulationUnavailable, fingerprint


DATA = Path(__file__).resolve().parents[2]/'outputs/reference'
MAX_BINDING_BYTES = 32*1024**2
CPU_STYLE_COUNT = len(TACTICS)
CPU_STYLE_RATINGS = dict.fromkeys(TACTICS, 90)
CPU_LINEUP_REVISION = 5
DEFAULT_LINEUP_REVISION = 1


@lru_cache(maxsize=1)
def _base_catalogue():
    document = json.loads((DATA/'cup-editions.json').read_text('utf8'))
    if document.get('schema') != 1:
        raise CupError('unreviewed_cup_catalogue')
    return document


@lru_cache(maxsize=1)
def catalogue():
    document = copy.deepcopy(_base_catalogue())
    for tid in _checked_project_rows():
        # Runtime readiness is a private projection. The official native
        # assignment evidence remains false for a project-created squad.
        document['registry'][tid]['match_roster_available'] = True
    import cup_ucl_defaults
    defaults=DATA/'cup-ucl-defaults.json.gz'
    if defaults.is_file():
        document = cup_ucl_defaults.apply(document, _official_bindings(), path=defaults)
    # The native team IDs remain the competition keys. Use the reviewed UEFA
    # labels for replacement choices and the full name for a published seat.
    ucl_names = {str(row['id']): row['name'] for row in document['editions']['UCL']['teams']
                 if row['id'] is not None and row.get('name')}
    for tid, team in document['registry'].items():
        label = ucl_names.get(tid) or team.get('uefa_club_name')
        if label:
            team['name'] = label
    return document


def ucl_display_names(document):
    names = {int(tid): row['name'] for tid, row in document['registry'].items()
             if row.get('uefa_club_name') and 'UCL' in row.get('eligible_modes', [])}
    names.update({row['id']: row['name'] for row in document['editions']['UCL']['teams']
                  if row['id'] is not None and row.get('name')})
    return names


def _compressed(path):
    with gzip.open(path, 'rb') as stream:
        raw = stream.read(MAX_BINDING_BYTES+1)
    if len(raw) > MAX_BINDING_BYTES:
        raise CupError('cup_binding_size_limit')
    return json.loads(raw)


@lru_cache(maxsize=1)
def card_document():
    document = _compressed(DATA/'cup-card-metadata.json.gz')
    if (document.get('schema') != 1
            or document.get('source', {}).get('cpk_sha256') != catalogue()['source']['cpk_sha256']):
        raise CupError('cup_card_metadata_version_mismatch')
    return document


@lru_cache(maxsize=1)
def card_metadata():
    import official_weekly
    retained=official_weekly.coherent('ai-preserved-native-cards.json.gz')
    if (retained.get('verification',{}).get('exact_formal_records_present_in_candidate') is not True
            or retained.get('verification',{}).get('exact_native_presence_index') is not True):
        raise CupError('retained_native_cards_not_reviewed')
    result={int(cid):row for cid,row in retained['cards'].items()}
    result.update({int(cid): row for cid, row in card_document()['cards'].items()})
    for cid in retained['absent_official_card_ids']:result.pop(int(cid),None)
    return result


@lru_cache(maxsize=1)
def _native_cpu_cards():
    """Join exact native parameters and affiliations by complete card ID."""
    import official_weekly

    official = official_weekly.rosters()
    document = card_document()
    if document['source']['player_table_sha256'] != official['source']['tables']['Player.bin']['sha256']:
        raise CupError('cup_base_card_metadata_version_mismatch')
    native = card_metadata()
    cards = {}
    for cid, row in official['base_players'].items():
        card_id = int(cid)
        if card_id not in native:
            continue
        entry = document['cards'][cid]
        cards[card_id] = dict(gameplayer_id=dict(id=card_id, serial=0), parameters=row['parameters'],
            initial_base_team_id=entry['initial_base_team_id'],
            initial_base_national_team_id=entry['initial_base_national_team_id'],
            _nation_id=entry['_nation_id'])
    return cards


def _cpu_pool(conn):
    from cup_cpu_lineup import CardPool

    return CardPool(conn, catalogue(), card_metadata(), base_cards=_native_cpu_cards())


def cpu_card_pool(logic):
    pool = getattr(logic, '_cpu_card_pool', None)
    if pool is None or pool.conn is not logic.conn:
        pool = logic._cpu_card_pool = _cpu_pool(logic.conn)
    return pool


@lru_cache(maxsize=1)
def _offline_cpu_pool():
    return _cpu_pool(None)


@lru_cache(maxsize=1)
def _official_bindings():
    path = DATA/'cup-opponent-bindings.json.gz'
    if not path.is_file():
        raise CupError('cup_opponent_bindings_not_ready')
    document = _compressed(path)
    if (document.get('schema') != 1
            or document.get('source', {}).get('cpk_sha256') != _base_catalogue()['source']['cpk_sha256']
            or not isinstance(document.get('teams'), dict)):
        raise CupError('cup_opponent_binding_version_mismatch')
    return document


@lru_cache(maxsize=1)
def project_bindings():
    path = DATA/'cup-project-bindings.json.gz'
    if not path.is_file():
        return None
    document = _compressed(path)
    if (document.get('schema') != 1 or type(document.get('runtime_enabled')) is not bool
            or document.get('source', {}).get('cpk_sha256') != _base_catalogue()['source']['cpk_sha256']
            or not isinstance(document.get('teams'), dict)):
        raise CupError('cup_project_binding_version_mismatch')
    return document


@lru_cache(maxsize=1)
def _checked_project_rows():
    addon = project_bindings()
    if addon is None or addon['runtime_enabled'] is not True:
        return {}
    official, source = _official_bindings(), _base_catalogue()
    result = {}
    for tid, row in addon['teams'].items():
        if (not isinstance(tid, str) or not tid.isascii() or not tid.isdecimal()
                or tid != str(int(tid)) or not 0 < int(tid) < 2**63):
            raise CupError('invalid_cup_project_team_identity')
        if tid in official['teams']:
            raise CupError('cup_project_binding_overrides_official')
        if tid not in source.get('registry', {}):
            raise CupError('cup_project_team_not_in_registry')
        if (not _reviewed_binding(row, 'UCL')
                or row.get('source_kind') != 'project_cup_club_theme_squad'
                or row.get('official_roster_verified') is not False
                or row.get('official_default_roster') is not False
                or row.get('roster_verified') is not True):
            raise CupError('cup_project_binding_not_reviewed')
        payload = row.get('opponent')
        if (not isinstance(payload, dict)
                or row.get('provenance', {}).get('payload_sha256') != fingerprint(payload)):
            raise CupError('cup_project_payload_changed')
        result[tid] = copy.deepcopy(row)
    return result


@lru_cache(maxsize=1)
def bindings():
    official = _official_bindings()
    addon = _checked_project_rows()
    if not addon:
        return official
    result = copy.deepcopy(official)
    result['teams'].update(copy.deepcopy(addon))
    result['project_source'] = copy.deepcopy(project_bindings()['source'])
    result['project_runtime_scope'] = 'local_source_candidate_not_device_verified'
    return result


def _validated_plan(conn, mode, team, plan, *, check_affiliation=True):
    if not isinstance(plan, dict) or not isinstance(plan.get('squad_data'), dict):
        raise CupError('cup_game_plan_required')
    squad = plan['squad_data']
    if not isinstance(squad.get('squad_gameplan'), dict) or not squad['squad_gameplan']:
        raise CupError('cup_game_plan_required')
    import club_store as store
    from player_teams import card_base_teams, card_country_id
    import myleague_plan
    source = catalogue()
    loan = _loan_bundle(conn, mode, team)
    for selection in squad.get('player_list') or []:
        if not isinstance(selection, dict):
            continue  # Full structural error belongs to validate_squad below.
        ref = selection.get('gameplayer_id')
        if not isinstance(ref, dict):
            continue
        frozen = cup_defaults.loan_player(loan, ref.get('id'), ref.get('serial'))
        if frozen is not None:
            cup_defaults.check_selection(selection, frozen)
    checked = cup_eligibility.validate_squad(mode, team, squad.get('player_list'),
        resolve_owned=lambda cid, serial: _resolved_player(conn, loan, cid, serial),
        affiliation_resolver=card_base_teams, country_resolver=card_country_id,
        national_team_ids=source['national_team_ids'],
        country_by_team={int(key): value for key, value in source['country_by_team'].items()},
        check_affiliation=check_affiliation)
    coach = _exact_coach(conn, squad.get('coach'), loan=loan)
    if not coach:
        raise CupError('cup_coach_not_owned')
    # These are private projections of exact frozen loans or owned copies.
    # Neither source is trained, acquired, replaced or updated here.
    entries = []
    for row in checked:
        entry = store.wire_player(row['payload'], 'list')
        shirt = squad['player_list'][row['slot']].get('uniform_number')
        if shirt is not None:
            if type(shirt) is not int or not 1 <= shirt <= 256:
                raise CupError('invalid_cup_uniform_number')
            entry['uniform_number'] = shirt
        entries.append(entry)
    myleague_plan.gameplan_for_entries(squad, entries)
    return entries


def _loan_bundle(conn, mode, team):
    if conn is None or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cup_competitions'").fetchone():
        return None
    row = conn.execute('SELECT document FROM cup_competitions WHERE mode=?', (mode,)).fetchone()
    return cup_defaults.checked_bundle(json.loads(row[0]), mode, team) if row else None


def _resolved_player(conn, loan, cid, serial):
    import club_store as store
    player = cup_defaults.loan_player(loan, cid, serial)
    if player is None:
        return store.player_by_key(conn, cid, serial)
    # Current national default assignments have already been reviewed as the
    # selected country's roster. Wire entries omit private Country.bin IDs;
    # expose that saved provenance only on this exact loan response copy.
    country = loan.get('country_id')
    if country is not None:
        if player.get('_nation_id') not in (None, country):
            raise CupError('cup_default_country_conflict')
        player['_nation_id'] = country
    return player


def _exact_coach(conn, selection, *, loan=None):
    import club_store as store
    if isinstance(selection, list):
        if len(selection) != 1:
            return None
        selection = selection[0]
    identity = selection.get('coach_id') if isinstance(selection, dict) else None
    if (not isinstance(identity, dict) or set(identity) != {'id', 'serial'}
            or any(type(identity[key]) is not int or not 0 < identity[key] < 2**63
                   for key in ('id', 'serial'))):
        return None
    if loan and loan['coach'].get('coach_id') == identity:
        cup_defaults.check_selection(selection, loan['coach'], 'coach_id')
        return copy.deepcopy(loan['coach'])
    # Ordinary legacy responses allow ID-only manager recovery. Cup plans
    # require the actual owned copy and must not manufacture a new serial.
    return next((copy.deepcopy(coach) for coach in store.coaches(conn)
                 if coach.get('coach_id') == identity), None)


def _normalize_plan(conn, mode, team, plan):
    if not isinstance(plan, dict) or not isinstance(plan.get('squad_data'), dict):
        raise CupError('cup_game_plan_required')
    coach = _exact_coach(conn, plan['squad_data'].get('coach'), loan=_loan_bundle(conn, mode, team))
    if not coach:
        raise CupError('cup_coach_not_owned')
    result = copy.deepcopy(plan)
    result['squad_id'] = cup_defaults.SQUAD_IDS[mode]
    result['squad_data']['coach'] = copy.deepcopy(coach)
    return result


def _reviewed_binding(row, mode):
    if (not isinstance(row, dict) or row.get('match_binding_ready') is not True
            or row.get('schema_validated') is not True
            or row.get('native_tactics_verified') is not True
            or row.get('selected_card_rule') != 'highest_existing_eligible_overall'
            or not isinstance(row.get('allowed_modes'), (list, tuple))
            or mode not in row['allowed_modes']):
        return False
    official = row.get('official_roster_verified') is True
    project = (mode == 'UCL' and row.get('source_kind') == 'project_cup_club_theme_squad'
               and row.get('roster_verified') is True
               and row.get('official_roster_verified') is False
               and row.get('official_default_roster') is False)
    return official or project


def _binding(mode, team, *, conn=None):
    row = bindings().get('teams', {}).get(str(team))
    if not _reviewed_binding(row, mode):
        raise CupError('cup_team_match_data_not_ready')
    if mode=='WORLD_CUP' and int(team)==50:
        # The user's default loan keeps the exact authored 2022 team.
        import argentina_2022
        projected=copy.deepcopy(row)
        payload=argentina_2022.world_cup_opponent(row['opponent'])
        projected.update(opponent=payload,source_kind='project_authored_argentina_2022',
            official_default_roster=False,official_roster_verified=False)
        projected['card_choices']=[dict(slot=i,selected_card_id=str(p['gameplayer_id']['id']),
            choice='user_selected_exact_diy_team')for i,p in enumerate(payload['player_list'])]
        projected['provenance']=dict(payload_sha256=fingerprint(payload),
            author_revision=argentina_2022.load_data()['revision'],team_style=1,
            coach_id=str(argentina_2022.COACH_ID),source_kind='project_authored_argentina_2022')
        return _match_binding(projected)
    if (conn is not None and row.get('official_roster_verified') is True
            and conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone()):
        # Only definitions, never owned inventory, select CPU versions. Each
        # competition/default/game subsequently freezes its response copy.
        import league_opponents
        try:
            payload,evidence=league_opponents.build(conn,int(team),mode=mode)
        except ValueError as error:
            raise CupError('current_official_cpu_roster_not_ready') from error
        if evidence['cpk_sha256'] != catalogue()['source']['cpk_sha256']:
            raise CupError('cup_weekly_catalogue_requires_coherent_refresh')
        projected=copy.deepcopy(row)
        projected['opponent']=payload
        projected['card_choices']=evidence['card_choices']
        projected['provenance']=copy.deepcopy(evidence['native_binding_provenance'])
        projected['provenance'].update(payload_sha256=fingerprint(payload),
            runtime_catalogue_selected=True,weekly_cpk_sha256=evidence['cpk_sha256'])
        return _match_binding(projected)
    # Project current native defaults only onto CPU response copies. Existing
    # frozen competition loans, ordinary shops and owned coaches are untouched.
    try:
        coach=cpu_coach_metadata.project(row['opponent']['coach_data'],
                                        catalogue()['source']['cpk_sha256'])
    except (KeyError,ValueError) as error:
        raise CupError('cup_default_coach_metadata_not_ready') from error
    if coach==row['opponent']['coach_data']:
        return _match_binding(row)
    projected=copy.deepcopy(row)
    projected['opponent']['coach_data']=coach
    proof=projected.setdefault('provenance',{})
    proof['source_payload_sha256']=proof.get('payload_sha256')
    proof['payload_sha256']=fingerprint(projected['opponent'])
    proof['cpu_coach_metadata_revision']=cpu_coach_metadata.load_data()['revision']
    return _match_binding(projected)


def _match_binding(row):
    import cup_opponent_bindings
    payload=cup_opponent_bindings.match_roster(row['opponent'])
    if payload==row['opponent']:
        return row
    result=copy.deepcopy(row)
    result['opponent']=payload
    result['card_choices']=result['card_choices'][:len(payload['player_list'])]
    proof=result.setdefault('provenance',{})
    proof.setdefault('source_payload_sha256',row.get('provenance',{}).get('payload_sha256'))
    proof['pre_match_projection_sha256']=row.get('provenance',{}).get('payload_sha256')
    proof['payload_sha256']=fingerprint(payload)
    proof['match_roster_policy']='official_first_XI_then_first_twelve_substitutes'
    proof['source_roster_count']=len(row['opponent']['player_list'])
    return result


def _default_plan(mode, team, state, *, conn=None, pool=None):
    row = _binding(mode, team)
    payload = row['opponent']
    lineup_policy = None
    authored = row.get('source_kind') == 'project_authored_argentina_2022'
    if conn is not None and not authored:
        import cup_cpu_lineup
        from cup_opponent_bindings import BindingError

        if pool is None:
            pool = _cpu_pool(conn)
        # The user's default starts with the team's own verified formation
        # and coach. All eligible cards compete for its actual positions.
        geometry = cup_cpu_lineup._geometry(payload)
        try:
            payload = cup_cpu_lineup.build(payload, library=pool.for_team(mode, team),
                team=team, geometries=(geometry,), seed=0, coach_90=False)
            lineup_policy = 'best_exact_card_per_position'
        except BindingError as error:
            raise CupError(error.code) from error
    source = catalogue()
    country = source.get('country_by_team', {}).get(str(team)) if mode != 'UCL' else None
    kind = ('reviewed_current_official_default_binding' if row.get('official_roster_verified')
            else row['source_kind'])
    if lineup_policy and row.get('official_roster_verified'):
        kind = 'project_cup_best_eligible_squad'
    return cup_defaults.freeze(mode, team, state['_instance'], payload, country_id=country,
        source=dict(kind=kind, source_kind=kind,
                    cpk_sha256=source['source']['cpk_sha256'],
                    payload_sha256=fingerprint(payload),
                    roster_verified=True, lineup_policy=lineup_policy, lineup_revision=DEFAULT_LINEUP_REVISION,
                    official_default_roster=not lineup_policy and row.get('official_roster_verified') is True,
                    device_verified=False))


def _cup_cpu_coach(mode, team, payload, style, *, new_lineup=False):
    from cup_opponent_bindings import coach_identity
    if new_lineup:
        payload = {k: v for k, v in payload.items() if k != 'player_list'}
        payload['squad_data'] = {k: v for k, v in payload['squad_data'].items() if k != 'player_list'}
    result = copy.deepcopy(payload)
    # Reuse a registered native Manager model with a separate CPU-only ref.
    # Full wire metadata supplies the five ratings to the gameplay profile.
    coach = copy.deepcopy(_official_bindings()['teams']['14']['opponent']['coach_data'])
    coach.update(coach_id=coach_identity(team, coach['coach_id']['id']),
                 initial_base_team_id=team, is_coach_texture_use='NO',
                 team_style=style, ability_id=[0]*4, **CPU_STYLE_RATINGS)
    result['coach_data'] = coach
    squad = result['squad_data']
    squad['coach'] = [dict(coach_id=copy.deepcopy(coach['coach_id']))]
    for formation in squad['squad_gameplan']['formation']:
        formation['team_style'] = style
    return result


def _refresh_prepared_opponent(mode, team, payload, *, conn=None, pool=None):
    """Refresh prepared opponents when the CPU lineup policy changes."""
    import secrets
    from cup_opponent_bindings import coach_identity

    if conn is not None and payload.get('_cup_cpu_lineup_revision') != CPU_LINEUP_REVISION:
        return _opponent(mode, team, None, None, conn=conn, pool=pool)
    coach = payload.get('coach_data')
    model = _official_bindings()['teams']['14']['opponent']['coach_data']['coach_id']['id']
    if (isinstance(coach, dict) and coach.get('coach_id') == coach_identity(team, model)
            and all(coach.get(key) == rating for key, rating in CPU_STYLE_RATINGS.items())):
        return payload
    return _cup_cpu_coach(mode, team, payload, secrets.randbelow(CPU_STYLE_COUNT))


def _cpu_payload(mode, team, seed, *, conn=None, pool=None):
    import cup_cpu_lineup
    from cup_opponent_bindings import BindingError

    row = bindings()['teams'].get(str(team))
    if not _reviewed_binding(row, mode):
        raise CupError('cup_team_match_data_not_ready')
    if pool is None:
        pool = _offline_cpu_pool() if conn is None else _cpu_pool(conn)
    formation_seed, style = divmod(seed, CPU_STYLE_COUNT)
    payload = _cup_cpu_coach(mode, team, row['opponent'], style, new_lineup=True)
    try:
        return cup_cpu_lineup.build(payload, library=pool.for_team(mode, team), team=team,
            geometries=cup_cpu_lineup.presets(), seed=formation_seed)
    except BindingError as error:
        raise CupError(error.code) from error


def _opponent(mode, team, fixture, level, *, conn=None, pool=None):
    import secrets
    _production_simulation_policy()
    payload = _cpu_payload(mode, team, secrets.randbits(64), conn=conn, pool=pool)
    if conn is not None:
        payload['_cup_cpu_lineup_revision'] = CPU_LINEUP_REVISION
    return payload


def _production_simulation_policy():
    policy = json.loads((DATA/'cup-ai-simulation-policy.json').read_text('utf8'))
    if policy.get('schema') != 1 or policy.get('enabled') is not True:
        raise SimulationUnavailable('cup_ai_simulation_awaiting_win_rate_audit')
    if policy.get('authority') != 'project_original' or policy.get('model') != 'efootxi_strength_poisson_v1':
        raise SimulationUnavailable('reference_model_is_not_a_production_simulator')


def _opponent_profile(payload, conn):
    import ai_match_profiles
    try:
        return ai_match_profiles.from_opponent(payload, conn=conn)
    except ai_match_profiles.ProfileUnavailable as error:
        raise SimulationUnavailable('cup_actual_lineup_profile_not_ready') from error


def _simulation_payload(team, *, conn=None, mode=None, fixture_key=(), pool=None):
    row = bindings().get('teams', {}).get(str(team))
    modes = ('UCL', 'WORLD_CUP', 'EURO')
    reviewed = next((value for value in modes if _reviewed_binding(row, value)), None)
    if reviewed is None:
        raise SimulationUnavailable('cup_simulation_team_data_not_ready')
    selected = mode or reviewed
    # Replay and the shoot-out use the same formation and style as the fixture.
    seed = int(fingerprint(('cup_cpu_lineup_v1', selected, team, fixture_key)), 16)
    try:
        return _cpu_payload(selected, team, seed, conn=conn, pool=pool)
    except CupError as error:
        raise SimulationUnavailable(str(error)) from error


def team_profile(team, *, conn=None, mode=None, fixture_key=(), pool=None):
    return _opponent_profile(_simulation_payload(team, conn=conn, mode=mode, fixture_key=fixture_key, pool=pool), conn)


def _simulation(state, fixture, *, conn=None, pool=None):
    import match_simulation
    import season_rankings
    _production_simulation_policy()
    if state['user_team_id'] in (fixture['home_team_id'], fixture['away_team_id']):
        raise CupError('cannot_simulate_played_user_fixture')
    teams = [fixture[key] for key in ('home_team_id', 'away_team_id')]
    fixture_key = state['_instance'], fixture['id']
    payloads = [_simulation_payload(team, conn=conn, mode=state['mode'], fixture_key=fixture_key, pool=pool)
                for team in teams]
    pair = [_opponent_profile(payload, conn) for payload in payloads]
    context = dict(fixture, mode=state['mode'])
    neutral = state['mode'] in ('WORLD_CUP','EURO') or fixture['stage'] == 'final'
    score = match_simulation.simulate(state['_instance'], context, *pair, neutral=neutral)
    if conn is not None:
        # Offline efootxi attribution from the same starting XI used for
        # strength. Shoot-out kicks never enter the scoring table.
        extra = score.get('extra_time') or (0, 0)
        events = []
        for index, (side, team, payload) in enumerate(zip(('home', 'away'), teams, payloads)):
            order = payload['squad_data']['squad_gameplan']['match_plan_settings']['order']
            roster = [payload['player_list'][i]['gameplayer_id']['id'] for i in order[:11]]
            goals = score[side + '_goals'] + extra[index]
            seed = f'{state["_instance"]}:{fixture["id"]}:{side}'
            events.extend(season_rankings.simulate_scoring_rows(conn, team, roster, goals, seed) or [])
        score['player_events'] = events
    return score


def _group_penalties(state, fixture, frozen_score, *, conn=None, pool=None):
    import match_simulation
    _production_simulation_policy()
    if state['user_team_id'] in (fixture['home_team_id'], fixture['away_team_id']):
        raise CupError('cannot_simulate_played_user_fixture')
    if frozen_score['home_goals'] != frozen_score['away_goals']:
        raise CupError('group_shootout_requires_a_frozen_draw')
    fixture_key = state['_instance'], fixture['id']
    pair = [team_profile(fixture[key], conn=conn, mode=state['mode'], fixture_key=fixture_key, pool=pool)
            for key in ('home_team_id', 'away_team_id')]
    context = dict(fixture, mode=state['mode'], direct_group_penalties=True)
    return match_simulation.group_penalties(state['_instance'], context, *pair)


def service(logic):
    existing = getattr(logic, '_cup_service', None)
    if existing is not None:
        return existing
    import match_protocol
    pool = cpu_card_pool(logic)
    out = CupService(logic.conn, catalogue(),
        validate_plan=lambda mode, team, plan: _validated_plan(logic.conn, mode, team, plan),
        validate_draft=lambda mode, team, plan: _validated_plan(
            logic.conn, mode, team, plan, check_affiliation=False),
        normalize_plan=lambda mode, team, plan: _normalize_plan(logic.conn, mode, team, plan),
        default_plan_factory=lambda mode,team,state:_default_plan(mode,team,state,conn=logic.conn,pool=pool),
        default_lineup_revision=DEFAULT_LINEUP_REVISION,
        build_opponent=lambda mode,team,fixture,level:_opponent(mode,team,fixture,level,conn=logic.conn,pool=pool),
        refresh_prepared_opponent=lambda mode,team,payload:_refresh_prepared_opponent(
            mode,team,payload,conn=logic.conn,pool=pool),
        simulate_fixture=lambda state, fixture: _simulation(state, fixture, conn=logic.conn,pool=pool),
        simulate_group_penalties=lambda state, fixture, score: _group_penalties(
            state, fixture, score, conn=logic.conn,pool=pool),
        next_game_id=lambda: match_protocol.next_game_id(logic.conn))
    logic._cup_service = out
    out.ucl_display_names = ucl_display_names(out.catalogue)
    out.available_team_ids = frozenset(int(tid) for tid, row in bindings()['teams'].items()
        if any(_reviewed_binding(row, mode) for mode in ('UCL', 'WORLD_CUP', 'EURO')))
    return out
