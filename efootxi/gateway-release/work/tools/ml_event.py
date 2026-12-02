"""Native Sprint protocol with independent, documented project test rules.

Roster/147 parameters and wire shapes come from the supplied client. Economy,
XP and simulation are local rules. Dream Team state is never mutated here.
"""
from __future__ import annotations
import copy, hashlib, json, random, time
from pathlib import Path
import club_store as store
import coach_affiliations
import ai_match_profiles
import diy_behaviors
import match_simulation
import ml_economy
import ml_synergy
import match_protocol as protocol
import my_league, myleague_plan, match_sides, player_training, ziru_data
from ai_division import NATIVE_LEVELS

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = ROOT / 'outputs/reference/efootxi-ml-event.json'
CONTENT_FILE = ROOT / 'outputs/reference/efootxi-ml-sprint-content.json'
EXTERNAL_CONFIG_FILE = Path(__file__).resolve().parents[3] / 'Download/efootxi-ml-event.json'
RULESET = 'efootxi-1.5-test-sprint-v1'
IMPLEMENTATION_READY = True
ORIGINAL_TEAM_ID = 5967
DEFAULT = dict(schema=2, ruleset=RULESET, enabled=True, event_id=100004,
    event_end_time=2147483647, event_panel_close_time=2147483647, banner_file_name='',
    use_ranking='NO', initial_points=10000, initial_life=99, life_price=0, unlimited_life=True,
    manual_every=5, reward_win=300, reward_draw=135, reward_lose=60,
    experience_per_match=400, initial_fans=1000,
    # The native screen only renders the four event levels (HARD..LEGEND).
    # Values are the local Sprint ruleset; the client never computes them.
    level_points=copy.deepcopy(ml_economy.POLICY['win_points']),
    level_fans={'VERYEASY': 30, 'EASY': 50, 'NORMAL': 70, 'HARD': 100,
                'VERYHARD': 150, 'HARDEST': 200, 'LEGEND': 300},
    # Retained fan-gain factors; Sprint points use ml_economy independently.
    result_factors={'WIN': 1., 'DRAW': .4, 'LOSE': .2},
    synergy_policy=ml_synergy.POLICY['id'])
SCHEMA = '''CREATE TABLE IF NOT EXISTS efootxi_ml_event(
 event_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL, updated_at INTEGER NOT NULL)'''
COMMANDS = frozenset('''CMD_GET_ML_EVENT_INFO CMD_GET_ML_EVENT_EPISODE_HISTORY
CMD_GET_ML_EVENT_MARKET_FREE_PLAYERLIST CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST
CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST CMD_GET_ML_EVENT_MARKET_STANDARD_COACHLIST
CMD_GET_ML_EVENT_MARKET_MYTEAM_COACHLIST CMD_CREATE_ML_EVENT_SQUAD
CMD_SET_ML_EVENT_SQUAD_INFO CMD_SET_ML_EVENT_LOCK_GAMEPLAYER CMD_SEND_ML_EVENT_PROCEED
CMD_SEND_ML_EVENT_RESTART CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO CMD_BUY_ML_EVENT_LIFE
CMD_BUY_ML_EVENT_MARKET_PLAYER CMD_BUY_ML_EVENT_MARKET_COACH CMD_SELL_ML_EVENT_PLAYER
CMD_USE_ML_EVENT_CAREERPLAN'''.split())


def load_config():
    # Old schema-1 overrides belong to the incomplete implementation.
    for path in (EXTERNAL_CONFIG_FILE, CONFIG_FILE):
        try: data = json.loads(path.read_text('utf8'))
        except (OSError, ValueError): continue
        if isinstance(data, dict) and data.get('schema') == 2 and data.get('ruleset') == RULESET:
            return dict(DEFAULT, **data)
    return dict(DEFAULT)


def content():
    data = json.loads(CONTENT_FILE.read_text('utf8'))
    if data.get('schema') != 1 or data.get('ruleset') != RULESET or len(data.get('starter_players', [])) != 23:
        raise ValueError('invalid Sprint content')
    if any(len(p.get('parameters', [])) != 147 for p in data['starter_players']):
        raise ValueError('incomplete initial player')
    return data


def _available(cfg):
    return IMPLEMENTATION_READY is True and cfg.get('enabled') is True and cfg.get('ruleset') == RULESET and CONTENT_FILE.is_file()


def enabled(): return _available(load_config())


def matches_event(req, *, allow_empty=False):
    cfg = load_config()
    if not _available(cfg):
        return False
    # ML-specific commands and VSCOM requests with the EVENT_ML category
    # may omit the activity number or send its zero default.
    value = req.get('event_id')
    if value in (None, 0, '0', ''):
        return bool(allow_empty)
    return str(value) == str(cfg['event_id'])


def _state(conn, event_id):
    if conn is None or not conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootxi_ml_event'").fetchone(): return {}
    row = conn.execute('SELECT state FROM efootxi_ml_event WHERE event_id=?', (str(event_id),)).fetchone()
    value = json.loads(row[0]) if row else {}
    if not isinstance(value, dict): raise ValueError('invalid Sprint save')
    _sync_synergy(value)
    return value


def load_state(conn): return _state(conn, load_config()['event_id'])


def save_state(conn, s):
    if not conn.in_transaction: raise ValueError('Sprint requires transaction')
    _sync_synergy(s)
    conn.execute(SCHEMA)
    conn.execute('INSERT INTO efootxi_ml_event VALUES(?,?,?,?) ON CONFLICT(event_id) '
                 'DO UPDATE SET revision=revision+1,state=excluded.state,updated_at=excluded.updated_at',
                 (str(load_config()['event_id']), 1, json.dumps(s, sort_keys=True), int(time.time())))


def unsupported(mid, req):
    return dict(msgid=mid, rqid=req.get('rqid'), result='ERR_INVALID_PARAM', errcode='ERR_INVALID_PARAM')


def _reply(mid, req, resp=None, **fields):
    out = copy.deepcopy(resp or {})
    out.update(msgid=mid, rqid=req.get('rqid'), result='NOERR', errcode='NOERR', **fields)
    return out


def _identity(value):
    if not isinstance(value, dict): raise ValueError('missing exact ML identity')
    return protocol.positive_id(value.get('id')), protocol.positive_id(value.get('serial'))


def _wire(player): return {k: copy.deepcopy(v) for k, v in player.items() if not k.startswith('_')}


def _wrapper(player, price=500):
    return dict(gameplayer=copy.deepcopy(player), stamina=100, condition='CONDITION_NORMAL', sell_point=price, episode_effect_info=[])


def _initial_team():
    data = content(); players = data['starter_players']
    return dict(squad=dict(squad_data=dict(
        player_list=[dict(gameplayer_id=p['gameplayer_id'], uniform_number=p['uniform_number']) for p in players],
        coach=[dict(coach_id=data['starter_coach']['coach_id'])], squad_gameplan=data['starter_gameplan']),
        selected_team_id=0, spirit=ml_synergy.POLICY['initial']), player_list=[_wrapper(p) for p in players],
        coach_list=[data['starter_coach']], team_eng_name='')


def _team(s, *, conn=None):
    team = copy.deepcopy(s.get('ml_event_team') or _initial_team())
    team['squad']['spirit'] = _my_spirit(s, conn=conn)
    for row in team['player_list']: row['gameplayer'] = _wire(row['gameplayer'])
    selected, = team['squad']['squad_data']['coach']
    coaches = [coach_affiliations.apply(coach) for coach in team['coach_list']]
    # The native Game Plan cache builder uses the first Sprint coach row
    # on re-entry (0x70b3c5c -> 0x7a2d0b4).
    team['coach_list'] = sorted(coaches, key=lambda coach: coach['coach_id'] != selected['coach_id'])
    return team


def _progress(s=None, *, with_rewards=False):
    s = s or {}; cfg = load_config()
    return dict(fixture=s.get('fixture', 0), is_end_season='YES' if s.get('completed') else 'NO',
        point_info=dict(point=s.get('points', cfg['initial_points']),
            reward_point_list=copy.deepcopy(s.get('last_point_rewards', [])) if with_rewards else []),
        fans_info=dict(fans=s.get('fans', cfg['initial_fans']), reward_fans_list=[]),
        life_info=dict(life=_life(s), auto_recovery_time=0),
        ranking_data_list=my_league.ranking(s) if s.get('schedule_v2') else [],
        goal_ranking_list=_scorer_ranking(s, 'goal'), assist_ranking_list=_scorer_ranking(s, 'assist'), sale_player_id_list=[])


def _scorer_ranking(s, counter):
    rows = [dict(player_id=int(pid), team_id=s['team_id'], value=row.get(counter, 0), is_com='NO')
            for pid, row in s.get('scorers', {}).items() if row.get(counter, 0)]
    for team, scorers in s.get('cpu_scorers', {}).items():
        rows.extend(dict(player_id=int(pid), team_id=int(team), value=row[counter], is_com='YES')
                    for pid, row in scorers.items() if row.get(counter, 0))
    rows.sort(key=lambda r: (-r['value'], r['team_id'], r['player_id']))
    rank, previous = 0, None
    for index, row in enumerate(rows, 1):
        if row['value'] != previous:
            rank, previous = index, row['value']
        row['rank'] = rank
    return rows


