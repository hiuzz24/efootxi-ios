"""x24 (02 Nov): Cúp 16 đội — loại trực tiếp với máy, chế độ giải đấu sẵn có trong game.

Bộ máy giải lấy từ bản Android 73efootball V22 (cup16_mode / cup16_service bản E112, đã chạy trên client
cùng phiên bản): 16 CLB, vòng 16 -> tứ kết -> bán kết -> chung kết, một trận, hoà thì hiệp phụ + luân lưu.
Trang cây đấu của game đọc CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST (compe_unit_id, match_count,
tournament_match_list), trang trận đọc CMD_GET_EVENT_MISSION_AI_MATCH_LIST (match_list).

Phần riêng cho iOS (file này):
  - lắp lớp E112 lên lớp cup16 gốc giống e112_cup_runtime_compat của V22, chỉ phần cúp (không đụng My League);
  - opponent_squad.build của gateway iOS không có tham số source -> bọc lại;
  - sự kiện 1120005 thêm vào danh sách sự kiện (gateway và lớp danh sách của bridge iOS), dựng từ mẫu
    sự kiện thách đấu có sẵn; event_log ENTRY sau khi vào giải;
  - định tuyến: event_id 1120005, compe_unit_id 16001, hoặc game_id do cúp tạo.
"""
import copy

# x34: accept the iOS preset-challenge category and its empty home-list sentinel.

EVENT_ID = 1120005
COMPE_UNIT_ID = 16001
TEMPLATE_EVENT_IDS = (90002, 90003, 90004, 90005)
TITLE = 'Cúp 16 đội · Loại trực tiếp'
DESCRIPTION = ('16 CLB đá loại trực tiếp một trận: vòng 16 đội, tứ kết, bán kết, chung kết. Hoà thì đá hiệp phụ '
               'và luân lưu. Dùng đội hình chính của bạn, thắng 4 trận để vô địch.')
CPU_LEVELS = ['VERYEASY', 'EASY', 'NORMAL', 'HARD', 'VERYHARD', 'HARDEST', 'LEGEND']
LIST_COMMANDS = ('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO')
_state = {'installed': False}
_cache = {}


class _Squads:
    """iOS opponent_squad.build(conn, index[, division]) has no `source`; manual presets are its default."""

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        return getattr(self._module, name)

    def build(self, conn, index, *args, source=None, **kwargs):
        kwargs.pop('source', None)
        return self._module.build(conn, index, *args, **kwargs)


def install():
    if _state['installed']:
        return True
    import cup16_mode
    import cup16_mode_e112_candidate as m16
    import cup16_service_e112_candidate as s16
    import opponent_squad
    cand_mode = m16.Cup16Mode
    m16.Cup16Error = cup16_mode.Cup16Error
    m16.Cup16Mode = cup16_mode.Cup16Mode
    for name in ('enter', 'prepare', 'progress'):
        setattr(cup16_mode.Cup16Mode, name, cand_mode.__dict__[name])
    cup16_mode.progress_from_state = m16.progress_from_state
    for module in (s16, cup16_mode, m16):
        if hasattr(module, 'opponent_squad') and not isinstance(module.opponent_squad, _Squads):
            module.opponent_squad = _Squads(opponent_squad)
    if getattr(s16, 'Cup16Mode', None) is not None:
        s16.Cup16Mode = cup16_mode.Cup16Mode
    if getattr(s16, 'Cup16Error', None) is not None:
        s16.Cup16Error = cup16_mode.Cup16Error
    _state['installed'] = True
    return True


def service(logic):
    svc = getattr(logic, '_efx_cup16_service', None)
    if svc is None:
        install()
        import cup16_service_e112_candidate as s16
        svc = s16.Cup16Service(logic.conn, getattr(logic, 'responses', {}) or {}, getattr(logic, 'templates', {}) or {},
                               event_id=EVENT_ID)
        logic._efx_cup16_service = svc
    return svc


def _explicit(req):
    for key, expected in (('event_id', EVENT_ID), ('compe_unit_id', COMPE_UNIT_ID)):
        value = req.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            continue
        try:
            if int(value) == expected:
                return True
        except (TypeError, ValueError, OverflowError):
            pass
    return False


def _game_id(mid, req):
    if mid == 'CMD_GET_VSCOM_GAME_RESULT':
        result = req.get('match_result')
        if isinstance(result, dict) and result.get('game_id'):
            return result.get('game_id')
    return req.get('game_id')


