"""Native event protocol adapter for isolated cup services."""
from __future__ import annotations

import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import cup_competition as rules
import cup_i18n as i18n
import cup_report
import cup_mission
import cup_native_lineup
import cup_native_overview
import cup_selection
import custom_stadium
from cup_match_wire import legacy_history, read_score
from cup_service import COMPETITIONS, CONTEXT_COMMANDS, EVENTS, MODES, CupError

LIST_COMMANDS = frozenset(('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO'))
GROUP_DRAW_COMMAND = 'CMD_GET_EVENT_COMPE_GROUP_STAGE_DRAW'
TOURNAMENT_DRAW_COMMAND = 'CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST'
HISTORY_COMMAND = 'CMD_GET_GAMERESULT_LIST'
NATIVE_HISTORY_CATEGORY = 'EVENT_CHALLENGE_CUSTOM'
CUP_MATCH_CATEGORIES = (None, '', 'EVENT_COM', 'EVENT_SQUAD_CHALLENGE', NATIVE_HISTORY_CATEGORY)
COMPETITION_COMMANDS = frozenset((
    'CMD_CHECK_EVENT_COMPE_USER', 'CMD_ENTER_EVENT_COMPE', 'CMD_GET_EVENT_COMPE_INFO',
    GROUP_DRAW_COMMAND, TOURNAMENT_DRAW_COMMAND,
))
LIFECYCLE_COMMANDS = frozenset(('CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT',
                              'CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT'))
ROUTING_COMMANDS = CONTEXT_COMMANDS | COMPETITION_COMMANDS | LIFECYCLE_COMMANDS | frozenset((
    'CMD_SET_EVENT_ENTER', 'CMD_ENTER_EVENT_COMPE', 'CMD_SET_EVENT_LEAVE',
    'CMD_SET_MYCLUB_SQUAD_INFO'))
CUP_ARTWORK = {'UCL': ('ucl-list', 'ucl-announce'), 'WORLD_CUP': ('world-cup-list', 'world-cup-announce'),
               'EURO': ('euro-list', 'euro-announce')}
PERMANENT_EVENT_END = 2147483647  # Same signed-time bound as the local Sprint event.
EVENT_IDS = frozenset(value for pair in EVENTS.values() for value in pair)
COMPE_IDS = frozenset(value for pair in COMPETITIONS.values() for value in pair)
REASONS = {
    'cup_native_resources_incomplete': '赛事资源尚未就绪 / Competition resources are not ready.',
    'cup_gateway_unavailable': '赛事暂不可用 / Competition is unavailable.',
    'replacement_team_required': '请选择参赛球队 / Select a team.',
    'replacement_seat_required': '请选择被替换的参赛席位 / Select the participant to replace.',
    'cup_not_entered': '请先选择球队并进入赛事 / Enter the competition first.',
    'cup_team_eliminated': '本队已淘汰，请重新选择球队开启新一届 / Your team was eliminated. Select a team for a new edition.',
    'owned_cup_plan_required': '请保存符合球队归属的完整比赛计划 / Save an eligible team plan.',
    'card_belongs_to_another_club': '阵容中有球员不符合所选俱乐部的参赛条件 / Some players are ineligible for the selected club.',
    'card_belongs_to_another_country': '阵容中有球员不符合所选国家队的参赛条件 / Some players are ineligible for the selected national team.',
    'card_belongs_to_another_national_team': '阵容中有球员不符合所选国家队的参赛条件 / Some players are ineligible for the selected national team.',
    'empty_starting_slot': '请补齐首发十一人 / Fill all eleven starting positions.',
    'owned_instance_missing': '阵容中有已失效的球员卡，请在比赛计划中更换 / Replace the unavailable card in Game Plan.',
    'cup_coach_not_owned': '请在比赛计划中重新选择主教练 / Select your manager again in Game Plan.',
    'cup_game_plan_required': '请先保存完整的杯赛比赛计划 / Save a complete cup Game Plan first.',
}


def _identity(value):
    if (isinstance(value, str) and len(value) <= 19 and value.isascii()
            and value.isdecimal() and value == str(int(value))):
        value = int(value)
    if type(value) is not int or not 0 < value < 2**63:
        raise CupError('invalid_cup_request_identity')
    return value


def _competition_parent(mid, value):
    parent = _possible_identity(value)
    if mid in (GROUP_DRAW_COMMAND, TOURNAMENT_DRAW_COMMAND):
        # The group and tournament writers (0x780ecf4 and 0x7815c44)
        # both serialize the selected child under event_compe_id.
        for mode, events in EVENTS.items():
            if parent in events:
                return COMPETITIONS[mode][events.index(parent)]
    return parent


def _request(mid, req):
    if not isinstance(req, dict):
        raise CupError('invalid_cup_request')
    out = copy.deepcopy(req)
    # The native Dream Team challenge activity uses this category. Normalize
    # only after _potential has established this request's cup ownership.
    if out.get('match_category') in ('EVENT_SQUAD_CHALLENGE', NATIVE_HISTORY_CATEGORY):
        out['match_category'] = 'EVENT_COM'
    nested = out.get('match_result')
    if nested is not None and not isinstance(nested, dict):
        raise CupError('invalid_cup_match_result')
    supplied = [out[key] for key in ('game_id', 'match_id') if out.get(key) is not None]
    if isinstance(nested, dict) and nested.get('game_id') is not None:
        supplied.append(nested['game_id'])
    ids = [_identity(value) for value in supplied]
    if len(set(ids)) > 1:
        raise CupError('conflicting_game_identity')
    if ids:
        out['game_id'] = ids[0]
        out.pop('match_id', None)
    for key in ('event_id', 'compe_unit_id'):
        if out.get(key) is not None:
            out[key] = _identity(out[key])
    if mid in COMPETITION_COMMANDS and out.get('event_compe_id') is not None:
        # These native commands address the parent competition. Keep the
        # incoming field for the reply and normalize it for cup ownership.
        parent = _identity(_competition_parent(mid, out['event_compe_id']))
        if out.get('compe_unit_id', parent) != parent:
            raise CupError('conflicting_cup_identity')
        out['compe_unit_id'] = parent
    return out


def _ok(mid, req, **fields):
    return dict(fields, msgid=mid, rqid=req.get('rqid'), result='NOERR')


def _publish_group_overview(mode, labels):
    try:
        from java import jclass
        jclass('org.efootballrevival.bootstrap.NativeCupOverviewData').publish(
            EVENTS[mode][0], json.dumps(labels, ensure_ascii=False, separators=(',', ':')))
    except Exception:
        # The original game widgets can still display the native team rows.
        return


def _publish_overview_menu_title(mode, language):
    try:
        from java import jclass
        jclass('org.efootballrevival.bootstrap.NativeCupOverviewData').publishMenuTitle(
            EVENTS[mode][0], i18n.labels(language)['overview'])
    except Exception:
        # Resource updates can run with the previous bootstrap until the APK is updated.
        return


def _publish_competition_overview(mode, report):
    try:
        from java import jclass
        jclass('org.efootballrevival.bootstrap.NativeCupOverviewData').publishReport(
            EVENTS[mode][0], json.dumps(report, ensure_ascii=False, separators=(',', ':')))
    except Exception:
        # Older bootstrap versions use the published group labels and the original draw.
        return


def _publish_overview_screen(mode, edition, state, language):
    try:
        from java import jclass
        publish = jclass('org.efootballrevival.bootstrap.CupOverviewPage').publish
    except Exception:
        # A resource-only update may run on an APK with the earlier native view.
        return False
    from cup_overview_screen import competition_screen
    screen = competition_screen(mode, edition, state, language)
    encoded = json.dumps(screen, ensure_ascii=False, separators=(',', ':'))
    try:
        return bool(publish(EVENTS[mode][0], encoded))
    except Exception:
        return False


def _publish_round_title(mode, title):
    try:
        from java import jclass
        jclass('org.efootballrevival.bootstrap.NativeCupOverviewData').publishRoundTitle(EVENTS[mode][1], title)
    except Exception:
        return