def _life(s):
    # Explicit product rule: the activity's action energy is unlimited. The
    # native wire has an integer count; keep it at the same full value after
    # every action. Player stamina is a separate, unchanged fatigue mechanic.
    cfg = load_config()
    return cfg['initial_life'] if cfg.get('unlimited_life', True) else s.get('life', cfg['initial_life'])


def _manual(fixture): return (fixture-1) % max(1, int(load_config()['manual_every'])) == 0


def _own_profile(s, *, conn=None):
    if not s.get('ml_event_team'):
        s = dict(s, ml_event_team=_initial_team())
    entries, plan, coach = _entries(s)
    return ai_match_profiles.from_players(entries, plan, coach=coach,
        wrappers=s['ml_event_team']['player_list'], spirit=ml_synergy.value(s), conn=conn, sprint=True)


def _opposing_profile(s, match, *, conn=None):
    opponent = match['away_team_id'] if match['home_team_id'] == s['team_id'] else match['home_team_id']
    actual = (s.get('active') or {}).get('opponent')
    # A fully supplied real Sprint payload wins over a base-roster estimate.
    # This does not replace Sprint's card selection with the cups' selector.
    if (not actual or (actual.get('team_data') or {}).get('base_team_id') != opponent
            or not isinstance(actual.get('player_list'), list) or len(actual['player_list']) < 11):
        actual = None
    return ai_match_profiles.team_profile(opponent, mode='SPRINT', actual=actual, conn=conn)


def _xi_strength(s):
    """Average ability of the current starting XI, or None for a partial save."""
    try:
        return _own_profile(s)['overall']
    except (KeyError, StopIteration, TypeError, ValueError):
        return None


def _my_spirit(s, *, conn=None):
    return _own_profile(s, conn=conn)['cohesion']


def _publish_spirit(s, conn, value=None):
    if s.get('schema') != 2:
        return
    import sprint_native_display
    try:
        score = _my_spirit(s, conn=conn) if value is None else value
        played = s.get('played', {}).get(str(s['fixture']), {})
        fixture_score = _frozen_cohesion(played).get('own')
        sprint_native_display.publish(s['team_id'], s['fixture'], score, fixture_cohesion=fixture_score)
    except (ValueError, KeyError, TypeError):
        # Display availability does not participate in the save transaction.
        return


def _opponent_spirit(team_id, *, conn=None):
    return ai_match_profiles.team_profile(team_id, mode='SPRINT', conn=conn)['cohesion']


def _frozen_cohesion(played):
    change = played.get('synergy') or {}
    return (change.get('input') or {}).get('cohesion') or {}


def _schedule(s=None, *, conn=None, my_spirit=None):
    s = s or {}; result = []
    if my_spirit is None:
        my_spirit = _my_spirit(s, conn=conn)
    opponents = {}
    for fx in s.get('schedule_v2', []):
        played = s.get('played', {}).get(str(fx['fixture']), {})
        matches = played.get('matches', fx['match_list'])
        own = next((m for m in matches if s['team_id'] in (m['home_team_id'], m['away_team_id'])), None)
        if own is None: continue
        opponent = own['away_team_id'] if own['home_team_id'] == s['team_id'] else own['home_team_id']
        frozen = _frozen_cohesion(played)
        before, opposing = frozen.get('own'), frozen.get('opponent')
        if opposing is None and opponent not in opponents:
            opponents[opponent] = _opposing_profile(s, own, conn=conn)['cohesion']
        result.append(dict(fixture=fx['fixture'], match_data=copy.deepcopy(own), season_type='SEASON_TYPE_NONE',
            is_transfer='YES', is_skip_match='NO' if _manual(fx['fixture']) else 'YES',
            my_spirit=my_spirit if before is None else before,
            opponent_spirit=opponents[opponent] if opposing is None else opposing,
            opponent_team_eng_name=ziru_data.team_label(opponent)))
    return dict(fixture_info_list=result, years=s.get('season', 1), is_spring_autumn='NO')


def _levels():
    cfg = load_config()
    points = ml_economy.POLICY['win_points']
    fans = cfg.get('level_fans') or {}
    return [dict(cpu_level=level, point=int(points.get(level, 0)), fans=int(fans.get(level, 0)))
            for level in NATIVE_LEVELS]


def _count(spent):
    count = 0
    while spent >= count//4+1: spent -= count//4+1; count += 1
    if spent: raise ValueError('partial Sprint ability upgrade')
    return count