def handle(logic, mid, req):
    """Route cup commands and adapt iOS's empty list to the engine's saved-squad fallback."""
    if not isinstance(req, dict):
        return None
    explicit = _explicit(req)
    category = req.get('match_category')
    event = req.get('event_id')
    # An explicit other event/category ends the context. Never intercept an AI league/ML match.
    if mid in ('CMD_LOGIN', 'CMD_LOGINBACKUP') or (isinstance(event, (int, str)) and not explicit) or category not in (None, 'EVENT_COM', 'EVENT_CHALLENGE_PRESET', 'EVENT_CHALLENGE_CUSTOM'):
        logic._efx_cup16_context = False
    if explicit:
        logic._efx_cup16_context = True
    if mid in LIST_COMMANDS:
        return None
    context = bool(getattr(logic, '_efx_cup16_context', False))
    gid = _game_id(mid, req)
    owned = False
    if mid in ('CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT') and type(gid) is int and gid > 0:
        owned = service(logic).mode.owns(gid)
        # A positive game ID is authoritative: a stale menu context cannot claim another game's result.
        if not owned and not explicit:
            return None
    if not (explicit or context or owned):
        return None
    svc = service(logic)
    if mid == 'CMD_START_GAME' and owned and req.get('player_list_home') == []:
        # The native preset challenge sends [] for the user's main squad. The E112
        # engine falls back only for an absent/None list, then still validates every
        # saved owned player and coach. Keep nonempty/malformed requests unchanged.
        req = dict(req)
        req.pop('player_list_home')
    reply = svc.handle(mid, req, explicit=explicit, context=context or owned)
    if isinstance(reply, dict) and reply.get('result') == 'NOERR':
        if mid == 'CMD_SET_EVENT_ENTER':
            reply['event_log'] = _live_log(logic)
        elif mid == 'CMD_GET_VSCOM_GAME_RESULT':
            # The native challenge screen consumes the updated event log after each round.
            log = _live_log(logic)
            logs = reply.setdefault('event_log_list', [])
            if isinstance(logs, list):
                logs[:] = [row for row in logs if not isinstance(row, dict) or row.get('event_id') != EVENT_ID]
                logs.append(log)
    if reply is None and mid in ('CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT',
                                 'CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT'):
        return dict(msgid=mid, rqid=req.get('rqid'), result='ERR_INVALID_PARAM')
    return reply


def _entered(logic):
    try:
        return bool(service(logic).mode.state(EVENT_ID))
    except Exception:
        return False


def _event(source):
    event = copy.deepcopy(source)
    event.update(event_id=EVENT_ID, event_name=TITLE, event_list_disp_name=TITLE, description_text=DESCRIPTION,
                 rule_detail_text=DESCRIPTION, ch_event_type='TOURNAMENT', compe_unit_id=COMPE_UNIT_ID,
                 ch_enable_change_cpu_level='YES', is_official_competition='NO', main_reward_list=[],
                 pt_reward_list=[], achievement_name_list=[], link_title_list=[], link_url_list=[],
                 useable_team_list=[], useable_compe_list=[])
    env = event.get('match_env')
    if isinstance(env, dict):
        env.update(exTime='YES', pk='YES', cpu_level='NORMAL')
    missions = event.get('ch_mission_info_list')
    if isinstance(missions, list) and missions and isinstance(missions[0], dict):
        missions[0].update(match_count=4, clear_condition={'type': 'TOTAL_WIN', 'value': 4},
                           ch_ai_com_level_list=list(CPU_LEVELS))
        missions[0]['compe_phase_info'] = []
        del missions[1:]
    return event