def _publish_activity_difficulty(service, mode, state):
    try:
        from java import jclass
        level = cup_mission.CPU_LEVELS.index(service.saved_cpu_level(mode, state))
        jclass('org.efootballrevival.bootstrap.CupCenterUi').publishNativeDifficulty(
            EVENTS[mode][0], state['_instance'] if state else '', level,
            i18n.language(service.conn) in ('zha', 'chi', ''))
    except Exception:
        # The gateway and saved value also work when the Android UI is absent.
        return


def _ios_runtime():
    try:
        from java import jclass  # noqa: F401
        return False
    except Exception:
        return True


def _ios_auto_seat(service, mode, edition, team):
    """iOS (x35): the stock iOS team picker has no seat picker (Android shows its own overlay).
    Give a non-participating team the last official seat that the eligibility rules accept."""
    try:
        from java import jclass  # noqa: F401  Android keeps its explicit seat choice.
        return None
    except Exception:
        pass
    import cup_eligibility as eligibility
    registry = {int(key): value for key, value in service.catalogue['registry'].items()}
    ids = [row['id'] for row in edition['teams']]
    for seat in reversed(ids):
        try:
            eligibility.replace_team(mode, ids, seat, team, registry=registry)
            return seat
        except Exception:
            continue
    return None


def _ios_log(event, **fields):
    """x37f: one JSON line on stderr (kept in stdout-stderr.log on iOS)."""
    try:
        import json as _json
        import sys as _sys
        _sys.stderr.write('[efx-cup] ' + _json.dumps(dict(event=event, **fields), default=str) + '\n')
    except Exception:
        pass


IOS_VI = {  # x37h: Vietnamese text for the iOS Giải đấu cards (the iOS font has no CJK glyphs)
    'UCL': ('Cúp C1 châu Âu', '36 CLB đá 8 trận vòng phân hạng. Hạng 1–8 vào thẳng vòng 16 đội, hạng 9–24 đá '
            'play-off tranh 8 suất còn lại. Play-off đến bán kết đá lượt đi – lượt về, chung kết 1 trận.'),
    'WORLD_CUP': ('World Cup', '48 đội chia 12 bảng, mỗi đội đá 3 trận. Hai đội đầu mỗi bảng và 8 đội hạng ba '
                  'tốt nhất vào vòng 32 đội. Vòng loại trực tiếp đá 1 trận.'),
    'EURO': ('EURO', '24 đội chia 6 bảng, mỗi đội đá 3 trận. Hai đội đầu mỗi bảng và 4 đội hạng ba tốt nhất '
             'vào vòng 16 đội. Vòng loại trực tiếp đá 1 trận.'),
}


IOS_DEFAULT_TEAMS = {'UCL': ('Barcelona', 'FC Barcelona'), 'WORLD_CUP': ('Argentina',), 'EURO': ('Spain',)}
IOS_TEAM_META = 'efx_cup_team_%s'


def _ios_default_team(logic, service, mode, edition):
    """x37 (iOS): the event list enters a cup with select_team_id=0 (no picker on iOS).
    Use the team chosen in the EFX tool, else a well-known participant, else the top seed."""
    teams = [row for row in edition.get('teams') or [] if isinstance(row, dict) and type(row.get('id')) is int]
    if not teams:
        return None
    eligible = set(_eligible_teams(service, mode)) | {row['id'] for row in teams}
    try:
        import club_store as store
        saved = int(store.get_meta(logic.conn, IOS_TEAM_META % mode, '0') or 0)
    except Exception:
        saved = 0
    if saved in eligible:
        return saved
    wanted = IOS_DEFAULT_TEAMS.get(mode, ())
    for name in wanted:
        for row in teams:
            if str(row.get('name', '')).lower() == name.lower():
                return row['id']
    for name in wanted:
        for row in teams:
            if name.lower() in str(row.get('name', '')).lower():
                return row['id']
    return teams[0]['id']


IOS_SOFT_SAVE = ('CMD_SET_MYCLUB_SPECIAL_DREAM_SQUAD_INFO', 'CMD_SET_EVENT_GAMEPLAN', 'CMD_SET_MYCLUB_SQUAD_INFO')


def _error(mid, req, error, conn):
    code = getattr(error, 'code', None) or str(error)
    if not isinstance(code, str) or not re.fullmatch('[a-z][a-z0-9_]{0,95}', code):
        code = 'invalid_cup_request'
    if mid in IOS_SOFT_SAVE and _ios_runtime():
        # x37: the iOS lineup page crashes (SIGSEGV) on an error reply when it saves on Back.
        # Keep the previous plan; eligibility is still enforced when the match starts.
        return dict(msgid=mid, rqid=req.get('rqid') if isinstance(req, dict) else None,
                    result='NOERR', cup_save_skipped=code)
    reason = REASONS.get(code, '赛事请求不符合当前状态或参赛规则 / Check the competition state and squad eligibility.')
    from cup_eligibility import EligibilityError
    if mid in ('CMD_SET_EVENT_ENTER', 'CMD_ENTER_EVENT_COMPE', 'CMD_GET_VSCOM_OPPONENT',
               'CMD_GET_MYCLUB_VSCOM_OPPONENT', 'CMD_START_GAME') and (
            isinstance(error, EligibilityError) or code in ('cup_game_plan_required', 'cup_coach_not_owned')):
        reason = REASONS.get(code, '阵容未达到参赛条件，请检查比赛计划 / Check entry requirements in Game Plan.')
        if getattr(error, 'slot', None) is not None:
            zh, en = reason.split(' / ', 1)
            reason = f'阵容位置 {error.slot + 1}：{zh} / Squad slot {error.slot + 1}: {en}'
        try:
            from java import jclass
            message = i18n.home_text(i18n.language(conn), reason)
            jclass('org.efootballrevival.bootstrap.CupCenterUi').showLineupError(message)
        except Exception:
            pass
    return dict(msgid=mid, rqid=req.get('rqid') if isinstance(req, dict) else None,
                result='ERR_INVALID_PARAM', cup_error=code, reason=reason)


def _service(logic):
    service = getattr(logic, '_cup_service', None)
    if service is not None:
        return service
    try:
        import cup_runtime
    except ImportError as error:
        raise CupError('cup_gateway_unavailable') from error
    service = cup_runtime.service(logic)
    if service is None:
        raise CupError('cup_gateway_unavailable')
    logic._cup_service = service
    return service