def _career_list(p, template):
    import pes_tables
    rows = copy.deepcopy(template or [])
    for group in rows:
        for row in group.get('data_list') or []:
            name = row.get('parameter_type')
            if name in pes_tables.CAREERPLAN_PARAM_LIST:
                count = _count(p.get('_ml_allocation', {}).get(name, 0))
                row.update(count=count, point=count//4+1, parameter_list=pes_tables.CAREERPLAN_PARAM_LIST[name])
    return rows


def _info_fields(s, career_template=None, *, conn=None):
    # Pre-Sprint saves contain partial verbatim squad edits, not a valid ML
    # inventory. Preserve them for CREATE's archival; expose the native initial
    # roster so the team picker can actually construct a complete new squad.
    if s.get('schema') != 2: s = {}
    cfg = load_config(); data = content()
    team = _team(s, conn=conn)
    return dict(league_compe_unit_id=s.get('competition_id', 65535), ml_event_team=team,
        progress_info=_progress(s), schedule=_schedule(s, conn=conn, my_spirit=team['squad']['spirit']),
        level_point_list=_levels(),
        fans_increase_info=dict(win_rate=10, draw_rate=4, lose_rate=2, bonus_fans_list=[]),
        ml_original_team_id=ORIGINAL_TEAM_ID, ml_original_coach_id=data['starter_coach']['coach_id'],
        is_enable_ranking='NO', episode_info_list=[], spirit_bonus_list=[], spirit_minus_list=[],
        reward_info=dict(fans_reward_list=[], fans_ranking_reward_list=[]),
        is_end_first_user_match='YES' if s.get('manual_played') else 'NO',
        life_price=0, life_recovery_end_time=cfg['event_end_time'], auto_match_adjust_info=dict(param_list=[]),
        careerplan_info_list=[dict(gameplayer_id=r['gameplayer']['gameplayer_id'],
            careerplan_list=_career_list(r['gameplayer'], career_template),
            original_parameters=r['gameplayer'].get('_careerplan_base_parameters', r['gameplayer']['parameters']))
            for r in s.get('ml_event_team', _initial_team())['player_list']],
        condition_coef_info=dict(condition_coef_excellent=100, condition_coef_good=100,
            condition_coef_normal=100, condition_coef_bad=100, condition_coef_terrible=100))


def info(conn, resp, req, *, career_template=None):
    if not enabled() or ('event_id' in req and not matches_event(req, allow_empty=True)): return unsupported('CMD_GET_ML_EVENT_INFO', req)
    protocol.remember_mode(conn, protocol.ML)
    state = load_state(conn)
    fields = _info_fields(state, career_template, conn=conn)
    _publish_spirit(state, conn, fields['ml_event_team']['squad']['spirit'])
    return _reply('CMD_GET_ML_EVENT_INFO', req, resp, **fields)


def mainmenu_info(resp):
    out = copy.deepcopy(resp or {}); cfg = load_config()
    out['ml_event_info'] = ({k: cfg[k] for k in ('event_id', 'event_end_time', 'event_panel_close_time',
        'banner_file_name', 'use_ranking')} if _available(cfg) else None)
    if out['ml_event_info'] is not None:
        out['ml_event_info'].update(is_entry='YES', use_ranking='NO')
    return out


_EVENT_TITLES = {
    'en':'Master League Sprint', 'en-US':'Master League Sprint',
    'zh-CN':'大师联赛冲刺版', 'zh-TW':'大師聯賽衝刺版',
    'ja':'マスターリーグ・スプリント', 'ko':'마스터 리그 스프린트',
    'fr':'Sprint Ligue des Masters', 'de':'Meisterliga-Sprint',
    'it':'Campionato Master Sprint', 'es':'Liga Máster Sprint', 'es-MX':'Liga Máster Sprint',
    'pt-PT':'Liga Master Sprint', 'pt-BR':'Liga Master Sprint', 'ru':'Мастер-лига: Спринт',
    'tr':'Master Lig Sprint', 'id':'Liga Master Sprint', 'th':'มาสเตอร์ลีก สปรินต์',
    'ar':'دوري الماستر السريع',
}


def event_list(resp, language='en', conn=None):
    """Supply the event selected by the native direct-entry flow.

    The top-menu tile first enters ProcEvCompeEventSelect and requests
    CMD_GET_EVENT_LIST_AND_LOG. Its selected event must exist before ML_INFO
    can run. The shipped enum table maps the wire string ML to category 9
    (0x762647c), then category 9 to game mode 62 (0x7a3efa4).
    """
    cfg = load_config()
    if not _available(cfg) or resp.get('result') != 'NOERR': return resp
    out = copy.deepcopy(resp)
    from editor_i18n import normalize
    title = _EVENT_TITLES[normalize(language)]
    registry = ziru_data.competition_registry()
    event_id = cfg['event_id']
    event = dict(event_id=event_id, event_name=title,
        event_list_disp_name=title, major_category='ML',
        is_vs_user='NO', is_custom_team='YES', event_start_time=0,
        event_end_time=cfg['event_end_time'], event_panel_open_time=0,
        event_panel_close_time=cfg['event_panel_close_time'], match_entry=[],
        is_nonsupport='NO', description_text=title, rule_detail_text='',
        is_championship_pro='NO', is_official_competition='NO', esports_mode_kind='NONE',
        is_in_esports_menu='NO', is_local_gamerelay='NO', has_ranking='NO',
        is_billboard='NO', has_eula='NO', eula_url='', is_set_ball='NO',
        compe_unit_id=65535, is_limit_matching_area='NO', is_limit_control_style='NO',
        is_vsai_force_no_substitute='NO', is_vsai_gameplan_disp='YES',
        is_vsai_custom_team='NO', vsai_team_id_for_emblem=0,
        banner_file_name=cfg['banner_file_name'], announce_banner_file_name='',
        detail_banner_file_name='', event_menu_banner_file_name='',
        recommend_str='', recommend_kind='NONE', smart_control='ANY',
        is_must_cross_platform='NO',
        ml_event_reward_info=dict(fans_reward_list=[], fans_ranking_reward_list=[]),
        useable_team_list=sorted(int(t) for t in registry['team_to_competition']),
        useable_compe_list=sorted(int(c) for c in registry['competitions']))
    for key in ('link_title_list', 'link_url_list', 'achievement_name_list', 'fame_id_list',
                'campaign_info', 'main_reward_list', 'eula_url_list', 'ranking_event_info',
                'pt_reward_list', 'ch_mission_info_list', 'record_event_info',
                'strike_arena_info', 'squad_challenge_event_info', 'collabo_event_info'):
        event[key] = []
    # The UI does not award online event prizes. Sprint's independent local
    # points and infinite Life are supplied by ML_INFO and match settlement.
    state = load_state(conn)
    entered = state.get('schema') == 2 and bool(state.get('schedule_v2'))
    log = dict(event_id=event_id, entry_status='ENTRY', use_preset_team_id=state.get('team_id', 0),
        age_category='FULL', is_ranking_fix='NO', ch_mission_log=[],
        pt_event_point=0, pt_cleared_point=0, pt_selected_com_lv='NORMAL',
        pt_rest_point=0, pt_next_reward=[], pt_is_next_reward_dialog='NO',
        pt_main_rest_point=0, pt_main_reward=[], pt_tour_bonus_select_nation_id=0,
        coop_daily_point=0, coop_daily_point_limit=0,
        coop_vscom_win_point_normal=[], coop_vscom_win_point_bonus=[],
        coop_vscom_cpu_level_rate=[], squad_challenge_event_log=[])
    for key, value in (('event_list', event), ('event_log_list', log if entered else None)):
        rows = out.get(key) or []
        # Missing entry logs retain native status 0. A fabricated ENTRY skips
        # ProcEvCompeEventInit's team_select path (812a3ec / 812a68c).
        out[key] = [r for r in rows if str(r.get('event_id')) != str(event_id)] + ([value] if value else [])
    out['event_num'] = len(out['event_list'])
    return out


def _state_required(conn):
    s = load_state(conn)
    if s.get('schema') != 2 or not s.get('schedule_v2') or s.get('_initial_squad_pending'):
        raise ValueError('Sprint team not created')
    return s


def _invert_order(order):
    if not isinstance(order, list) or not 11 <= len(order) <= 40:
        raise ValueError('invalid Sprint member order')
    inverted = [myleague_plan.UNSET] * len(order)
    for index, value in enumerate(order):
        if type(value) is not int:
            raise ValueError('invalid Sprint member index')
        if value == myleague_plan.UNSET:
            continue
        if not 0 <= value < len(order) or inverted[value] != myleague_plan.UNSET:
            raise ValueError('invalid Sprint member permutation')
        inverted[value] = index
    return inverted


def _entries(s, squad=None):
    sd = (squad or s['ml_event_team']['squad'])['squad_data']
    players = {_identity(r['gameplayer']['gameplayer_id']): r['gameplayer'] for r in s['ml_event_team']['player_list']}
    entries, used, cards_by_person = [], set(), {}
    for slot in sd.get('player_list') or []:
        identity = slot.get('gameplayer_id') if isinstance(slot, dict) else None
        if identity == {'id': 0, 'serial': 0}: continue
        key = _identity(identity)
        person = store.player_identity.lineup_person_id(key[0])
        if key in used or key not in players or cards_by_person.get(person, key[0]) != key[0]:
            raise ValueError('unowned or duplicate Sprint player')
        used.add(key)
        cards_by_person[person] = key[0]
        entry = _wire(players[key])
        entry['parameters'] = diy_behaviors.apply(key[0], entry['parameters'])
        entries.append(entry)
    # Sprint's wire order records the lineup position of each roster member.
    # The simulation and plan reindexer take one member index per position.
    plan = copy.deepcopy(sd['squad_gameplan'])
    settings = plan['match_plan_settings']
    settings['order'] = _invert_order(settings['order'])
    plan = myleague_plan.gameplan_for_entries(dict(sd, squad_gameplan=plan), entries)
    selected = sd.get('coach')
    if not isinstance(selected, list) or len(selected) != 1: raise ValueError('one Sprint coach required')
    coach = next((c for c in s['ml_event_team']['coach_list'] if c['coach_id'] == selected[0].get('coach_id')), None)
    if coach is None: raise ValueError('unowned Sprint coach')
    return entries, plan, coach_affiliations.apply(coach)


def _sync_synergy(s):
    if s.get('schema') != 2: return
    try: current = ml_synergy.context(*_entries(s))
    except (ValueError, KeyError, TypeError, StopIteration): current = None
    ml_synergy.normalize_state(s, current)
    tag = s['_synergy']
    if current is not None and tag.get('lineup_order_version') != 1:
        # Older saves cached the reversed selection for morale comparisons.
        # Updating its interpretation must not count as a user lineup edit.
        tag.update(context=current, lineup_order_version=1)


def _freeze_synergy(s, current=None, *, conn=None, own_profile=None, opponent_profile=None):
    current = current or ml_synergy.context(*_entries(s))
    _, match, _ = _current(s)
    ours = own_profile if own_profile is not None else _own_profile(s, conn=conn)
    opposing = opponent_profile if opponent_profile is not None else _opposing_profile(s, match, conn=conn)
    return ml_synergy.freeze(s, current, own_cohesion=ours['cohesion'], opponent_cohesion=opposing['cohesion'])


def _set_squad(s, candidate):
    current = ml_synergy.context(*_entries(s, candidate))
    ml_synergy.change_lineup(s, current)
    candidate['spirit'] = ml_synergy.value(s)
    s['ml_event_team']['squad'] = candidate


def _new_season(old, team, comp=0, replace=0, *, conn=None):
    registry = ziru_data.competition_registry(); mapping = registry['team_to_competition']
    if type(team) is not int or str(team) not in ziru_data.team_names(): raise ValueError('unknown Sprint club')
    comp = comp or mapping.get(str(team))
    if not comp or str(comp) not in registry['competitions']: raise ValueError('unknown Sprint competition')
    s = dict(schema=2, ruleset=RULESET, team_id=team, competition_id=comp,
        season=old.get('season', 0)+1, fixture=1, completed=False, played={}, scorers={}, active=None,
        points=old.get('points', load_config()['initial_points']), fans=old.get('fans', load_config()['initial_fans']),
        life=load_config()['initial_life'], spirit=ml_synergy.value(old), manual_played=False,
        ml_event_team=copy.deepcopy(old.get('ml_event_team') or _initial_team()))
    # Independent ML purchases retain their serial identities across seasons.
    # Reusing the allocation counter can alias a previously sold player when
    # the same card is bought in a later season.
    for key in ('serial', 'cpu_level'):
        if key in old: s[key] = old[key]
    if isinstance(old.get('_synergy'), dict): s['_synergy'] = copy.deepcopy(old['_synergy'])
    rows = my_league.fixtures(s)
    teams = {m[k] for fx in rows for m in fx['match_list'] for k in ('home_team_id', 'away_team_id')}
    if team not in teams:
        if old.get('team_id') == team and old.get('competition_id') == comp:
            # Recover an existing replacement from the saved calendar. A
            # same-team restart never takes a new seat from the request.
            saved_teams = {m[k] for fx in old['schedule_v2'] for m in fx['match_list']
                           for k in ('home_team_id', 'away_team_id')}
            missing = teams - saved_teams
            if saved_teams - teams == {team} and len(missing) == 1:
                replace = missing.pop()
        if type(replace) is not int or replace not in teams: raise ValueError('replacement club required')
        for fx in rows:
            for m in fx['match_list']:
                for key in ('home_team_id', 'away_team_id'):
                    if m[key] == replace: m[key] = team
    s['schedule_v2'] = rows
    s['ml_event_team']['squad']['selected_team_id'] = team
    s['ml_event_team']['team_eng_name'] = ziru_data.team_label(team)
    for row in s['ml_event_team']['player_list']: row.update(stamina=100, condition='CONDITION_NORMAL')
    _sync_synergy(s)
    _advance_byes(s, conn=conn)
    return s


def _advance(s):
    s['completed'] = s['fixture'] == len(s['schedule_v2'])
    if not s['completed']: s['fixture'] += 1
    s['active'] = None


def _advance_byes(s, *, conn=None):
    while not s['completed']:
        fx = s['schedule_v2'][s['fixture']-1]
        if any(s['team_id'] in (m['home_team_id'], m['away_team_id']) for m in fx['match_list']): return
        matches = _cpu_matches(s, fx, conn=conn)
        for match in matches:
            events = _goal_events(s, match, match['home_goals'], match['away_goals'])
            _record_cpu_scorers(s, match, events)
        s['played'][str(s['fixture'])] = dict(bye=True, matches=matches)
        _advance(s)


def _seed(s, salt):
    return int.from_bytes(hashlib.sha256(json.dumps([RULESET, s['season'], s['fixture'], salt], sort_keys=True).encode()).digest()[:16], 'big')


def _cpu_matches(s, fx, *, conn=None):
    # Project-original common model, preserving Sprint's existing roster policy.
    return ai_match_profiles.fixture_results(s, fx, mode='SPRINT', conn=conn)


def _current(s):
    if s['completed']: raise ValueError('Sprint season complete')
    fx = s['schedule_v2'][s['fixture']-1]
    m = next(m for m in fx['match_list'] if s['team_id'] in (m['home_team_id'], m['away_team_id']))
    return fx, m, 'HOME' if m['home_team_id'] == s['team_id'] else 'AWAY'


def _updates(s):
    return [dict(gameplayer_id=r['gameplayer']['gameplayer_id'], stamina=r['stamina'], condition=r['condition'],
        sell_point=r['sell_point'], red_card=[], episode_effect_info=[]) for r in s['ml_event_team']['player_list']]


def _ml_result(s): return dict(progress_info=_progress(s, with_rewards=True), ml_event_player_update_info=_updates(s), episode_info_list=[])


def _season_reward(s):
    # Called only by a new match settlement after advancing the final round.
    # INFO and RESTART never award or backfill a historical completed season.
    if not s.get('completed') or s.get('season_reward'):
        return
    fixtures = s.get('schedule_v2') or []
    if not fixtures or any(str(fx['fixture']) not in s['played'] for fx in fixtures):
        return
    played = [s['played'][str(fx['fixture'])] for fx in fixtures]
    # A calendar abandoned entirely through formal forfeits is not a played
    # season. Byes carry no result and cannot manufacture completion rewards.
    if not any(row.get('result') and not row.get('forfeit', False) for row in played):
        return
    ranking = my_league.ranking(s)
    rank = next(row['rank'] for row in ranking if row['team_id'] == s['team_id'])
    points = ml_economy.season_reward(rank, len(ranking))
    s['points'] += points
    s['season_reward'] = dict(season=s['season'], rank=rank, points=points,
                              economy_policy=ml_economy.POLICY['id'])
    # Native 0x757e964 reads reason:string + point:int64; SEASON_END maps to
    # value 8 in 0x795962c, rather than an invented UI label or packet field.
    s['last_point_rewards'].append(dict(reason='SEASON_END', point=points))


def _manual_statistics(req, active, resolved):
    """Native 775915c vectors; exact ML identities, never owned alias rewrites.

    Missing participation does not fabricate appearances/XP. A forfeit is a
    season result without played-player statistics, just as in the other modes.
    """
    if resolved['gave_up']: return {}
    rows = (req.get('match_result') or {}).get('myteam_player_list')
    if rows is None: return {}
    if not isinstance(rows, list) or not 1 <= len(rows) <= 40: raise ValueError('invalid ML participation')
    sd = active['start_response']['squad_data_home' if active['side'] == 'HOME' else 'squad_data_away']
    eligible = {_identity(p['gameplayer_id']) for p in sd['player_list']}
    result = {}
    for row in rows:
        key = _identity(row.get('gameplayer_id'))
        if key not in eligible or key in result: raise ValueError('invalid ML participant identity')
        played = row.get('play_time'); starting = row.get('is_starting_member'); joined = row.get('is_join_game')
        if type(played) is not int or not 0 <= played < 2**31 or starting not in ('YES', 'NO') or joined not in ('YES', 'NO'):
            raise ValueError('invalid ML participation flags')
        result[key] = dict(games=int(played > 0 or starting == 'YES' or joined == 'YES'), goal=0, assist=0)
    own_score = resolved['home'] if active['side'] == 'HOME' else resolved['away']
    for field, counter in (('goal_player_list', 'goal'), ('assist_player_list', 'assist')):
        events = req.get(field, [])
        if not isinstance(events, list) or len(events) > min(1000, own_score): raise ValueError('invalid ML event count')
        for event in events:
            key = _identity(event)
            if key not in result or not result[key]['games']: raise ValueError('scorer did not participate')
            result[key][counter] += 1
    return result


def _settle(s, home, away, *, manual, performance=None, forfeit=False, conn=None,
            economy_inputs=None, synergy_inputs=None, auto_events=None):
    fx, match, side = _current(s); entries, plan, coach = _entries(s)
    if str(s['fixture']) in s.get('played', {}): raise ValueError('Sprint fixture already settled')
    synergy_input = ((s.get('active') or {}).get('synergy_inputs') if manual else synergy_inputs)
    if synergy_input is None:
        current = ml_synergy.context(entries, plan, coach)
        # Old already-started matches have no new score snapshot. Preserve
        # their observed result and old morale settlement without rating a
        # different post-upgrade lineup or inventing pre-match cohesion.
        synergy_input = (ml_synergy.freeze(s, current) if manual
                         else _freeze_synergy(s, current, conn=conn))
    if manual:
        performance = performance or {}
    else:
        performance = {_identity(entries[i]['gameplayer_id']): dict(games=1, goal=0, assist=0)
                       for i in plan['match_plan_settings']['order'][:11]}
        if auto_events is None:
            auto_events = _goal_events(s, match, home, away)
        for event in auto_events:
            if event['side'] != side:
                continue
            for field in ('goal', 'assist'):
                ref = event[field + '_player_id']
                if ref['id']:
                    performance[_identity(ref)][field] += 1
    playing = {key for key, row in performance.items() if row['games']}
    ours, theirs = (home, away) if side == 'HOME' else (away, home)
    result = 'WIN' if ours > theirs else 'DRAW' if ours == theirs else 'LOSE'
    matches = _cpu_matches(s, fx, conn=conn)
    own = next(m for m in matches if s['team_id'] in (m['home_team_id'], m['away_team_id']))
    own.update(home_goals=home, away_goals=away)
    for item in matches:
        if item is own:
            if not manual:
                _record_cpu_scorers(s, item, auto_events)
        else:
            events = _goal_events(s, item, item['home_goals'], item['away_goals'])
            _record_cpu_scorers(s, item, events)
    s['played'][str(s['fixture'])] = dict(result=result, matches=matches, manual=manual, forfeit=forfeit)
    cfg = load_config()
    # A match settlement uses the difficulty the player selected.  Auto
    # (synergy) matches keep the last selected level; the native level list is
    # the only place these point/fan values are shown to the player.
    inputs = (s.get('active') or {}).get('economy_inputs') if manual else economy_inputs
    frozen = inputs or {}
    prepared_level = ((s.get('active') or {}).get('opponent') or {}).get('cpu_level') if manual else None
    level = (frozen.get('cpu_level') or prepared_level
             or s.get('cpu_level') or 'HARD')
    factor = float((cfg.get('result_factors') or {}).get(result, 0))
    level_fans = (cfg.get('level_fans') or {}).get(level, 100)
    if not forfeit and inputs is None:
        inputs = dict(own_strength=_own_profile(s, conn=conn)['overall'],
                      opponent_strength=_opposing_profile(s, match, conn=conn)['overall'])
    points = ml_economy.reward(level, result,
        (inputs or {}).get('own_strength'), (inputs or {}).get('opponent_strength'), forfeit=forfeit)
    s['points'] += points
    s['last_point_rewards'] = [dict(reason='MATCH_'+result, point=points)] if points else []
    s['played'][str(s['fixture'])].update(reward_points=points, economy_policy=ml_economy.POLICY['id'])
    s['played'][str(s['fixture'])]['economy_inputs'] = dict(copy.deepcopy(inputs or {}), cpu_level=level)
    s['played'][str(s['fixture'])]['synergy'] = ml_synergy.settle(s, result, synergy_input, forfeit=forfeit)
    s['fans'] += max(0, round(level_fans * factor))
    s['cpu_level'] = level
    s['life'] = cfg['initial_life'] if cfg.get('unlimited_life', True) else max(0, s['life']-1)
    growth = []
    for row in s['ml_event_team']['player_list']:
        p = row['gameplayer']; key = _identity(p['gameplayer_id'])
        if key in playing:
            trained, before, after, applied = player_training.train(p, cfg['experience_per_match'])
            for counter in ('games', 'goal', 'assist'):
                trained[counter] = p.get(counter, 0)+performance[key][counter]
            totals = s.setdefault('scorers', {}).setdefault(str(key[0]), dict(goal=0, assist=0))
            for counter in ('goal', 'assist'): totals[counter] += performance[key][counter]
            row['gameplayer'] = trained
            growth.append(dict(gameplayer_id=trained['gameplayer_id'], exp_match=applied,
                exp_info_prematch=before, exp_info_postmatch=after,
                exp_extra_from_bonus_effect=0, experience_bonus_type=[], data_list=[],
                parameters=list(trained['parameters'])))
            row['stamina'] = max(20, row['stamina']-8)
        else: row['stamina'] = min(100, row['stamina']+20)
    s['manual_played'] = bool(s.get('manual_played') or manual)
    s['last_growth'] = growth
    _advance(s); _advance_byes(s, conn=conn)
    _season_reward(s)
    return result, matches


def _skip_extra(s):
    """Progress and growth from native extra-result reader 0x075b9dc0."""
    extra = ziru_data.ml_game_result()['game_end_result']['extra_match_result']
    for field in ('league_match_result', 'event_match_result', 'season_match_result',
                  'gameplayer_update_info', 'get_trial_present', 'strike_arena_status',
                  'user_compe_core_info'):
        extra[field] = []
    extra['ml_event_match_result'] = _ml_result(s)
    extra['gameplayer_exp_list'] = copy.deepcopy(s.get('last_growth', []))
    extra['campaign_pass_result'] = dict(progress_info=dict(count=0), received_random_reward=None,
        stage_progress_info=dict(current_stage=0), achieved_mission_id_list=[],
        collection_progress_info=None)
    return extra


# Project-original offline attribution by native position order. These weights
# and the assist chance below do not represent an official formula.
_GOAL_ROLE_WEIGHTS = (0, 1, 2, 2, 2, 4, 6, 6, 7, 9, 9, 10, 12)
_ASSIST_ROLE_WEIGHTS = (0, 1, 3, 3, 4, 5, 7, 7, 8, 7, 7, 5, 3)


def _simulation_players(s, team):
    if team == s['team_id']:
        entries, plan, _ = _entries(s)
        order = plan['match_plan_settings']['order'][:11]
        formation = next(row for row in plan['formation'] if row['use_multi_formation'] == 'NO')
        return [(entries[index]['gameplayer_id'], slot['role'])
                for index, slot in zip(order, formation['formation_offensive'])]
    try:
        ids, _, roles, _ = ai_match_profiles.sprint_lineup(team)
    except ai_match_profiles.ProfileUnavailable:
        return []
    return [(dict(id=int(pid), serial=0), role) for pid, role in zip(ids, roles)]


def _goal_events(s, match, home, away):
    """Project one simulated event stream for the display and season counters."""
    rng = random.Random(_seed(s, f'events:{match["home_team_id"]}:{match["away_team_id"]}'))
    rows = []
    for side, team, count in (('HOME', match['home_team_id'], home),
                              ('AWAY', match['away_team_id'], away)):
        if not count:
            continue
        players = _simulation_players(s, team)
        scorers = [player for player, role in players for _ in range(_GOAL_ROLE_WEIGHTS[role])]
        creators = [player for player, role in players for _ in range(_ASSIST_ROLE_WEIGHTS[role])]
        for _ in range(count):
            scorer = rng.choice(scorers) if scorers else {'id': 0, 'serial': 0}
            others = [player for player in creators if player != scorer]
            assist = rng.choice(others) if others and rng.randrange(5) != 0 else {'id': 0, 'serial': 0}
            rows.append(dict(side=side, goal_player_id=copy.deepcopy(scorer),
                             assist_player_id=copy.deepcopy(assist), phase='',
                             match_minute=rng.randrange(1, 91)))
    return sorted(rows, key=lambda row: row['match_minute'])


def _record_cpu_scorers(s, match, events):
    for event in events:
        team = match['home_team_id'] if event['side'] == 'HOME' else match['away_team_id']
        if team == s['team_id']:
            continue
        for field in ('goal', 'assist'):
            player = event[field + '_player_id']['id']
            if player:
                rows = s.setdefault('cpu_scorers', {}).setdefault(str(team), {})
                totals = rows.setdefault(str(player), dict(goal=0, assist=0))
                totals[field] += 1


def _archive(conn, s):
    key = 'ml_event_season_'+str(load_config()['event_id'])+'_'+str(s['season'])
    if not store.get_meta(conn, key, ''): store.set_meta(conn, key, json.dumps(dict(s, final_ranking=my_league.ranking(s))))


def _receipt(conn, mid, req, *, session_token=None):
    if req.get('rqid') is None: raise ValueError('mutation request identity required')
    # Native request counters can restart with the local gateway.
    session = protocol.PREPARE_PROCESS_TOKEN if session_token is None else session_token
    identity = [session, req.get('session_id'), req.get('user_id', 0), mid, req['rqid']]
    key = 'ml_event_command_v2_'+hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    data = {k: v for k, v in req.items() if k not in ('rqid', 'session_id', 's_keyword')}
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    old = store.get_meta(conn, key, '')
    if old:
        record = json.loads(old)
        if record['fingerprint'] != digest: raise ValueError('conflicting Sprint retry')
        return key, digest, record['response']
    return key, digest, None


def _signing_price(player, kind='STANDARD', *, card_type=None):
    """Project price from the current native overall; see internal ml_economy."""
    category = ml_economy.card_category(card_type if card_type is not None else player.get('_card_type'))
    return ml_economy.player_price(player.get('parameters'), card_type=category, free=kind == 'FREE')


def _market_level_one(player, definition=None):
    source = definition if definition is not None else player
    entry = copy.deepcopy(source)
    entry['gameplayer_id'] = copy.deepcopy(player['gameplayer_id'])
    info = entry.get('level_info') or {}
    level = info.get('level', 1)
    if level > 1:
        base = entry.get('_careerplan_base_parameters')
        if isinstance(base, list) and len(base) == 147:
            entry['parameters'] = base
        elif info.get('customize_point', 0) < 2 * (level - 1):
            raise ValueError('unavailable Sprint level-one player parameters')
    costs = player_training.level_curve(entry)
    entry['level_info'] = dict(info, level=1, exp_total=0, exp_current_level=0, customize_point=0)
    entry['level_info'] = player_training.level_info_view(entry, costs)
    entry['_level_training_curve'] = costs
    if definition is None and level > 1:
        entry['additional_skill_id'] = []
        entry['additional_position'] = []
    return entry


def _market_players(conn, kind, library, *, search_info=None, for_purchase=False):
    import pending_cards
    # Owned players are already in the player's warehouse: quarantine only
    # controls new acquisitions, never the "sign from my team" list.
    blocked = pending_cards.ids(conn) if kind != 'MYTEAM' else set()
    players = (store.players(conn) if kind == 'MYTEAM'
               else content()['starter_players'] if kind == 'FREE'
               else library() if library else [])
    if kind == 'MYTEAM' and players:
        import managed_card_pool
        definitions = {p['gameplayer_id']['id']: p for p in
                       (library() if library else managed_card_pool.library(conn))}
        market = []
        for player in players:
            try:
                market.append(_market_level_one(player, definitions.get(player['gameplayer_id']['id'])))
            except (KeyError, TypeError, ValueError):
                continue
        players = market
    if search_info:
        from gate_logic import GateLogic
        # Name, nation, league, ratings and skill metadata are private. Apply
        # the native search while they still exist, before building wire rows.
        players = GateLogic._scout_filter(players, search_info)
        if search_info.get('sort_type') != 'PRICE':
            players = GateLogic._scout_sort(players, search_info)
    categories = {}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone():
        categories = {str(cid): card_type for cid,card_type in conn.execute('SELECT card_id,card_type FROM managed_cards')}
    result = []
    for p in players:
        identity = p.get('gameplayer_id') if isinstance(p, dict) else None
        if not isinstance(identity, dict):
            continue
        if str(identity.get('id')) in blocked:
            continue
        try:
            if kind != 'MYTEAM':
                p = _market_level_one(p)
            training_curve = p['_level_training_curve']
            p = store.wire_player(p, 'list')
            # Price the same canonical current array sent to the native list.
            # Valid legacy 145/149 definitions must not disappear merely
            # because pricing ran before the existing wire-layout adapter.
            price = _signing_price(p, kind, card_type=categories.get(str(identity.get('id'))))
            if for_purchase:
                p['_level_training_curve'] = training_curve
        except (KeyError, TypeError, ValueError):
            # One malformed definition must not blank the whole contract list.
            continue
        if len(p.get('parameters', [])) != 147:
            continue
        if kind != 'MYTEAM':
            p['gameplayer_id']['serial'] = 0
        result.append(dict(player_info=p, price=price, is_sale='NO'))
    if not result and kind == 'MYTEAM':
        # The contract screen's native-team tab must never be blank; the
        # starter roster is a valid free fallback when the warehouse is empty.
        return _market_players(conn, 'FREE', None)
    if search_info and search_info.get('sort_type') == 'PRICE':
        result.sort(key=lambda row: row['price'], reverse=search_info.get('ascending_order') != 'YES')
    return result


def _market_coaches(conn, kind):
    import coach_shop
    coaches = store.coaches(conn) if kind == 'MYTEAM' else coach_shop.signable_definitions(conn).values()
    result = []
    for coach in coaches:
        try:
            result.append(dict(coach_info=coach_affiliations.apply(coach), price=ml_economy.coach_price(coach)))
        except (TypeError, ValueError):
            continue
    return result


def _release_interrupted_match(conn, s, req, session_token):
    active = s.get('active') or {}
    if (session_token is not None and active.get('started')
            and active.get('opponent_request_session') != session_token):
        s['active'], _ = protocol.prepare_active_for_request(
            conn, protocol.ML, active, req, session_token)


def _mutation(conn, mid, req, s, library, career_template, *, session_token=None):
    if mid == 'CMD_SET_EVENT_ENTER':
        # Native team selection precedes INFO/CREATE. 77f3bac serializes these
        # exact fields; CREATE's 5967 is the starter roster, not the club chosen
        # here. Save the real choice so cancellation/re-entry cannot lose it.
        team = req.get('select_team_id'); comp = req.get('select_compe_unit_id', 0)
        replace = req.get('replace_team_id', 0)
        if type(team) is not int or type(comp) is not int or type(replace) is not int:
            raise ValueError('invalid Sprint selection')
        if s.get('schema') == 2 and s.get('schedule_v2'):
            # The native resume path serializes the zero defaults (and can
            # carry the event-level 65535 competition sentinel) when the club
            # was already registered.  Keep the registered club and return it;
            # The club is fixed after the first selection.
            if team in (0, s['team_id']) and comp in (0, 65535, s['competition_id']):
                _release_interrupted_match(conn, s, req, session_token)
                return s, {}
            raise ValueError('Sprint club already selected')
        if team == 0:
            raise ValueError('Sprint club was not selected')
        if s: store.set_meta(conn, 'ml_event_legacy_state_'+str(load_config()['event_id']), json.dumps(s))
        # The event tile may hand back its own 65535 compe sentinel; the league
        # is derived from the selected club in that case.
        s = _new_season({}, team, 0 if comp == 65535 else comp, replace, conn=conn)
        s['_initial_squad_pending'] = True
        # Root's native c88==0 gate issues CREATE. The valid chosen league and
        # schedule already exist; return them in INFO without skipping CREATE.
        s['ml_event_team']['squad']['selected_team_id'] = 0
        return s, {}
    if mid == 'CMD_CREATE_ML_EVENT_SQUAD':
        data = req.get('squad_data')
        if not isinstance(data, dict) or not isinstance(data.get('squad_data'), dict): raise ValueError('double squad required')
        if s.get('schema') == 2:
            if (s.get('active') or {}).get('started'): raise ValueError('finish active Sprint match first')
            initial = s.get('_initial_squad_pending') and data.get('selected_team_id') == ORIGINAL_TEAM_ID
            if not initial and data.get('selected_team_id') != s['team_id']: raise ValueError('Sprint club already selected')
        else:
            if s: store.set_meta(conn, 'ml_event_legacy_state_'+str(load_config()['event_id']), json.dumps(s))
            s = _new_season({}, data.get('selected_team_id'), conn=conn)
        candidate = copy.deepcopy(data)
        if s.get('_initial_squad_pending') and data.get('selected_team_id') == ORIGINAL_TEAM_ID:
            # 7abda38 creates the native starter plan with serial=0. Only this
            # first CREATE may bind those exact 23 IDs to independent ML copies;
            # normal edits, purchases and match results still require serials.
            expected = {p['gameplayer_id']['id']: p['gameplayer_id'] for p in content()['starter_players']}
            seen = set()
            for slot in candidate['squad_data'].get('player_list') or []:
                identity = slot.get('gameplayer_id') if isinstance(slot, dict) else None
                if identity == {'id': 0, 'serial': 0}: continue
                if not isinstance(identity, dict): raise ValueError('missing initial Sprint player')
                pid, serial = identity.get('id'), identity.get('serial')
                if type(pid) is not int or pid not in expected or pid in seen or type(serial) is not int or serial not in (0, expected[pid]['serial']):
                    raise ValueError('invalid initial Sprint identity')
                seen.add(pid); slot['gameplayer_id'] = copy.deepcopy(expected[pid])
            if seen != set(expected): raise ValueError('incomplete initial Sprint roster')
            candidate['selected_team_id'] = s['team_id']
        _set_squad(s, candidate)
        s.pop('_initial_squad_pending', None)
        return s, dict(ml_event_team=_team(s, conn=conn))
    if s.get('schema') != 2: raise ValueError('Sprint team not created')
    if s.get('_initial_squad_pending'): raise ValueError('finish initial Sprint squad first')
    if mid == 'CMD_SEND_ML_EVENT_RESTART':
        if (s.get('active') or {}).get('started'): raise ValueError('finish active Sprint match first')
        old = copy.deepcopy(s)
        if old.get('active'): store.set_meta(conn, 'efootxi_match_abandoned_'+protocol.ML+'_'+str(old['active']['game_id']), '1')
        _archive(conn, old)
        s = _new_season(old, old['team_id'], old['competition_id'], conn=conn)
        return s, dict(_ml_result(s), schedule=_schedule(s, conn=conn), league_compe_unit_id=s['competition_id'],
                       level_point_list=_levels(), team_eng_name=s['ml_event_team']['team_eng_name'])
    if mid == 'CMD_SET_ML_EVENT_SQUAD_INFO':
        # The registered event can open its lineup directly after INFO.
        _release_interrupted_match(conn, s, req, session_token)
    if (s.get('active') or {}).get('started'): raise ValueError('finish active Sprint match first')
    if mid == 'CMD_SET_ML_EVENT_SQUAD_INFO':
        data = req.get('squad_data')
        if not isinstance(data, dict) or data.get('selected_team_id') != s['team_id']: raise ValueError('different Sprint club')
        candidate = copy.deepcopy(data); _set_squad(s, candidate)
        return s, dict(achievement_notification=[])
    if mid == 'CMD_BUY_ML_EVENT_LIFE':
        count = req.get('num')
        if type(count) is not int or not 1 <= count <= 99: raise ValueError('invalid life count')
        cfg = load_config()
        s['life'] = cfg['initial_life'] if cfg.get('unlimited_life', True) else min(cfg['initial_life'], s['life']+count)
        return s, dict(life_info=_progress(s)['life_info'], coin_info={})
    if mid == 'CMD_BUY_ML_EVENT_MARKET_PLAYER':
        target = req.get('target_player')
        if not isinstance(target, dict): raise ValueError('missing market player')
        pid = protocol.positive_id(target.get('id')); serial = target.get('serial')
        if type(serial) is not int or serial < 0: raise ValueError('invalid market identity')
        kinds = ('MYTEAM',) if serial else ('FREE', 'STANDARD')
        candidates = [row for kind in kinds for row in _market_players(conn, kind, library, for_purchase=True)]
        found = next((p for p in candidates if p['player_info']['gameplayer_id'] == target), None)
        if found is None or s['points'] < found['price']: raise ValueError('unknown, pending or unaffordable player')
        current = s['ml_event_team']['player_list']
        if len(current) >= 40 or any(p['gameplayer']['gameplayer_id']['id'] == pid for p in current): raise ValueError('roster full or duplicate')
        player = copy.deepcopy(found['player_info']); s['serial'] = s.get('serial', 100)+1
        player['gameplayer_id']['serial'] = s['serial']; player.update(games=0, goal=0, assist=0, red_card=0, is_lock='NO')
        wrapper = _wrapper(player, found['price']//2); current.append(wrapper); s['points'] -= found['price']
        return s, dict(point=s['points'], gameplayer=dict(wrapper, gameplayer=_wire(player)))
    if mid == 'CMD_BUY_ML_EVENT_MARKET_COACH':
        target = req.get('coach_id'); found = None
        for kind in ('MYTEAM', 'STANDARD'):
            found = next((c for c in _market_coaches(conn, kind) if c['coach_info']['coach_id'] == target), None)
            if found: break
        if not found or s['points'] < found['price']: raise ValueError('unknown coach or insufficient points')
        coaches = s['ml_event_team']['coach_list']
        if any(c['coach_id']['id'] == target['id'] for c in coaches): raise ValueError('duplicate coach')
        coach = copy.deepcopy(found['coach_info']); s['serial'] = s.get('serial', 100)+1
        coach['coach_id']['serial'] = s['serial']; coaches.append(coach); s['points'] -= found['price']
        return s, dict(point=s['points'], coach=coach, achievement_notification=[])
    if mid == 'CMD_SELL_ML_EVENT_PLAYER':
        ids = req.get('gameplayer_id_list')
        if not isinstance(ids, list) or not ids: raise ValueError('missing sell list')
        keys = {_identity(v) for v in ids}
        if len(keys) != len(ids): raise ValueError('duplicate sell identity')
        rows = s['ml_event_team']['player_list']; sold = [r for r in rows if _identity(r['gameplayer']['gameplayer_id']) in keys]
        if len(sold) != len(keys) or len(rows)-len(sold) < 11: raise ValueError('invalid Sprint sale')
        in_squad = {_identity(p['gameplayer_id']) for p in s['ml_event_team']['squad']['squad_data']['player_list'] if p.get('gameplayer_id') != {'id': 0, 'serial': 0}}
        if keys & in_squad or any(r['gameplayer'].get('is_lock') == 'YES' for r in sold): raise ValueError('remove or unlock before sale')
        gain = sum(r['sell_point'] for r in sold); s['points'] += gain
        s['ml_event_team']['player_list'] = [r for r in rows if r not in sold]
        return s, dict(gain_point=gain, point=s['points'])
    if mid == 'CMD_USE_ML_EVENT_CAREERPLAN':
        from player_operations import AUTO_GROUP_INDICES
        uses = req.get('gameplayer_use_list')
        if not isinstance(uses, list) or not 1 <= len(uses) <= 40: raise ValueError('invalid career list')
        players = {_identity(r['gameplayer']['gameplayer_id']): r for r in s['ml_event_team']['player_list']}
        result = []; seen = set()
        for use in uses:
            key = _identity(use.get('gameplayer_id'))
            if key in seen or key not in players: raise ValueError('invalid career player')
            seen.add(key); wrapper = players[key]; p = wrapper['gameplayer']; allocation = {}
            for row in use.get('use_list') or []:
                name, points = row.get('parameter_type'), row.get('point')
                if row.get('type') != 'PARAMETER' or name not in AUTO_GROUP_INDICES or name in allocation or type(points) is not int or not 0 <= points <= 1000: raise ValueError('invalid ability allocation')
                _count(points); allocation[name] = points
            budget = p['level_info']['customize_point']+sum(p.get('_ml_allocation', {}).values())
            if sum(allocation.values()) > budget: raise ValueError('insufficient ability points')
            base = p.setdefault('_careerplan_base_parameters', list(p['parameters'])); params = list(base)
            for name, spent in allocation.items():
                for i in AUTO_GROUP_INDICES[name]: params[i] = min(127, params[i]+_count(spent))
            p['parameters'] = params; p['_ml_allocation'] = allocation
            p['level_info']['customize_point'] = budget-sum(allocation.values())
            result.append(dict(careerplan_result=dict(gameplayer=_wire(p), careerplan_list=_career_list(p, career_template)), sell_point=wrapper['sell_point']))
        return s, dict(careerplan_result_list=result)
    if mid == 'CMD_SEND_ML_EVENT_PROCEED':
        fx, match, side = _current(s); skip = req.get('is_skip_match')
        if skip not in ('YES', 'NO'): raise ValueError('invalid skip flag')
        if _manual(s['fixture']) and skip != 'YES':
            # Player-controlled fixture: "开赛" first advances the other league
            # matches.  Return those CPU results now, but leave the user's match
            # and the fixture index untouched; the client opens the match via
            # CMD_GET_VSCOM_OPPONENT and settles it through the common result.
            rows = [m for m in _cpu_matches(s, fx, conn=conn)
                    if s['team_id'] not in (m['home_team_id'], m['away_team_id'])]
            return s, dict(auto_match_result_list=rows)
        if _life(s) <= 0: raise ValueError('replenish life')
        level = req.get('cpu_level')
        if level in NATIVE_LEVELS: s['cpu_level'] = level
        ours = _own_profile(s, conn=conn)
        opposing = _opposing_profile(s, match, conn=conn)
        economy_inputs = dict(own_strength=ours['overall'], opponent_strength=opposing['overall'],
                              cpu_level=s.get('cpu_level') or 'HARD')
        synergy_inputs = _freeze_synergy(s, conn=conn, own_profile=ours, opponent_profile=opposing)
        pair = (ours, opposing) if side == 'HOME' else (opposing, ours)
        # This explicit skip command is an automatic fixture, not a missing
        # score fallback for a started/played real-user match.
        if (s.get('active') or {}).get('started'):
            raise ValueError('started_real_match_cannot_be_auto_simulated')
        context_id = f'SPRINT:skip:{s["competition_id"]}:{s["season"]}:{s["fixture"]}:' \
                     f'{match["home_team_id"]}:{match["away_team_id"]}'
        score = match_simulation.simulate(_seed(s, 'auto'),
            dict(id=context_id, stage='league', mode='SPRINT',
                 needs_extra_time=False, simulation_scope='ai_v_ai'), *pair)
        home, away = score['home_goals'], score['away_goals']
        events = _goal_events(s, match, home, away)
        _, matches = _settle(s, home, away, manual=False, conn=conn,
                             economy_inputs=economy_inputs, synergy_inputs=synergy_inputs, auto_events=events)
        return s, dict(auto_match_result_list=matches,
            skip_match_result=dict(extra_match_result=_skip_extra(s),
                skip_match_score_list=events))
    if mid == 'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO':
        # No unverified asset-backed story labels are fabricated by this ruleset.
        if req.get('choices_info_list') != [] or req.get('fixture') != s['fixture']: raise ValueError('unknown episode choice')
        # 0783a188 uses the same 07555f94 experience records as public match
        # results, ordinary full players, and 075818c8 ML state updates. Send
        # persisted growth, never train a second time on this confirmation.
        return s, dict(ml_event_match_result_list=[], episode_update_info=dict(
            gameplayer_exp_list=copy.deepcopy(s.get('last_growth', [])),
            gameplayer_list=[_wire(r['gameplayer']) for r in s['ml_event_team']['player_list']],
            ml_event_player_list=_updates(s)))
    # LOCK's command name is known; its serializer contract is not recovered.
    raise ValueError('unrecovered Sprint operation')


def handle(conn, mid, req, resp, *, library=None, career_template=None, session_token=None):
    if not enabled() or ('event_id' in req and not matches_event(req, allow_empty=True)): return unsupported(mid, req)
    if mid == 'CMD_SEND_ML_EVENT_RESTART' and req.get('is_change_team', 'NO') != 'NO':
        return unsupported(mid, req)
    if mid == 'CMD_GET_ML_EVENT_INFO': return info(conn, resp, req, career_template=career_template)
    try:
        if mid == 'CMD_GET_ML_EVENT_EPISODE_HISTORY': return _reply(mid, req, resp, ml_event_episode_list=[])
        if mid.startswith('CMD_GET_ML_EVENT_MARKET_'):
            kind = mid.split('MARKET_', 1)[1].split('_', 1)[0]
            info = req.get('search_info') or {}
            if not isinstance(info, dict):
                raise ValueError('invalid Sprint market search')
            if mid.endswith('COACHLIST'):
                rows = _market_coaches(conn, kind)
                if kind == 'STANDARD':
                    import coach_shop
                    rows = coach_shop.query(rows, info, payload_key='coach_info')
            else:
                rows = _market_players(conn, kind, library, search_info=info if kind == 'STANDARD' else None)
            start = req.get('start_index', 0)
            if type(start) is not int or start < 0: raise ValueError('invalid market page')
            field, total = ('market_coach_list', 'marketcoach_list_total') if mid.endswith('COACHLIST') else ('gameplayer_list', 'gameplayer_list_total')
            if kind == 'STANDARD':
                fields = {field: rows[start:start+100], total: len(rows)}
            else:
                fields = {field: rows, total: len(rows)}
            return _reply(mid, req, resp, **fields)
        my_league.begin(conn)
        key, fingerprint, cached = _receipt(conn, mid, req, session_token=session_token)
        if cached is not None: conn.commit(); return dict(cached, rqid=req.get('rqid'))
        s, fields = _mutation(conn, mid, req, load_state(conn), library, career_template,
                              session_token=session_token)
        save_state(conn, s); out = _reply(mid, req, resp, **fields)
        store.set_meta(conn, key, json.dumps(dict(fingerprint=fingerprint, response=out)))
        protocol.remember_mode(conn, protocol.ML)
        store.log_event(conn, 'ml_event_mutation', dict(command=mid, season=s['season'], fixture=s['fixture']))
        conn.commit()
        if mid in ('CMD_SET_ML_EVENT_SQUAD_INFO','CMD_SEND_ML_EVENT_PROCEED','CMD_SEND_ML_EVENT_RESTART',
                   'CMD_CREATE_ML_EVENT_SQUAD','CMD_USE_ML_EVENT_CAREERPLAN'):
            _publish_spirit(s, conn)
        return out
    except (ValueError, KeyError, TypeError, StopIteration):
        conn.rollback(); return unsupported(mid, req)
    except Exception:
        conn.rollback(); raise


def prepare(conn, req, *, session_token=None):
    mid = 'CMD_GET_VSCOM_OPPONENT'
    if not matches_event(req, allow_empty=req.get('match_category') == protocol.ML_CATEGORY):
        return unsupported(mid, req)
    if req.get('match_category') in (None, ''):
        req = dict(req, match_category=protocol.ML_CATEGORY)
    my_league.begin(conn)
    try:
        s = _state_required(conn); fx, match, side = _current(s)
        _cpu_matches(s, fx, conn=conn)
        if _life(s) <= 0: raise ValueError('replenish life')
        s['life'] = _life(s)
        level = req.get('cpu_level') or 'HARD'
        # Accept the display enum some clients send for the four event levels.
        level = {'PROFESSIONAL': 'HARD', 'TOP_PLAYER': 'VERYHARD', 'TOPP PLAYER': 'VERYHARD',
                 'SUPERSTAR': 'HARDEST', 'SUPER_STAR': 'HARDEST'}.get(str(level).upper(), level)
        if level not in NATIVE_LEVELS: raise ValueError('invalid difficulty')
        a, intent = protocol.prepare_active_for_request(conn, protocol.ML, s.get('active'), req, session_token)
        if a and a.get('started') and a['opponent']['cpu_level'] != level: raise ValueError('started_match_difficulty_changed')
        if not a:
            opponent = match['away_team_id'] if side == 'HOME' else match['home_team_id']
            out = ziru_data.ml_get_vscom_opponent()
            out.update(game_id=protocol.next_game_id(conn), side='AWAY' if side == 'HOME' else 'HOME', cpu_level=level)
            out['team_data'].update(base_team_id=opponent, team_name=ziru_data.team_label(opponent),
                team_name_short=(ziru_data.team_names().get(str(opponent)) or {}).get('short', ''))
            a = dict(game_id=out['game_id'], fixture=s['fixture'], season=s['season'], side=side,
                started=False, opponent=out, match_category=req.get('match_category'))
        a['opponent']['cpu_level'] = level
        s['cpu_level'] = level
        a.update(intent); s['active'] = a; save_state(conn, s); protocol.remember_mode(conn, protocol.ML)
        conn.commit()
        out = _reply(mid, req, a['opponent'])
        team = out.get('team_data') or {}
        labels = ziru_data.team_names().get(str(team.get('base_team_id')))
        if labels:
            team.update(team_name=labels['name'], team_name_short=labels['short'])
        return out
    except (ValueError, KeyError, TypeError, StopIteration):
        conn.rollback(); return unsupported(mid, req)
    except Exception:
        conn.rollback(); raise


def start(conn, resp, req):
    mid = 'CMD_START_GAME'; my_league.begin(conn)
    try:
        if protocol.resolve_mode(conn, req, include_receipts=False) != protocol.ML: raise ValueError('wrong mode')
        if any(k in req and not isinstance(req[k], list) for k in ('player_list_home', 'player_list_away')):
            raise ValueError('invalid requested roster')
        s = _state_required(conn); a = s['active']; entries, plan, coach = _entries(s)
        if a['fixture'] != s['fixture'] or a['season'] != s['season']: raise ValueError('stale fixture')
        if a.get('start_response'): conn.commit(); return _reply(mid, req, a['start_response'])
        out = ziru_data.ml_start_game()
        wire_plan = copy.deepcopy(plan)
        settings = wire_plan['match_plan_settings']
        settings['order'] = _invert_order(settings['order'])
        out['squad_data_home'].update(player_list=entries, team_id=s['team_id'], squad_gameplan=wire_plan, coach=coach)
        opponent = a['opponent']['team_data']['base_team_id']
        out['uniform_list_home'].update(base_team_id=s['team_id'], uniform_list=store.default_uniforms(s['team_id']))
        out['uniform_list_away'].update(base_team_id=opponent, uniform_list=store.default_uniforms(opponent))
        if isinstance(out.get('commentary_info'), dict): out['commentary_info']['first_match_player_list'] = [p['gameplayer_id'] for p in entries]
        match_sides.place_controlled_start(out, a['side']); out = _reply(mid, req, out, game_id=a['game_id'])
        a.update(started=True, start_response=out, user_id=req.get('user_id', 0),
            synergy_inputs=_freeze_synergy(s, ml_synergy.context(entries, plan, coach), conn=conn),
            economy_inputs=dict(own_strength=_own_profile(s, conn=conn)['overall'],
                                opponent_strength=_opposing_profile(s, _current(s)[1], conn=conn)['overall'],
                                cpu_level=a['opponent']['cpu_level']))
        save_state(conn, s); conn.commit(); return out
    except (ValueError, KeyError, TypeError):
        conn.rollback(); return unsupported(mid, req)
    except Exception:
        conn.rollback(); raise


def finish(conn, resp, req):
    mid = 'CMD_GET_VSCOM_GAME_RESULT'; my_league.begin(conn)
    try:
        if protocol.resolve_mode(conn, req) != protocol.ML: raise ValueError('wrong mode')
        gid = protocol.match_id(req); key = protocol.receipt_key(protocol.ML, gid)
        cached = store.get_meta(conn, key, '')
        metadata_key = 'efootxi_match_receipt_'+protocol.ML+'_'+str(gid)
        if cached:
            metadata = json.loads(store.get_meta(conn, metadata_key)); resolved = protocol.outcome(req, metadata)
            if protocol._fingerprint(resolved) != metadata['fingerprint']: raise ValueError('conflicting result retry')
            conn.commit(); return dict(json.loads(cached), rqid=req.get('rqid'))
        s = _state_required(conn); a = s.get('active')
        if not a or not a.get('started') or a['fixture'] != s['fixture']: raise ValueError('result before start')
        resolved = protocol.outcome(req, a)
        performance = _manual_statistics(req, a, resolved)
        result, _ = _settle(s, resolved['home'], resolved['away'], manual=True, performance=performance,
                            forfeit=resolved['gave_up'], conn=conn)
        out = ziru_data.ml_game_result(); end = out['game_end_result']; mr = end['match_result']
        normal, abnormal = protocol.end_reasons(protocol.ML, resolved)
        mr.update(game_res=result, gameend_reason=normal, abnormalend_reason=abnormal,
                  score_data=dict(home_score=resolved['home'], away_score=resolved['away']))
        pdata = mr.get('player_data') or {}; pdata.update(team_id=s['team_id'], side=a['side'], user_id=a['user_id'], rating=0, oldrating=0, cont_win_num=0)
        if isinstance(pdata.get('user_info'), dict): pdata['user_info'].update(user_id=a['user_id'], user_name=store.get_meta(conn, 'user_name', ''))
        mr['player_data'] = pdata; extra = end['extra_match_result']
        for field in ('league_match_result', 'season_match_result', 'event_match_result', 'gameplayer_update_info', 'gameplayer_exp_list', 'get_trial_present', 'user_compe_core_info'): extra[field] = []
        extra['ml_event_match_result'] = _ml_result(s)
        # Native BP_MenuMlEventUpdatePlayerExperience.CreateForMlEvent consumes
        # the shared experience schema for the independent ML player store.
        extra['gameplayer_exp_list'] = copy.deepcopy(s.get('last_growth', []))
        extra['campaign_pass_result'] = dict(progress_info=dict(count=0), received_random_reward=None, stage_progress_info=dict(current_stage=0), achieved_mission_id_list=[], collection_progress_info=None)
        for field in ('achievement_notification', 'sheet_list', 'fame_notification', 'fameIdList', 'revealed_bingo_link_card_list', 'empty_slot_info_list'): end[field] = []
        if isinstance(end.get('analyst_get_game_result_info'), dict): end['analyst_get_game_result_info'].update(advice_info_match_list=[], analyse_json='[]', advice_json='[]')
        out = _reply(mid, req, out); save_state(conn, s); protocol.save_receipt(conn, protocol.ML, req, out, resolved)
        store.set_meta(conn, metadata_key, json.dumps(dict(side=a['side'], fingerprint=protocol._fingerprint(resolved), match_category=a.get('match_category'))))
        store.log_event(conn, 'ml_event_result', dict(game_id=gid, season=s['season'], fixture=a['fixture'], result=result, score=[resolved['home'], resolved['away']]))
        conn.commit()
        _publish_spirit(s, conn)
        return out
    except (ValueError, KeyError, TypeError):
        conn.rollback(); return unsupported(mid, req)
    except Exception:
        conn.rollback(); raise