def _log(source, entered, progress=None, cpu_level='NORMAL'):
    log = copy.deepcopy(source) if isinstance(source, dict) else dict(age_category='FULL', is_ranking_fix='NO')
    log.update(event_id=EVENT_ID, entry_status='ENTRY' if entered else 'NO_ENTRY', use_preset_team_id=0)
    progress = progress or {}
    wins = int(progress.get('wins') or 0)
    rival = int(progress.get('current_opponent') or 0)
    missions = log.get('ch_mission_log')
    if not isinstance(missions, list) or not missions or not isinstance(missions[0], dict):
        missions = [dict(ch_mission='NORMAL')]
        log['ch_mission_log'] = missions
    del missions[1:]
    mission = missions[0]
    mission.update(com_level=cpu_level, is_entry_mission='YES',
                   is_current_mission='YES' if rival else 'NO', win_num=wins, win_point=wins * 3,
                   goals=int(progress.get('goals') or 0), goal_diff=int(progress.get('goal_diff') or 0),
                   played_match_num=int(progress.get('played') or 0), cleared_count=wins,
                   ch_rival_team_id=rival, can_skip='NO')
    # The template's reward belongs to a different activity and must not be presented by this cup.
    for key in ('first_clear_reward_list', 'first_reward_second_list'):
        reward = mission.get(key)
        if not isinstance(reward, dict):
            reward = {}; mission[key] = reward
        reward.update(reward_count=0, event_reward_list=[])
    mission['vscom_event_reward'] = []
    return log


def _live_log(logic):
    svc = service(logic)
    state = svc.mode.state(EVENT_ID)
    progress = svc.mode.progress(EVENT_ID) if state else None
    active = (state or {}).get('active') or {}
    opponent = active.get('opponent') or {}
    level = opponent.get('cpu_level', 'NORMAL') if isinstance(opponent, dict) else 'NORMAL'
    return _log(_cache.get('log'), bool(state), progress, level)


IOS_TEAM_KEYS = ('is_custom_team', 'is_vsai_custom_team', 'is_vsai_gameplan_disp', 'vsai_team_id_for_emblem',
                 'is_limit_control_style', 'useable_team_list')


def _ios_team(events):
    """x37e (iOS): with is_custom_team NO and no usable team the iOS client starts the cup with team 262143
    and an empty home squad (shows "%%", crashes loading the match - log 26/11 09:30). Give the cup the same
    team flags and base-team list as Master League (1030006), which the client plays with the main squad."""
    ml = next((e for e in events if isinstance(e, dict) and e.get('event_id') == 1030006
               and isinstance(e.get('useable_team_list'), list) and e['useable_team_list']), None)
    flags = {k: copy.deepcopy(ml[k]) for k in IOS_TEAM_KEYS if ml is not None and k in ml} if ml else \
        dict(is_custom_team='YES', is_vsai_custom_team='NO')
    for e in events:
        if isinstance(e, dict) and e.get('event_id') == EVENT_ID:
            e.update(copy.deepcopy(flags))


def project(logic, resp):
    """Add the cup to an event list reply (idempotent)."""
    if not isinstance(resp, dict) or resp.get('result', 'NOERR') != 'NOERR':
        return resp
    events = resp.get('event_list')
    if not isinstance(events, list):
        return resp
    if any(isinstance(e, dict) and e.get('event_id') == EVENT_ID for e in events):
        logs = resp.get('event_log_list')
        if isinstance(logs, list):
            logs[:] = [row for row in logs if not isinstance(row, dict) or row.get('event_id') != EVENT_ID]
            logs.append(_live_log(logic))
        _ios_team(events)
        return resp
    logs = resp.get('event_log_list') if isinstance(resp.get('event_log_list'), list) else None
    # Same base as V22's cup entry: a native vs-COM CHALLENGE event (the gateway list has one); the iOS bridge
    # later swaps the list for its squad-challenge template, so keep the built event for that second pass.
    source = next((e for e in events if isinstance(e, dict) and e.get('major_category') == 'CHALLENGE'
                   and e.get('is_vs_user') == 'NO'), None)
    if source is not None:
        src_log = next((l for l in logs or [] if isinstance(l, dict) and l.get('event_id') == source.get('event_id')), None)
        _cache['event'], _cache['log'] = _event(source), _log(src_log, False)
    elif _cache.get('event') is None:
        source = next((e for e in events if isinstance(e, dict) and e.get('event_id') in TEMPLATE_EVENT_IDS), None)
        if source is None:
            return resp
        src_log = next((l for l in logs or [] if isinstance(l, dict) and l.get('event_id') == source.get('event_id')), None)
        _cache['event'], _cache['log'] = _event(source), _log(src_log, False)
    events.append(copy.deepcopy(_cache['event']))
    if logs is not None:
        logs.append(_live_log(logic))
    if isinstance(resp.get('event_num'), int):
        resp['event_num'] = len(events)
    _ios_team(events)
    return resp