def _table_exists(logic, table):
    conn = getattr(logic, 'conn', None)
    return bool(conn is not None and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _possible_identity(value):
    if value is None:
        return None
    try:
        return _identity(value)
    except CupError:
        return None


def _has_context(logic):
    if not _table_exists(logic, 'cup_selection'):
        return False
    return bool(logic.conn.execute('SELECT 1 FROM cup_selection WHERE id=1').fetchone())


def _potential(logic, mid, req):
    """Inspect only routing scalars before copying a possibly huge payload."""
    if not isinstance(req, dict):
        return False
    event = _possible_identity(req.get('event_id'))
    unit = req.get('compe_unit_id')
    parent = req.get('event_compe_id') if mid in COMPETITION_COMMANDS else None
    competition = _possible_identity(unit)
    competition_parent = _competition_parent(mid, parent)
    foreign = ((req.get('event_id') is not None and event not in EVENT_IDS)
               or (unit is not None and competition not in COMPE_IDS)
               or (parent is not None and competition_parent not in COMPE_IDS)
               or req.get('match_category') not in CUP_MATCH_CATEGORIES)
    if foreign and mid in ROUTING_COMMANDS and _has_context(logic):
        existing = getattr(logic, '_cup_service', None)
        if existing is not None:
            existing.clear_context()
        else:
            was_in_transaction = logic.conn.in_transaction
            logic.conn.execute('DELETE FROM cup_selection')
            if not was_in_transaction:
                logic.conn.commit()
    if event in EVENT_IDS or competition in COMPE_IDS or competition_parent in COMPE_IDS:
        return True
    if mid == 'CMD_SET_MYCLUB_SQUAD_INFO':
        import cup_defaults
        if _possible_identity(req.get('squad_id')) in cup_defaults.SQUAD_IDS.values():
            return True
    nested = req.get('match_result')
    supplied = [req.get('game_id'), req.get('match_id')]
    if isinstance(nested, dict):
        supplied.append(nested.get('game_id'))
    gids = {value for raw in supplied if (value := _possible_identity(raw)) is not None}
    if gids and _table_exists(logic, 'cup_game_instances'):
        if any(logic.conn.execute('SELECT 1 FROM cup_game_instances WHERE game_id=?', (gid,)).fetchone()
               for gid in gids):
            return True
    # An unrelated explicit identity cannot borrow an old cup menu context.
    if any(req.get(key) is not None for key in ('event_id','compe_unit_id','game_id','match_id')) or gids or foreign:
        return False
    return (mid in CONTEXT_COMMANDS or mid == GROUP_DRAW_COMMAND) and _has_context(logic)


def _foreign_context(req):
    event, competition = req.get('event_id'), req.get('compe_unit_id')
    category = req.get('match_category')
    return ((event is not None and event not in EVENT_IDS)
            or (competition is not None and competition not in COMPE_IDS)
            or category not in (None, '', 'EVENT_COM'))


def _valid_saved_field(service, mode, saved=None):
    saved = service.state(mode) if saved is None else saved
    if (mode != 'UCL' or not isinstance(saved,dict)
            or not saved.get('explicit_field_replacements') or not saved.get('teams')):
        return False
    registry = service.catalogue.get('registry',{})
    available = getattr(service,'available_team_ids',None)
    import cup_field
    return all(cup_field.roster_available(registry.get(str(tid),{}))
               and (available is None or int(tid) in available) for tid in saved['teams'])


def _edition(service, mode):
    edition = service.catalogue.get('editions', {}).get(mode)
    if (not isinstance(edition, dict)
            or edition.get('available') is not True and not _valid_saved_field(service,mode)):
        raise CupError('cup_native_resources_incomplete')
    return edition


def _phase_index(state):
    return 0 if not state or state['phase'] in ('group', 'league') else 1


def _ios_locked_knockout(state, index):
    """x37h (iOS): the stock Events list also shows the knockout tile (Android hides it). Tapping it
    before the knockout opens aborted the game, because that TOURNAMENT tile had no event log. While
    locked, the tile gets a log and opens the current league/group round instead."""
    return bool(index) and state is not None and not rules.can_restart(state) and not _phase_index(state) \
        and _ios_runtime()


def _native_ids(mode, state):
    index = _phase_index(state)
    return EVENTS[mode][index], COMPETITIONS[mode][index]


def _tournament_round(state):
    """The native round overview takes a single matchday."""
    phase = state['phase']
    matches = state['matches']
    if phase == 'complete' and matches:
        phase = matches[-1]['stage']
    if phase in cup_mission.FIRST_STAGES:
        return []
    fixtures = [match for match in matches if match['stage'] == phase]
    upcoming = _pending(state) or rules.next_match(state)
    day = upcoming['round'] if upcoming else max((match['round'] for match in fixtures), default=0)
    return [match for match in fixtures if match['round'] == day]


def _progress(state):
    if not state:
        return None
    return dict(mode=state['mode'], edition=state['edition'], phase=state['phase'],
                user_team_id=state['user_team_id'], champion_team_id=state['champion_team_id'],
                runner_up_team_id=state['runner_up_team_id'],
                complete=state['phase'] == 'complete', eliminated=bool(rules.elimination_fixture(state)),
                matches=[copy.deepcopy({key: value for key, value in row.items() if key != 'player_events'})
                         for row in state['matches']],
                standings=rules.standings(state),
                presentation=dict(championship_animation_mapped=False,
                                  commentary_mapping_verified=False))


def _eligible_teams(service, mode):
    if mode not in service.catalogue.get('editions', {}):
        return []
    return cup_selection.eligible_team_ids(service, mode)


def _pending(state):
    if not state:
        return None
    row = next((row for row in state['matches'] if row['stage'] == state['phase']
                 and row['result'] is None
                 and state['user_team_id'] in (row['home_team_id'], row['away_team_id'])), None)
    if row is not None:
        import cup_competition
        return cup_competition.match_context(state, row['id'])
    return None


@lru_cache(maxsize=6)
def _artwork(stem):
    name = f'efootxi-cup-{stem}.jpg'
    path = Path(__file__).resolve().parents[2] / 'livedata' / name
    try:
        revision = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return ''
    return f'/livedata/{name}?rev={revision}'


def _child_title(language, title, index):
    return f'{title} · {i18n.single(language, "淘汰赛", "Knockout")}' if index else title


def _event(source, service, mode, state, index):
    level = service.saved_cpu_level(mode, state)
    if rules.can_restart(state):
        state = None
    event_id, competition_id = EVENTS[mode][index], COMPETITIONS[mode][index]
    edition = service.catalogue.get('editions', {}).get(mode, {})
    available = isinstance(edition, dict) and (edition.get('available') is True or _valid_saved_field(service,mode,state))
    tile, announce = map(_artwork, CUP_ARTWORK[mode])
    out = copy.deepcopy(source)
    language = i18n.language(service.conn)
    title = _child_title(language, i18n.competition_title(language, mode), index)
    description = title if available else i18n.home_text(language, REASONS['cup_native_resources_incomplete'])
    if available and index:
        if _phase_index(state):
            description = i18n.single(language, '查看淘汰赛各轮对阵和晋级情况。',
                                      'See knockout fixtures and who advances in each round.')
        elif mode == 'UCL':
            description = i18n.single(language, '联赛阶段达到晋级名次后开放淘汰赛。',
                                      'Earn a qualifying place in the league phase to unlock the knockout rounds.')
        else:
            description = i18n.single(language, '小组赛达到晋级条件后开放淘汰赛。',
                                      'Qualify from the group stage to unlock the knockout rounds.')
    out.update(event_id=event_id, event_name=title, event_list_disp_name=title,
               description_text=description,
               rule_detail_text=cup_report.rules_summary(mode, language) if available else description,
               major_category='CHALLENGE', ch_event_type='TOURNAMENT' if index else 'LEAGUE',
               event_start_time=0, event_panel_open_time=0,
               event_end_time=PERMANENT_EVENT_END, event_panel_close_time=PERMANENT_EVENT_END,
               compe_unit_id=competition_id, is_custom_team='YES', is_vs_user='NO',
               # Cup fixtures supply their own opponent Team IDs. The donor
               # challenge forces a single emblem on all of its AI opponents.
               is_vsai_custom_team='NO', vsai_team_id_for_emblem=0, is_vsai_force_no_substitute='NO',
               is_nonsupport='NO' if available else 'YES',
               is_official_competition='NO', is_billboard='NO', has_ranking='NO', has_eula='NO',
               main_reward_list=[], pt_reward_list=[], achievement_name_list=[],
               link_title_list=[], link_url_list=[], useable_team_list=_eligible_teams(service, mode),
               useable_compe_list=[],
               banner_file_name=tile, announce_banner_file_name=announce,
               detail_banner_file_name=announce, event_menu_banner_file_name=announce)
    if available and _ios_runtime():
        vi = IOS_VI[mode]
        if not index:
            text = vi[0]
        elif _phase_index(state):
            text = 'Xem lịch đấu và nhánh đấu vòng loại trực tiếp.'
        else:
            text = ('Lọt vào nhóm đi tiếp ở ' + ('vòng phân hạng' if mode == 'UCL' else 'vòng bảng')
                    + ' để mở vòng loại trực tiếp.')
        out.update(description_text=text, rule_detail_text=vi[1])
    fixture = _pending(state) if index == _phase_index(state) or _ios_locked_knockout(state, index) else None
    if fixture is None and index and mode != 'UCL':
        fixture = dict(needs_extra_time=True)
    from cup_native_rules import event_environment
    out['match_env'] = event_environment(out.get('match_env'), fixture)
    out['match_env']['cpu_level'] = level
    # Native detail/entry readers require paired mission info and current log.
    # The donor's progress and rewards must never leak into a cup.
    out.update(cup_mission.info_fields(state, knockout=bool(index), mode=mode))
    out['match_entry'] = cup_native_lineup.match_entry(mode, state)
    return out


def project(logic, mid, resp):
    """Cache both children before the group result unlocks the next event."""
    if not isinstance(resp, dict) or resp.get('result') != 'NOERR':
        return resp
    if mid == 'CMD_GET_MAINMENU_MATCH_CREATIVE_INFO':
        return _project_activity_availability(logic, resp)
    if mid not in LIST_COMMANDS:
        return resp
    if not isinstance(resp.get('event_list'), list):
        return resp
    try:
        service = _service(logic)
    except CupError:
        return resp
    source = next((row for row in resp['event_list'] if isinstance(row, dict)
                   and row.get('major_category') == 'CHALLENGE' and row.get('is_vs_user') == 'NO'
                    and isinstance(row.get('ch_mission_info_list'), list) and row['ch_mission_info_list']
                   and row.get('event_id') not in EVENT_IDS), None)
    if source is None:
        return resp
    out = copy.deepcopy(resp)
    states = {mode: service.state(mode) for mode in MODES}
    rows = [_event(source, service, mode, states[mode], index) for mode in MODES for index in range(2)
            if not (index and _ios_runtime() and (states[mode] is None or rules.can_restart(states[mode])))]
    # x37j (iOS): a knockout tile of a cup that is not running has no event log, and the stock iOS
    # Events list (Android hides these tiles) aborted on tap (log 26/11 19:24, EURO 1120113).
    # It comes back with the next list refresh after entering the cup.
    # This response is a shared event cache, including the home tile's direct
    # Sprint entry. EvCompeEventList skips major_category ML (native enum 9)
    # at 0x739f50c..0x739f514; deleting that row also breaks the home tile.
    # The stock activity list patch also hides the knockout children. Both
    # children remain available to the parent menu as soon as its log changes.
    import ml_event
    sprint_rows = [row for row in out['event_list'] if isinstance(row, dict)
                   and row.get('major_category') == 'ML' and ml_event.matches_event(row)]
    sprint_ids = {_possible_identity(row.get('event_id')) for row in sprint_rows}
    out['event_list'] = rows + sprint_rows
    out['event_num'] = len(out['event_list'])
    if isinstance(out.get('event_log_list'), list):
        old_logs = out['event_log_list']
        base = next((row for row in old_logs if isinstance(row, dict)
                     and row.get('event_id') == source['event_id']), {})
        # A missing Sprint log means first entry; never manufacture ENTRY.
        logs = [row for row in old_logs if isinstance(row, dict)
                and _possible_identity(row.get('event_id')) in sprint_ids]
        for mode, state in states.items():
            # The native event selector uses the absence of a log for first entry.
            if state is None or rules.can_restart(state):
                continue
            first_stage = 'league' if mode == 'UCL' else 'group'
            for index in range(_phase_index(state) + 1):
                stage = state['phase'] if index else first_stage
                log = copy.deepcopy(base)
                log.update(_event_log(logic, state, EVENTS[mode][index], stage=stage))
                logs.append(log)
            if _ios_locked_knockout(state, 1):
                log = copy.deepcopy(base)
                log.update(_event_log(logic, state, EVENTS[mode][1], stage=first_stage))
                logs.append(log)
        out['event_log_list'] = logs
    return out


def _project_activity_availability(logic, resp):
    """Keep the native Match > Events button open for the permanent offline cups."""
    rows = resp.get('event_info_list')
    if not isinstance(rows, list):
        return resp
    try:
        current = getattr(logic, '_cup_service', None)
        if current is None:
            from cup_runtime import catalogue
            editions = catalogue()['editions']
        else:
            editions = current.catalogue['editions']
    except (CupError, OSError, ValueError, KeyError):
        return resp
    if not any(editions.get(mode, {}).get('available') is True for mode in MODES):
        return resp
    # The generic Events tile has its own combined banner, separate from
    # the AI subsection. Keep both open while the offline catalogue is live.
    updated = [dict(row, event_end_time=PERMANENT_EVENT_END)
               if isinstance(row, dict) and row.get('event_match_label') == 'DREAM'
               and row.get('event_info_type') in ('AI_MATCH', 'BOTH') else row for row in rows]
    return dict(resp, event_info_list=updated) if updated != rows else resp


def _template(logic, mid, resp):
    field = 'squad_data_home' if mid == 'CMD_START_GAME' else 'game_end_result'
    candidates = [getattr(logic, '_cup_templates', {}).get(mid), resp]
    for name in ('responses', 'templates'):
        source = getattr(logic, name, {})
        if isinstance(source, dict):
            candidates.append(source.get(mid))
    for candidate in candidates:
        if isinstance(candidate, dict) and isinstance(candidate.get(field), dict):
            return copy.deepcopy(candidate)
    import ziru_data
    value = (ziru_data.ml_start_game() if mid == 'CMD_START_GAME'
             else ziru_data.payload('vscom_game_result_template.json'))
    if not isinstance(value, dict) or not isinstance(value.get(field), dict):
        raise CupError('missing_native_cup_template')
    return copy.deepcopy(value)


def _native_team_id(logic, team_id):
    """Cross the native Team field boundary without changing cup identities."""
    if type(team_id) is not int or team_id <= 0:
        raise CupError('invalid_cup_native_team_identity')
    if team_id < 1 << 18:
        return team_id
    from cup_team_identity import CupTeamIdentities
    identities = getattr(logic, '_cup_team_identities', None)
    if not isinstance(identities, CupTeamIdentities):
        raise CupError('cup_native_team_binding_not_ready')
    native = identities.native_id(team_id)
    if type(native) is not int or not 0 < native < 1 << 18:
        raise CupError('invalid_cup_native_team_identity')
    return native


def _competition_documents(logic, mode, edition, state, parent):
    # Native 0x75c8bb0/0x75b8ae4 read independent info and log structures.
    # The result refreshes only the log, so the info must already contain both children.
    language = i18n.language(logic.conn) if logic is not None else 'zha'
    title = i18n.competition_title(language, mode)
    _publish_overview_menu_title(mode, language)
    tile, announce = map(_artwork, CUP_ARTWORK[mode])
    active = None if rules.can_restart(state) else state
    vi = IOS_VI[mode] if _ios_runtime() else None
    if vi:
        title = vi[0]
    info = dict(event_compe_id=parent, core_info=dict(event_compe_name=title,
        child_event_id_list=list(EVENTS[mode]), has_authentic='NO', has_dream='YES',
        start_time=0, end_time=PERMANENT_EVENT_END, panel_open_time=0,
        panel_close_time=PERMANENT_EVENT_END, banner_file_name=tile,
        announce_banner_file_name=announce, detail_banner_file_name=announce, bg_file_name=announce),
        detail_info=dict(is_team_select='YES', can_reselect_team='NO', has_campaign='NO',
                         detail=title, rule_detail=vi[1] if vi else cup_report.rules_summary(mode, language),
                         # This misspelling is the stock 0x75c5e14 wire key.
                         # 0x7b85804 requires a live child period before it
                         # opens the native team picker, even on first entry.
                         chlid_event_detail_info=[dict(event_id=event_id,
                             event_name=(f'{title} - ' + ('Loại trực tiếp' if index else
                                 ('Vòng phân hạng' if mode == 'UCL' else 'Vòng bảng'))) if vi
                                 else _child_title(language, title, index), event_start_time=0,
                             event_end_time=PERMANENT_EVENT_END,
                             major_category='CHALLENGE',
                             ch_event_type='TOURNAMENT' if index else 'LEAGUE',
                             is_vs_user='NO', is_custom_team='YES',
                             match_entry=cup_native_lineup.match_entry(mode, active))
                             for index, event_id in enumerate(EVENTS[mode])]))
    return info, _competition_log(logic, mode, state, parent)


def _competition_log(logic, mode, state, parent):
    # The native parent must offer team selection. Keep the finished run
    # available in the local report until a new entry is confirmed.
    if rules.can_restart(state):
        state = None
    first_stage = 'league' if mode == 'UCL' else 'group'
    first_cleared = cup_mission.stage_outcome(state, first_stage) == 'CLEAR'
    index = _phase_index(state) if first_cleared else 0
    event_id = EVENTS[mode][index]
    played = [sum(row['result'] is not None for row in cup_mission.event_matches(state, knockout))
              for knockout in (False, True)]
    log = dict(event_compe_id=parent, core_log=dict(
        is_entered='YES' if state else 'NO', is_cleared='NO',
        is_need_team_select='NO' if state else 'YES', is_unqualified='NO'),
        detail_log=dict(selected_team_id=_native_team_id(logic, state['user_team_id']) if state else 0,
            progress_event_id=event_id, progress_match_count=played[index],
            played_match_count_in_compe=sum(played),
            # The native converter unlocks the next row when its preceding
            # condition is cleared. This ordering survives the result update.
            progress_condition_log=[
                dict(event_id=EVENTS[mode][0], is_cleared='YES' if first_cleared else 'NO'),
                dict(event_id=EVENTS[mode][1], is_cleared='NO'),
            ],
            is_eula_disp='NO'))
    return log


def _competition_list(logic, mid, req):
    # The stock 0x7810f78 writer sends an array for this command. An empty
    # array, or an omitted array with the stock flags, means the full list.
    requested = req.get('event_compe_id', [])
    if not isinstance(requested, list) or len(requested) > 64:
        return None
    if not requested and req.get('is_core_only') not in ('YES', 'NO') and 'event_compe_id' not in req:
        return None
    ids = {_identity(value) for value in requested}
    parents = {parent: mode for mode, pair in COMPETITIONS.items() for parent in pair}
    if ids and not ids.intersection(parents):
        return None
    service = _service(logic)
    response = (getattr(logic, 'responses', {}).get(mid) or getattr(logic, 'templates', {}).get(mid) or {})
    info, logs = [], []
    for parent in sorted(ids or {pair[0] for pair in COMPETITIONS.values()}):
        mode = parents.get(parent)
        if mode is None:
            continue
        try:
            edition = _edition(service, mode)
        except CupError:
            continue
        entry, log = _competition_documents(logic, mode, edition, service.state(mode), parent)
        info.append(entry)
        logs.append(log)
    if ids:
        info = [row for row in info if row.get('event_compe_id') in ids]
        logs = [row for row in logs if row.get('event_compe_id') in ids]
    return _ok(mid, req, info_list=copy.deepcopy(info), log_list=copy.deepcopy(logs))


def _uniforms(logic, team_id):
    native = _native_team_id(logic, team_id)
    if native != team_id:
        # Logical clubs require separately reviewed kits, not generic defaults.
        return logic._cup_team_identities.uniform_data(team_id)
    provider = getattr(logic, '_cup_uniforms', None)
    if provider is None:
        import club_store
        provider = club_store.default_uniforms
    uniforms = provider(team_id)
    if not isinstance(uniforms, list) or not uniforms:
        raise CupError('missing_cup_uniform_binding')
    return dict(base_team_id=team_id, uniform_list=copy.deepcopy(uniforms))


def _entry_plan(logic, service, mode, state):
    """Load the native event's private plan before it builds a START request.

    CmdSetEventEnter's 0x77f9840 parser reads this exact wrapper at +0x14b0.
    Business consumer 0x77f2a7c passes it to 0x7655704; initial_settings=NO
    takes the ordinary active squad instead. The rental list uses the full
    gameplayer parser 0x757a468, and never writes to the owned-player store.
    """
    plan = state.get('user_plan')
    if plan is None:
        # Old/explicitly constructed states without a saved plan cannot publish
        # a fabricated native lineup. Their existing prepare guard still fails.
        return None
    entries = service.validate_draft(mode, state['user_team_id'], copy.deepcopy(plan))
    squad = copy.deepcopy(plan['squad_data'])
    import myleague_plan
    reindexed = myleague_plan.gameplan_for_entries(squad, entries)
    # Compact empty bench slots here too, so event cache order, member indices
    # and the later START roster all describe the same exact references.
    squad['player_list'] = [dict(gameplayer_id=copy.deepcopy(row['gameplayer_id']),
        **({'uniform_number': row['uniform_number']} if 'uniform_number' in row else {}))
        for row in entries]
    squad['squad_gameplan'] = reindexed
    # The event-plan parser 0x7585420 iterates a coach array and reads only
    # coach_id; the START parser separately accepts the full coach object.
    squad['coach'] = [dict(coach_id=copy.deepcopy(squad['coach']['coach_id']))]
    import cup_defaults
    rentals = []
    for row in entries:
        if cup_defaults.is_loan_serial(row['gameplayer_id']['serial']):
            rental = copy.deepcopy(row)
            # 0x765638c copies this counter to the business player's +0xc8;
            # 0x7655940/0x7655944 drops zero-count rentals from the event cache.
            # The next event entry renews this private match-only projection.
            rental['rental_match_left'] = 1
            rentals.append(rental)
    return dict(squad_data=squad, rental_team_id=_native_team_id(logic, state['user_team_id']),
                rental_gameplayer_list=rentals,
                initial_settings='YES')


def _entry_reply(logic, mid, request, service, mode, state):
    active = None if rules.can_restart(state) else state
    out = _ok(mid, request, event_id=_native_ids(mode, active)[0], cup_progress=_progress(state))
    if request.get('event_id') == EVENTS[mode][1] and _ios_locked_knockout(active, 1):
        out['event_id'] = EVENTS[mode][1]
    if mid == 'CMD_SET_EVENT_ENTER' and active:
        special = _entry_plan(logic, service, mode, state)
        if special is not None:
            out['special_dream_squad_data'] = special
            # CmdSetEventEnter reads event_log, not root event_id, and merges
            # it by ID before checking the selected event's special-plan gate.
            stage = None
            if out['event_id'] == EVENTS[mode][1] and _ios_locked_knockout(active, 1):
                stage = 'league' if mode == 'UCL' else 'group'
            out['event_log'] = _event_log(logic, state, out['event_id'], stage=stage)
    return out


def _event_log(logic, state, event, *, stage=None):
    return dict(event_id=event, entry_status='ENTRY',
                use_preset_team_id=_native_team_id(logic, state['user_team_id']),
                **cup_mission.log_fields(state, stage=stage))


def _start_reply(logic, req, resp, game, plan, entries):
    # Independent exTime/pk flags cannot decide a nonzero carried difference.
    # Permit this only when the complete reviewed bridge is actually loaded
    # in this process, rather than trusting a wire flag or source plan.
    import cup_native_rules
    if cup_native_rules.aggregate_hook_required(game.get('match_context')):
        import native_cup_capability
        if not native_cup_capability.is_available():
            raise CupError('cup_aggregate_native_binding_not_ready')
    if not isinstance(plan, dict) or not isinstance(plan.get('squad_data'), dict):
        raise CupError('owned_cup_plan_required')
    sd = plan['squad_data']
    if not isinstance(sd.get('coach'), dict) or not sd['coach']:
        raise CupError('missing_owned_cup_coach')
    if not isinstance(sd.get('squad_gameplan'), dict) or not sd['squad_gameplan']:
        raise CupError('missing_owned_cup_gameplan')
    reindex = getattr(logic, '_cup_gameplan_for_entries', None)
    if reindex is None:
        import myleague_plan
        reindex = myleague_plan.gameplan_for_entries
    gameplan = reindex(copy.deepcopy(sd), copy.deepcopy(entries))
    if not isinstance(gameplan, dict) or not gameplan:
        raise CupError('invalid_owned_cup_gameplan')
    out = _template(logic, 'CMD_START_GAME', resp)
    match = game['match_context']
    own_team = match['home_team_id'] if game['user_side'] == 'HOME' else match['away_team_id']
    out['squad_data_home'] = dict(team_id=_native_team_id(logic, own_team), player_list=copy.deepcopy(entries),
                                  coach=copy.deepcopy(sd['coach']), squad_gameplan=gameplan)
    out['squad_data_away'] = None
    out['uniform_list_home'] = _uniforms(logic, own_team)
    out['uniform_list_away'] = _uniforms(logic, game['opponent_team_id'])
    commentary = out.get('commentary_info')
    if not isinstance(commentary, dict):
        raise CupError('missing_native_cup_commentary_template')
    if 'first_match_player_list' in commentary:
        commentary['first_match_player_list'] = [copy.deepcopy(row['gameplayer_id']) for row in entries]
    import match_sides
    match_sides.place_controlled_start(out, game['user_side'])
    out.update(msgid='CMD_START_GAME', rqid=req.get('rqid'), result='NOERR', game_id=game['game_id'],
               cup_match_context=copy.deepcopy(game['match_context']))
    native_binding = cup_native_rules.binding_payload(game)
    if native_binding is not None:
        out['cup_native_rules'] = native_binding
    out['cup_ui_context_v1']=cup_native_rules.ui_context_payload(game)
    out['cup_final_context_v1']=cup_native_rules.final_context_payload(game)
    return out


def _result_reply(logic, req, resp, game, state, result, settlement):
    out = _template(logic, 'CMD_GET_VSCOM_GAME_RESULT', resp)
    end = out['game_end_result']
    native_result = end.get('match_result')
    if not isinstance(native_result, dict):
        raise CupError('missing_native_cup_result_template')
    extra_goals = result.get('extra_time') or [0, 0]
    totals = [result['home_goals']+extra_goals[0], result['away_goals']+extra_goals[1]]
    own = state['user_team_id']
    # Aggregate qualification belongs to cup_progress. It must not turn an
    # actual second-leg defeat into a match win. A real shoot-out decides the
    # terminal result when present, including an aggregate-tied second leg.
    deciding = result.get('penalties') or totals
    ours, theirs = deciding if game['user_side'] == 'HOME' else deciding[::-1]
    decision = 'WIN' if ours > theirs else 'LOSE' if ours < theirs else 'DRAW'
    native_result.update(gameend_reason='NORMAL_END', abnormalend_reason='NOERR', game_res=decision,
                         score_data=dict(home_score=totals[0], away_score=totals[1]))
    player = native_result.get('player_data')
    if isinstance(player, dict):
        player.update(user_id=req.get('user_id', 0), team_id=own, side=game['user_side'],
                      rating=0, oldrating=0, cont_win_num=0)
        info = player.get('user_info')
        if isinstance(info, dict):
            info.update(user_id=player['user_id'], user_name='')
            if isinstance(info.get('fameIdList'), list):
                info['fameIdList'] = []
    extra = end.setdefault('extra_match_result', {})
    if not isinstance(extra, dict):
        raise CupError('invalid_native_cup_extra_result')
    # Captured league/reward/experience payloads never belong to this cup.
    for key, value in list(extra.items()):
        extra[key] = [] if isinstance(value, (list, dict)) else 0 if type(value) is int else value
    # Native 0x75b8dc0 consumes this object, and reads the same event_log
    # structure as event entry. An empty array leaves the pre-match log cached.
    mode = state['mode']
    stage = (game.get('match_context') or {}).get('stage', state['phase'])
    index = 0 if stage in ('group', 'league') else 1
    event = game.get('native_event_id', EVENTS[mode][index])
    extra['event_match_result'] = dict(event_major_category='CHALLENGE',
        event_name=i18n.competition_title(i18n.language(logic.conn), mode),
        event_is_invalid='NO', ch_mission_result=cup_mission.result_status(state, stage),
        event_log=_event_log(logic, state, event, stage=stage),
        event_compe_log=_competition_log(logic, mode, state, COMPETITIONS[mode][0]))
    for key in ('achievement_notification', 'sheet_list', 'fame_notification', 'fameIdList',
                'revealed_bingo_link_card_list', 'empty_slot_info_list'):
        end[key] = []
    analyst = end.get('analyst_get_game_result_info')
    if isinstance(analyst, dict):
        analyst.update(advice_info_match_list=[], analyse_json='[]', advice_json='[]')
    out.update(msgid='CMD_GET_VSCOM_GAME_RESULT', rqid=req.get('rqid'), result='NOERR',
               game_id=game['game_id'], cup_progress=_progress(state), cup_settlement=copy.deepcopy(settlement))
    return out


def _history(logic, req):
    entity = _possible_identity(req.get('entity_id'))
    categories = req.get('match_category')
    event_type = req.get('ch_event_type')
    event_types = ('LEAGUE', 'TOURNAMENT')
    # The native cup page queries phase-wide history with mission NONE.
    if (not isinstance(categories, list) or NATIVE_HISTORY_CATEGORY not in categories
            or event_type not in event_types or req.get('event_ch_mission') not in ('NONE', 'NORMAL')):
        return None
    index = event_types.index(event_type)
    # The competition's parent ID is shared by both child phases.
    mode = next((candidate for candidate in MODES
                 if entity in (EVENTS[candidate][index], COMPETITIONS[candidate][index],
                               COMPETITIONS[candidate][0])), None)
    if mode is None:
        return None
    import match_history

    service = _service(logic)
    state = service.state(mode)
    rows = []
    if state is None:
        return _ok(HISTORY_COMMAND, req, game_result_list=rows, player_stats_list=[])
    own_team = state['user_team_id']
    target = req.get('target_user_id', 0)
    if type(target) is not int or not 0 <= target < 2**32:
        raise CupError('invalid_cup_history_target')

    def team(team_id):
        native = _native_team_id(logic, team_id)
        metadata = service.catalogue['registry'].get(str(team_id), {})
        label = metadata.get('name') or str(team_id)
        return dict(team_id=native, team_name=label, team_name_short=metadata.get('short') or '')

    fixtures = {row['id']: row for row in state['matches']}
    for game in service.history_games(mode, state['_instance']):
        if (game['status'] not in ('recorded', 'settled')
                or game.get('native_event_id') != EVENTS[mode][index]):
            continue
        saved = game.get('native_history')
        if not saved:
            fixture = fixtures.get(game['fixture']) or {}
            result = fixture.get('result')
            if result:
                receipt = service.result_receipt(game['game_id'])
                native = (receipt.get('game_end_result') or {}).get('match_result') or {}
                saved = legacy_history(game, result, native)
        if not saved or target not in (0, saved['user_id']):
            continue
        record = dict(saved, source='settlement', game_id=game['game_id'], side=game['user_side'],
                      match_category=NATIVE_HISTORY_CATEGORY, gameend_reason='NORMAL_END',
                      own=dict(team(own_team), user_id=saved['user_id'], user_name=saved['user_name']),
                      opponent=dict(team(game['opponent_team_id']), cpu_level=game['cpu_level']))
        if row := match_history.native_row(record):
            rows.append(row)
    return _ok(HISTORY_COMMAND, req, game_result_list=rows, player_stats_list=[])


def _plan(req):
    for key in ('special_squad_data', 'special_dream_squad_data', 'event_squad'):
        if key in req:
            value = req[key]
            if isinstance(value, dict) and isinstance(value.get('squad_data'), dict):
                return copy.deepcopy(value)
            raise CupError('owned_cup_plan_required')
    if isinstance(req.get('squad_data'), dict):
        out = dict(squad_data=copy.deepcopy(req['squad_data']))
        if 'squad_id' in req:
            out['squad_id'] = _identity(req['squad_id'])
        return out
    raise CupError('owned_cup_plan_required')


def dispatch(logic, mid, req, resp):
    """Return a cup reply or None; normal modes keep their original handler."""
    if mid in ('CMD_GET_ONLINE_AD_FILE', 'CMD_GET_ONLINE_AD_FILE_LIST'):
        # The native event screens may include the current event ID when
        # loading artwork. Keep those requests on the existing asset route.
        return None
    existing = getattr(logic, '_cup_service', None)
    if mid in ('CMD_LOGIN', 'CMD_LOGINBACKUP'):
        if existing is not None:
            existing.clear_context()
        elif _table_exists(logic, 'cup_selection'):
            # Login after a process restart must not resurrect yesterday's
            # selected cup. Clear only our context without loading resources
            # or requiring a runtime factory for an ordinary login request.
            conn = logic.conn
            was_in_transaction = conn.in_transaction
            conn.execute('DELETE FROM cup_selection')
            if not was_in_transaction:
                conn.commit()
        return None
    try:
        if mid == HISTORY_COMMAND and isinstance(req, dict):
            return _history(logic, req)
        if mid == 'CMD_GET_EVENT_COMPE_INFO' and isinstance(req, dict):
            if reply := _competition_list(logic, mid, req):
                return reply
        if not _potential(logic, mid, req):
            return None
        request = _request(mid, req)
        service = _service(logic)
        if _foreign_context(request):
            service.clear_context()
        route_command = 'CMD_GET_EVENT_COMPE_INFO' if mid == GROUP_DRAW_COMMAND else mid
        if mid == 'CMD_SET_MYCLUB_SQUAD_INFO':
            import cup_defaults
            selected = next((mode for mode, sid in cup_defaults.SQUAD_IDS.items()
                             if sid == _possible_identity(request.get('squad_id'))), None)
            routed = service.route('CMD_SET_EVENT_GAMEPLAN', request)
            if selected is None or routed != selected:
                raise CupError('cup_plan_context_mismatch')
            route_command = 'CMD_SET_EVENT_GAMEPLAN'
        mode = service.route(route_command, request)
        if mode is None:
            return None
        if mid == 'CMD_SET_EVENT_LEAVE':
            # Navigation clears the selected mode, not its saved season.
            if service.route('CMD_GET_EVENT_COMPE_INFO', {}) == mode:
                service.clear_context()
            return _ok(mid, request)
        recorded = service.game(request['game_id']) if request.get('game_id') is not None else None
        replay_or_result = bool(recorded and (
            mid == 'CMD_GET_VSCOM_GAME_RESULT' or mid == 'CMD_START_GAME' and recorded['status'] == 'started'))
        edition = None if replay_or_result else _edition(service, mode)
        state = service.state(mode)
        if (mid == 'CMD_GET_VSCOM_OPPONENT' and state and request.get('cpu_level') in cup_mission.CPU_LEVELS
                and request['cpu_level'] != service.saved_cpu_level(mode, state) and _ios_runtime()):
            # iOS (x35): no Android "Event Settings" overlay. The stock challenge screen's own difficulty
            # choice (ch_enable_change_cpu_level) is the saved cup difficulty from this match on.
            try:
                state = service.set_cpu_level(mode, request['cpu_level'], instance=state['_instance'])
            except CupError:
                pass
        parent = request.get('event_compe_id')
        if mid == 'CMD_GET_EVENT_RENTAL_PLAYER_LIST':
            # The stock entry flow queries standalone rental offers before
            # choosing a team. Cup loans arrive in the private entry plan.
            return _ok(mid, request, rental_player_list=[])
        if mid == 'CMD_CHECK_EVENT_COMPE_USER' and parent is not None:
            service.open(mode)
            return _ok(mid, request, is_cheat_user='NO', is_out_of_countries='NO')
        if mid in ('CMD_SET_EVENT_ENTER', 'CMD_TEAM_SELECT', 'CMD_ENTER_EVENT_COMPE'):
            if mid == 'CMD_ENTER_EVENT_COMPE' and parent is None:
                raise CupError('missing_cup_competition_identity')
            if mid != 'CMD_TEAM_SELECT':
                # Stock first entry uses zero for an unselected preset team
                # and for the absence of a replacement seat.
                for key in ('select_team_id', 'replace_team_id'):
                    if type(request.get(key)) is int and request[key] == 0:
                        del request[key]
            supplied = [request[key] for key in ('team_id', 'select_team_id', 'base_team_id') if request.get(key) is not None]
            teams = [_identity(value) for value in supplied]
            if (not teams and not state and mid == 'CMD_SET_EVENT_ENTER' and _ios_runtime()
                    and (auto := _ios_default_team(logic, service, mode, edition)) is not None):
                teams = [auto]
                request['select_team_id'] = auto
            if len(set(teams)) > 1:
                raise CupError('conflicting_selected_cup_team')
            reset = mid == 'CMD_ENTER_EVENT_COMPE' and request.get('is_reset') == 'YES'
            if reset and state and not rules.can_restart(state) and _ios_runtime():
                # x37f (iOS): the picker may send is_reset=YES while a cup is running;
                # keep the running cup instead of an error reply (the game aborts on it).
                _ios_log('cup_reset_ignored', mode=mode, team=state['user_team_id'])
                reset = False
            if (teams and state and not rules.can_restart(state) and _ios_runtime()
                    and mid != 'CMD_TEAM_SELECT' and teams[0] != state['user_team_id']):
                _ios_log('cup_running_team_kept', mode=mode, picked=teams[0], used=state['user_team_id'])
                teams = [state['user_team_id']]
                request['select_team_id'] = state['user_team_id']
            if reset and state:
                if not rules.can_restart(state):
                    raise CupError('cup_competition_not_complete')
                if not teams:
                    state = service.restart_completed(mode, state['_instance'])
            if teams:
                team = teams[0]
                seat = request.get('replace_team_id')
                if seat is not None:
                    seat = _identity(seat)
                # Only an explicit picker confirmation creates a new edition.
                reselect = rules.can_restart(state) and (
                    reset or mid == 'CMD_TEAM_SELECT'
                    or ('select_team_id' in request and (
                        mid == 'CMD_ENTER_EVENT_COMPE' or seat is not None or team != state['user_team_id']
                    ))
                )
                participants = {row['id'] for row in edition['teams']}
                if (team not in participants and seat is None and _ios_runtime()
                        and team not in _eligible_teams(service, mode)):
                    # x37f (iOS): the stock iOS picker lists every club/nation (e.g. Kashiwa
                    # Reysol in the Champions League). An error reply leaves the cup without
                    # a log and the knockout tile then aborts the game. Use the EFX-tool team
                    # (or the default participant) instead of refusing the entry.
                    auto = _ios_default_team(logic, service, mode, edition)
                    if auto is not None:
                        _ios_log('cup_team_substituted', mode=mode, picked=team, used=auto)
                        team = auto
                        request['select_team_id'] = auto
                if team not in participants and seat is None:
                    if team not in _eligible_teams(service, mode):
                        raise CupError('replacement_team_not_eligible')
                    if state and not reselect and state['user_team_id'] == team:
                        # A retry serves the existing draw.
                        seat = None
                    else:
                        seat = _ios_auto_seat(service, mode, edition, team)
                        if seat is None:
                            raise CupError('replacement_seat_required')
                state = service.enter(mode, team, replace_team_id=seat,
                                      restart_instance=state['_instance'] if reselect else None)
            elif mid == 'CMD_TEAM_SELECT':
                raise CupError('replacement_team_required')
            else:
                service.open(mode)
            if state and mid in ('CMD_ENTER_EVENT_COMPE', 'CMD_SET_EVENT_ENTER') and not getattr(
                    logic, 'session_match_running', False):
                if (session := getattr(logic, '_match_session', None)) is not None:
                    service.resume_interrupted(mode, session)
                state = service.refresh_default_plan(mode)
            if mid == 'CMD_ENTER_EVENT_COMPE':
                info, log = _competition_documents(logic, mode, edition, state, int(parent))
                out = _ok(mid, request, event_compe_info=info, event_compe_log=log, is_invalid='NO')
                special = (_entry_plan(logic, service, mode, state)
                           if state and not rules.can_restart(state) else None)
                if special is not None:
                    out['special_dream_squad_data'] = special
            else:
                out = _entry_reply(logic, mid, request, service, mode, state)
            _publish_activity_difficulty(service, mode, state)
            return out
        if mid == 'CMD_GET_USEABLE_TEAM_LIST':
            service.open(mode)
            return _ok(mid, request, errcode=0, use_league_category='YES',
                       useable_team_list=_eligible_teams(service, mode))
        if mid in ('CMD_SET_EVENT_GAMEPLAN', 'CMD_SET_MYCLUB_SPECIAL_DREAM_SQUAD_INFO',
                   'CMD_SET_MYCLUB_SQUAD_INFO'):
            # The native lineup page saves on Back. Affiliation is a match
            # entry restriction, while ownership and plan shape still apply.
            if not state and _ios_runtime():
                # x37: no entered cup yet -> nothing to save; an error reply here crashes the iOS client.
                return _ok(mid, request)
            if _ios_runtime():
                # x37f (iOS): the iOS lineup page posts the user's own MyClub cards. A cup
                # lineup must come from the selected club/nation, otherwise the next match is
                # refused (card_belongs_to_another_club). Keep the team's own squad instead.
                from cup_eligibility import EligibilityError
                try:
                    service.save_plan(mode, _plan(request), draft=False)
                    return _ok(mid, request)
                except EligibilityError as error:
                    _ios_log('cup_plan_kept_team_squad', mode=mode, reason=getattr(error, 'code', str(error)))
                    return _ok(mid, request, cup_save_skipped=getattr(error, 'code', 'ineligible'))
                except ValueError:
                    pass
            service.save_plan(mode, _plan(request), draft=True)
            return _ok(mid, request)
        if mid == GROUP_DRAW_COMMAND:
            language = i18n.report_language(logic.conn)
            def native_team(team):
                return _native_team_id(logic, team)
            draw, labels = cup_native_overview.group_overview(
                mode, edition, state, language, native_team)
            service.open(mode)
            _publish_group_overview(mode, labels)
            if not _publish_overview_screen(mode, edition, state, language):
                report = cup_native_overview.competition_overview(mode, edition, state, language, native_team)
                report['instance'] = state['_instance'] if state else ''
                _publish_competition_overview(mode, report)
            return _ok(mid, request, team_data_lists=draw, cup_progress=_progress(state))
        if mid == 'CMD_GET_EVENT_COMPE_INFO' and parent is not None:
            info, log = _competition_documents(logic, mode, edition, state, int(parent))
            service.open(mode)
            _publish_activity_difficulty(service, mode, state)
            return _ok(mid, request, info_list=[info], log_list=[log])
        if mid in ('CMD_GET_EVENT_COMPE_INFO', 'CMD_GET_EVENT_SELF_RECORD'):
            service.open(mode)
            out = _ok(mid, request, event_id=_native_ids(mode, state)[0],
                      compe_unit_id=_native_ids(mode, state)[1], cup_progress=_progress(state))
            if mid == 'CMD_GET_EVENT_SELF_RECORD':
                out['self_record_data_lists'] = []
                out['cup_schedule'] = cup_report.schedule(state) if state else []
            else:
                out['info_list'] = []
                out['cup_competition_info'] = cup_report.competition_info(state) if state else None
            return out
        if mid == 'CMD_GET_EVENT_MISSION_AI_MATCH_LIST':
            if state and not rules.can_restart(state):
                service.upcoming(mode)
                state = service.state(mode)
            rows = []
            if state and not rules.can_restart(state):
                team = state['user_team_id']
                index = int(request['event_id'] == EVENTS[mode][1]) if request.get('event_id') in EVENTS[mode] else _phase_index(state)
                if _ios_locked_knockout(state, index):
                    index = 0
                # A single native knockout event spans all the drawn rounds.
                for match in cup_mission.event_matches(state, bool(index)):
                    home = match['home_team_id'] == team
                    opponent = match['away_team_id'] if home else match['home_team_id']
                    rows.append(dict(team_id=_native_team_id(logic, opponent),
                                     my_side='HOME' if home else 'AWAY'))
            return _ok(mid, request, match_list=rows, cup_progress=_progress(state))
        if mid == TOURNAMENT_DRAW_COMMAND:
            if not state:
                raise CupError('cup_not_entered')
            fixtures = _tournament_round(state)
            rows = [dict(home_team_id=_native_team_id(logic, match['home_team_id']),
                         away_team_id=_native_team_id(logic, match['away_team_id'])) for match in fixtures]
            _publish_round_title(mode, cup_native_overview.round_title(state, fixtures, i18n.language(logic.conn)))
            return _ok(mid, request, compe_unit_id=COMPETITIONS[mode][1],
                       match_count=len(rows), tournament_match_list=rows, cup_progress=_progress(state))
        if mid in ('CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT'):
            def prepare_reply(game):
                out = copy.deepcopy(game['opponent'])
                out.pop('_cup_cpu_lineup_revision', None)
                out.update(msgid=mid, rqid=request.get('rqid'), result='NOERR', game_id=game['game_id'],
                           cpu_level=game['cpu_level'], side='AWAY' if game['user_side'] == 'HOME' else 'HOME')
                import cpu_request_binding
                return cpu_request_binding.attach(
                    request, out, scope=mode, event_id=request.get('event_id', game['native_event_id']))
            if _ios_runtime():
                from cup_eligibility import EligibilityError
                try:
                    return service.prepare(mode, make_reply=prepare_reply)
                except EligibilityError as error:
                    # x37f (iOS): a lineup saved by an older build still holds other clubs' cards.
                    if not service.reset_to_default_plan(mode):
                        raise
                    _ios_log('cup_plan_reset_to_team_squad', mode=mode,
                             reason=getattr(error, 'code', str(error)))
            return service.prepare(mode, make_reply=prepare_reply)
        if mid in ('CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT'):
            gid = request.get('game_id')
            if gid is None:
                raise CupError('missing_cup_game_identity')
            game = service.game(gid)
            if not game:
                raise CupError('unknown_cup_game')
            if not state or state['_instance'] != game['instance']:
                raise CupError('old_cup_instance')
            if mid == 'CMD_START_GAME':
                if any(not isinstance(request[key], list) or len(request[key]) > 40
                       for key in ('player_list_home', 'player_list_away') if key in request):
                    raise CupError('invalid_cup_start_refs')
                if request.get('side') not in (None, game['user_side']):
                    raise CupError('started_cup_side_changed')
                # Native START can carry a cached roster. The saved special
                # plan owns the exact players, coach and formation indices.
                out = service.start(gid, session=getattr(logic, '_match_session', None),
                    make_reply=lambda g, p, entries: _start_reply(logic, request, resp, g, p, entries))
                custom_stadium.project_home_start(
                    logic.conn, request, out, game_id=game['game_id'], side=game['user_side'],
                    native_identity=getattr(logic, '_lan_native_view', None))
            else:
                import club_store
                user = (_possible_identity(request.get('user_id'))
                        or _possible_identity(club_store.get_meta(logic.conn, 'user_id')))
                history = None
                if user is not None and user < 2**32:
                    history = dict(user_id=user, user_name=club_store.get_meta(logic.conn, 'user_name', ''))
                score = read_score(request, game, history=history)
                out = service.finish(gid, score,
                    native_history=history,
                    capture_events=lambda g, r: cup_report.recorded_events(logic.conn, request, g, r),
                    make_reply=lambda g, s, result, settlement: _result_reply(logic, request, resp, g, s, result, settlement))
                if game['status'] == 'settled':
                    # Keep the recorded score and match outcome. Refresh the
                    # navigation fields for the active edition on exact retries.
                    event_result = (out.get('game_end_result', {}).get('extra_match_result') or {}).get('event_match_result')
                    if isinstance(event_result, dict):
                        latest = service.state(mode)
                        stage = game['match_context']['stage']
                        event = EVENTS[mode][0 if stage in ('group', 'league') else 1]
                        event_result['event_log'] = _event_log(logic, latest, event, stage=stage)
                        event_result['event_compe_log'] = _competition_log(
                            logic, mode, latest, COMPETITIONS[mode][0])
                        eliminated = rules.elimination_fixture(latest)
                        if eliminated and eliminated['id'] == game['fixture']:
                            event_result['ch_mission_result'] = cup_mission.result_status(latest, stage)
                            out['cup_progress'] = _progress(latest)
            out = copy.deepcopy(out)
            out.update(msgid=mid, rqid=request.get('rqid'))
            return out
        # Explicit cup commands may not fall through to captured unrelated data.
        raise CupError('unsupported_cup_command')
    except ValueError as error:
        return _error(mid, req, error, getattr(logic, 'conn', None))
