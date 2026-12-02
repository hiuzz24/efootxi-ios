"""Protocol compatibility for the ios-v16 native Master League (ml_event*.pyc).

The v16 adapter was written from the client's command names; its requests and
replies do not match the client's generated (commandautomake) parsers in a few
places, which leaves the transfer market, purchases, coach market and story
screens unusable. This layer sits outside v16's GateLogic.handle and only
translates: the request is rewritten before v16 sees it, v16 runs exactly once,
and its reply is completed afterwards. Ordinary reply completions fall back to
v16's reply on failure. Club creation/restart instead restores the pre-command
ML save and returns an error, so a mismatched team is never reported as success.

Client contracts (UnPackJson/PackJson field lists in PESmobile 11.1.110):
  market player lists  gameplayer_list: [MlEventMarketPlayerInfo{player_info, price, is_sale}],
                       gameplayer_list_total; request search_info + start_index (paged)
  coach lists          market_coach_list: [MlEventMarketCoachInfo{coach_info, price}], marketcoach_list_total
  buy player           request target_player; reply point, gameplayer: MlEventPlayer
  sell player          reply gain_point, point
  buy life             reply life_info{life, auto_recovery_time}, coin_info{coin, details}
  buy coach / set squad  achievement_notification: []
  career plan          same request as CMD_USE_MYCLUB_CAREERPLAN; reply careerplan_result_list
  episode choices      request choices_info_list[{id}]; reply ml_event_match_result_list, episode_update_info
  episode history      ml_event_episode_list: [MlEventEpisodeInfo{label, fixture, effect_info_list, detail_info}]
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import itertools
import json
import traceback
from datetime import datetime
from functools import lru_cache
from pathlib import Path

PAGE_SIZE = 50
TRANSFER_WINDOWS = (1, 2, 3, 4, 5, 6, 18, 19, 20, 21, 22, 23, 24)
SUMMARY_MARKER = 'EFX_ML1:'
_rqids = itertools.count(1)
_market_cache: dict = {}


def install():
    """Wrap r6_features.install so this layer lands outside v16's handler."""
    try:
        import r6_features
    except ImportError:
        return False  # not a v16 base
    if getattr(r6_features.install, '_ml_compat', False):
        return True
    original = r6_features.install

    def install(logic):
        out = original(logic)
        wrap(type(logic))
        return out
    install._ml_compat = True
    r6_features.install = install
    return True


def wrap(cls):
    if getattr(cls.handle, '_ml_compat', False):
        return
    previous = cls.handle

    def handle(self, mid, req):
        if isinstance(req, dict):
            if req.get('event_id') == 100004:
                req['event_id'] = 1030006
            if req.get('match_category') == 'EVENT_ML':
                req['match_category'] = 'ML_EVENT'
        fix = HANDLERS.get(mid)
        if fix is None or not isinstance(req, dict):
            reply = previous(self, mid, req)
        else:
            reply = fix(self, previous, mid, req)
        reply = _complete_progress_replies(self, previous, mid, req, reply)
        if isinstance(mid, str) and ('ML_EVENT' in mid or mid == 'CMD_SET_EVENT_ENTER'):
            _debug_log(mid, req, reply)
        return reply
    handle._ml_compat = True
    cls.handle = handle


# --- helpers ---------------------------------------------------------------------

DEBUG_LOG_LIMIT = 8 * 1024 * 1024


def _debug_log(mid, req, reply):
    """Full ML request/reply on the device (Documents/efootxi/ml_debug.log), for crash reports."""
    import os
    home = os.environ.get('EFOOTXI_DOCUMENTS')
    try:
        # 26 Oct: EFOOTXI_DOCUMENTS is not set on iOS; write beside the other EFX logs instead.
        path = Path(home) / 'ml_debug.log' if home else Path.home() / 'Documents' / 'Efootxi-China-logs' / 'ml_debug.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > DEBUG_LOG_LIMIT:
            path.unlink()
        line = json.dumps(dict(at=datetime.now().isoformat(timespec='seconds'), msgid=mid, request=req, reply=reply),
                          ensure_ascii=False, default=str)
        with path.open('a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:  # noqa: BLE001 - diagnostics must never break a reply
        traceback.print_exc()


def _internal_rqid():
    return f'ml-compat-{next(_rqids)}'


def _event_id(req):
    import ml_event_entry
    return req.get('event_id') or ml_event_entry.EVENT_ID


def _state(self):
    import efx_ml_event_v16 as ml_event
    return ml_event.state(self.conn)


def _team(self, previous, req):
    reply = previous(self, 'CMD_GET_ML_EVENT_INFO', dict(event_id=_event_id(req), rqid=_internal_rqid(),
                                                         msgid='CMD_GET_ML_EVENT_INFO'))
    return reply if isinstance(reply, dict) else {}


def _ident(value):
    """{id, serial} from the shapes the client and v16 use for one player."""
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        if isinstance(value.get('gameplayer_id'), dict):
            value = value['gameplayer_id']
        if 'id' in value and 'serial' in value:
            return dict(id=int(value['id']), serial=int(value['serial']))
    return None


def _guarded(reply, complete):
    """Complete a successful reply; on any failure keep v16's reply as it was."""
    if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
        return reply
    out = copy.deepcopy(reply)
    try:
        complete(out)
        return out
    except Exception:  # noqa: BLE001 - never worse than v16 alone
        traceback.print_exc()
        return reply


def _ml_player(gameplayer, team_reply=None):
    """MlEventPlayer for one gameplayer, taken from the team when v16 has it."""
    ident = _ident(gameplayer)
    for entry in ((team_reply or {}).get('ml_event_team') or {}).get('player_list') or []:
        if _ident(entry.get('gameplayer')) == ident:
            return copy.deepcopy(entry)
    import efx_ml_event_v16 as ml_event
    return dict(gameplayer=copy.deepcopy(gameplayer), stamina=100, condition=2,
                sell_point=getattr(ml_event, 'PLAYER_SELL_POINT', 50), episode_effect_info=[])


# --- purchases and squad -------------------------------------------------------------

@lru_cache(maxsize=1)
def _club_defaults():
    with gzip.open(Path(__file__).with_name('ml_rosters.json.gz'), 'rt', encoding='utf-8') as f:
        data = json.load(f)
    if data.get('schema') != 1:
        raise ValueError('大师联赛球员数据版本不匹配')
    return data


def _club_player(conn, pid, team_id):
    """Resolve a definition without granting cards to the user's main club."""
    import managed_card_pool
    import club_store as store
    card = managed_card_pool.library_entry(conn, pid)
    if card is None:
        row = conn.execute('SELECT payload FROM managed_cards WHERE (CAST(card_id AS INTEGER) & 16777215)=? '
                           'ORDER BY CAST(card_id AS INTEGER) LIMIT 1', (pid & 0xFFFFFF,)).fetchone()
        card = json.loads(row[0]) if row else None
    if card is None:
        defaults = _club_defaults()['players']
        params = defaults.get(str(pid)) or defaults.get(str(pid & 0xFFFFFF))
        if params is None:
            raise ValueError(f'缺少球员 {pid} 的基础数据')
        params = list(params)
        params[46] += datetime.now().year - 2016
        card = dict(parameters=params, type='NORMAL', default_rarity=1,
                    initial_base_team_id=team_id, initial_base_national_team_id=0,
                    initial_booster_id_list=[0, 0, 0], additional_position=[], additional_skill_id=[],
                    level_info=dict(level=1, level_limit=1, exp_current_level=0,
                                    exp_to_next_level=0, exp_total=0, customize_point=0),
                    sell_gp=0, sell_item_list=[], acquisition_date=0, is_lock='NO',
                    play_style=params[61:63])
    card = copy.deepcopy(card)
    card.update(gameplayer_id=dict(id=pid, serial=0), games=0, goal=0, assist=0, red_card=0)
    card['initial_base_team_id'] = team_id
    return store.wire_player(card, 'list')


def _club_selection(req):
    """The client wraps MlEventSquad inside its command's squad_data."""
    wrapper = req.get('squad_data')
    wrapper = wrapper if isinstance(wrapper, dict) else {}
    team_id = int(wrapper.get('selected_team_id') or req.get('selected_team_id')
                  or req.get('select_team_id') or req.get('team_id') or 0)
    data = wrapper.get('squad_data', wrapper)
    if team_id <= 0 or not isinstance(data, dict):
        raise ValueError('所选球队数据无效')
    return team_id, copy.deepcopy(data), wrapper


def _club_members(self, team_id, data, *, default_roster=False):
    if default_roster:
        preset = _club_defaults()['teams'].get(str(team_id))
        if not preset:
            raise ValueError('找不到所选球队的官方名单')
        data['player_list'] = [dict(gameplayer_id=dict(id=pid, serial=0), uniform_number=num)
                               for pid, num in preset['players']]
        # Keep the native gameplan contract; substitute the new team's shape.
        for plan in (data.get('squad_gameplan') or {}).get('formation') or []:
            if preset['formation']:
                shape = [dict(role=r, position_x=x, position_y=y) for r, x, y in preset['formation']]
                plan.update(formation_offensive=copy.deepcopy(shape), formation_defensive=copy.deepcopy(shape),
                            team_style=preset['native_style'])
    slots = data.get('player_list')
    if not isinstance(slots, list) or not 11 <= len(slots) <= 40:
        raise ValueError('所选球队阵容不完整')
    members, seen = [], set()
    for slot in slots:
        ident = _ident(slot)
        if ident is None or ident['id'] < 0:
            raise ValueError('球队球员编号无效')
        if ident['id'] == 0:  # native empty substitute slots
            continue
        if ident['id'] in seen:
            raise ValueError('球队包含重复球员')
        seen.add(ident['id'])
        members.append((slot, _club_player(self.conn, ident['id'], team_id)))
    if len(members) < 11:
        raise ValueError('所选球队不足十一人')
    # Empty native substitute slots are not real ML identities. Remove them
    # and update the index-based settings, including shorter-club restarts.
    occupied = [n for n, slot in enumerate(slots) if _ident(slot)['id'] > 0]
    indices = {old: new for new, old in enumerate(occupied)}
    data['player_list'] = [slot for slot, _ in members]
    settings = (data.get('squad_gameplan') or {}).get('match_plan_settings') or {}
    count = len(members)
    if default_roster:
        settings['order'] = list(range(count)) + [255] * (40 - count)
    elif isinstance(settings.get('order'), list):
        settings['order'] = [indices.get(n, 255) for n in settings['order']]
    for field in ('set_piece_taker', 'df_overlap_setplay'):
        if isinstance(settings.get(field), list):
            fallback = 255 if field == 'df_overlap_setplay' else 0
            settings[field] = [indices.get(n, fallback) for n in settings[field]]
    if 'captain' in settings:
        settings['captain'] = indices.get(settings['captain'], 0)
    return members


def _save_club(self, state, team_id, data, members):
    import efx_ml_event_v16 as ml_event
    import ml_event_match
    import owned_coaches
    import club_store as store
    # v16's normalized team supplies an owned coach and complete gameplan.
    # Never use the unowned club manager from the client's offline database.
    native = ml_event._native_team(self.conn, state)['squad']['squad_data']
    coach = native.get('coach')
    if owned_coaches.resolve(self.conn, coach) is None:
        main = next((s for s in store.squads(self.conn) if s.get('squad_id') == store.main_squad_id(self.conn)), {})
        coach = (main.get('squad_data') or {}).get('coach')
    if owned_coaches.resolve(self.conn, coach) is None:
        coaches = store.coaches(self.conn)
        coach = [dict(coach_id=copy.deepcopy(coaches[0]['coach_id']))] if coaches else []
    if owned_coaches.resolve(self.conn, coach) is None:
        raise ValueError('大师联赛缺少可用教练')
    squad = copy.deepcopy(native)
    squad.update(copy.deepcopy(data))
    squad['coach'] = copy.deepcopy(coach)
    players, numbers = [], set()
    # The persistent v16 counter is also used by its transfer/draw operations.
    owned_max = self.conn.execute('SELECT coalesce(max(serial),0) FROM gameplayers').fetchone()[0]
    state['ml_last_serial'] = max(int(state.get('ml_last_serial') or 0), owned_max)
    for slot, player in members:
        ident = dict(id=player['gameplayer_id']['id'], serial=ml_event._next_ml_serial(state))
        if ident['serial'] >= 2147483647:
            raise ValueError('大师联赛球员编号已用尽')
        slot['gameplayer_id'] = copy.deepcopy(ident)
        number = int(slot.get('uniform_number') or 0)
        if not 1 <= number <= 99 or number in numbers:
            number = next(n for n in range(1, 100) if n not in numbers)
        numbers.add(number)
        slot['uniform_number'] = number
        player.update(gameplayer_id=ident, uniform_number=number)
        players.append(player)
    # data was copied above, before identities were allocated.
    squad['player_list'] = copy.deepcopy(data['player_list'])
    state.update(team_id=team_id, squad=squad, ml_players=players, club_roster_compat=1)
    ml_event_match.validated_squad(self.conn, state)
    ml_event.save(self.conn, state)


def _club_failure(req, mid):
    traceback.print_exc()
    return dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=req.get('rqid'))


def _restore_club(conn, saved_row):
    """v16 commits internally, so restore its exact pre-command row on failure."""
    conn.rollback()
    conn.execute('DELETE FROM ml_event_state WHERE id=1')
    if saved_row is not None:
        conn.execute('INSERT INTO ml_event_state(id,state_json,updated_at) VALUES(1,?,?)', saved_row)
    conn.commit()


def create_club(self, previous, mid, req):
    # Keep the older API (no native squad payload) working as before.
    if 'squad_data' not in req:
        return previous(self, mid, req)
    before = copy.deepcopy(_state(self))
    saved_row = self.conn.execute('SELECT state_json,updated_at FROM ml_event_state WHERE id=1').fetchone()
    try:
        team_id, data, _ = _club_selection(req)
        # Repeated create commands must not undo transfers, training or edits.
        if before.get('phase') == 'ACTIVE' and before.get('club_roster_compat'):
            return previous(self, mid, req)
        members = _club_members(self, team_id, data)
    except (ValueError, TypeError, KeyError, OSError):
        return _club_failure(req, mid)
    # v16 initializes the career, fixtures and standings exactly once.
    reply = previous(self, mid, copy.deepcopy(req))
    if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
        return reply
    try:
        state = _state(self)
        if req.get('cpu_level'):
            state['cpu_level'] = req.get('cpu_level')
        _save_club(self, state, team_id, data, members)
        team = _team(self, previous, req)
        if team.get('result') != 'NOERR':
            raise ValueError('无法读取新球队')
        out = copy.deepcopy(reply)
        out['ml_event_team'] = copy.deepcopy(team['ml_event_team'])
        out['ml_event_info'] = team.get('ml_event_info', out.get('ml_event_info'))
        return out
    except Exception:
        _restore_club(self.conn, saved_row)
        return _club_failure(req, mid)


def restart_club(self, previous, mid, req):
    change = req.get('is_change_team') in ('YES', True, 1)
    if not change:
        marker = _state(self).get('club_roster_compat')
        reply = previous(self, mid, req)
        if marker and isinstance(reply, dict) and reply.get('result') == 'NOERR':
            import efx_ml_event_v16 as ml_event
            state = _state(self)
            state['club_roster_compat'] = marker
            ml_event.save(self.conn, state)
        return reply
    before = copy.deepcopy(_state(self))
    saved_row = self.conn.execute('SELECT state_json,updated_at FROM ml_event_state WHERE id=1').fetchone()
    try:
        team_id, data, _ = _club_selection(req)
        if team_id <= 0:
            raise ValueError('请选择要更换的球队')
        if not data.get('player_list'):
            data = copy.deepcopy(before.get('squad') or {})
            members = _club_members(self, team_id, data, default_roster=True)
        else:
            members = _club_members(self, team_id, data)
    except (ValueError, TypeError, KeyError, OSError):
        return _club_failure(req, mid)
    reply = previous(self, mid, copy.deepcopy(req))
    if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
        return reply
    try:
        import efx_ml_event_v16 as ml_event
        import ml_super_league
        state = _state(self)
        state.update(team_id=team_id, team_name='')
        state.pop('competition_teams', None)
        ml_super_league.start_season(state)
        _save_club(self, state, team_id, data, members)
        info = _team(self, previous, req)
        if info.get('result') != 'NOERR':
            raise ValueError('无法读取重开的球队')
        out = copy.deepcopy(reply)
        out.update({k: copy.deepcopy(v) for k, v in info.items() if k not in ('msgid', 'rqid')})
        out['ml_event_player_update_info'] = _match_result(info)['ml_event_player_update_info']
        out['team_eng_name'] = info['ml_event_team']['team_eng_name']
        return out
    except Exception:
        _restore_club(self.conn, saved_row)
        return _club_failure(req, mid)

def buy_player(self, previous, mid, req):
    request = dict(req)
    if not request.get('gameplayer_id_list') and not request.get('player_list'):
        ident = _ident(request.get('target_player')) or _ident(request)
        if ident:
            request['gameplayer_id_list'] = [ident]
    reply = previous(self, mid, request)

    def complete(out):
        out.setdefault('point', int(_state(self).get('point') or 0))
        player = out.get('gameplayer')
        if isinstance(player, dict) and 'gameplayer' not in player:
            out['gameplayer'] = _ml_player(player, out)
    return _guarded(reply, complete)


def sell_player(self, previous, mid, req):
    request = dict(req)
    if not request.get('gameplayer_id_list'):
        ident = _ident(request)
        if ident:
            request['gameplayer_id_list'] = [ident]
    reply = previous(self, mid, request)

    def complete(out):
        import efx_ml_event_v16 as ml_event
        out.setdefault('gain_point', int(out.get('sell_point', getattr(ml_event, 'PLAYER_SELL_POINT', 50))))
        out.setdefault('point', int(_state(self).get('point') or 0))
    return _guarded(reply, complete)


def buy_life(self, previous, mid, req):
    reply = previous(self, mid, req)

    def complete(out):
        import club_store as store
        state = _state(self)
        out.setdefault('life_info', dict(life=int(out.get('life', state.get('life') or 0)),
                                         auto_recovery_time=int(state.get('life_recovery_end_time') or 0)))
        out.setdefault('coin_info', dict(coin=int(store.get_meta(self.conn, 'coin', '0') or 0), details=[]))
    return _guarded(reply, complete)


def buy_coach(self, previous, mid, req):
    request = dict(req)
    if isinstance(request.get('coach_id'), (int, str)) and str(request['coach_id']).isdigit():
        request['coach_id'] = dict(id=int(request['coach_id']), serial=int(request.get('serial') or 0))
    reply = previous(self, mid, request)

    def complete(out):
        out.setdefault('achievement_notification', [])
        out.setdefault('point', int(_state(self).get('point') or 0))
    return _guarded(reply, complete)


def set_squad(self, previous, mid, req):
    return _guarded(previous(self, mid, req), lambda out: out.setdefault('achievement_notification', []))


def use_careerplan(self, previous, mid, req):
    """The client sends the My Club point-allocation request and parses
    careerplan_result_list as [MlEventCareerplanInfoResult{careerplan_result:
    {gameplayer, careerplan_list}, sell_point}]. It sends the automatic
    allocation right after team selection; an error there is a network error.

    Each player is allocated through the gateway's real My Club operation. A
    player it rejects - e.g. editor values above 99, which the client caps when
    it builds the request - keeps its current abilities and still gets a
    complete result, so edits are never lowered and the screen can continue.
    """
    uses = req.get('gameplayer_use_list')
    if not isinstance(uses, list) or not uses:
        return previous(self, mid, req)
    team = {json.dumps(_ident(entry.get('gameplayer'))): entry
            for entry in ((_team(self, previous, req).get('ml_event_team') or {}).get('player_list') or [])
            if isinstance(entry, dict) and _ident(entry.get('gameplayer'))}
    import efx_ml_event_v16 as ml_event
    default_sell = getattr(ml_event, 'PLAYER_SELL_POINT', 50)
    results = []
    for use in uses:
        ident = _ident(use) if isinstance(use, dict) else None
        if ident is None:
            return dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=req.get('rqid'))
        member = team.get(json.dumps(ident)) or {}
        single = dict(req, msgid='CMD_USE_MYCLUB_CAREERPLAN', rqid=_internal_rqid(), gameplayer_use_list=[use])
        reply = previous(self, 'CMD_USE_MYCLUB_CAREERPLAN', single)
        applied = (reply.get('careerplan_result_list') or [None])[0] if isinstance(reply, dict) and reply.get('result') == 'NOERR' else None
        if isinstance(applied, dict) and applied.get('gameplayer'):
            result = dict(gameplayer=applied['gameplayer'],
                          careerplan_list=applied.get('careerplan_list') or _careerplan_tables(self, applied['gameplayer']))
        else:
            current = member.get('gameplayer')
            if current is None:
                import club_store as store
                owned = store.player_by_key(self.conn, ident['id'], ident['serial'])
                current = store.wire_player(owned) if owned else None
            if current is None:
                return dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=req.get('rqid'))
            result = dict(gameplayer=copy.deepcopy(current), careerplan_list=_careerplan_tables(self, current))
        results.append(dict(careerplan_result=result, sell_point=int(member.get('sell_point', default_sell))))
    return dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), careerplan_result_list=results)


# --- story ---------------------------------------------------------------------------

def _match_result(team_reply):
    return dict(progress_info=copy.deepcopy(team_reply.get('progress_info') or {}),
                ml_event_player_update_info=[
                    dict(gameplayer_id=_ident(p.get('gameplayer')), stamina=p.get('stamina', 100),
                         condition=p.get('condition', 2), sell_point=p.get('sell_point', 0), red_card=0,
                         episode_effect_info=copy.deepcopy(p.get('episode_effect_info') or []))
                    for p in ((team_reply.get('ml_event_team') or {}).get('player_list') or [])],
                episode_info_list=copy.deepcopy(team_reply.get('episode_info_list') or []))


def episode_choices(self, previous, mid, req):
    request = dict(req)
    chosen = [c.get('id') for c in request.get('choices_info_list') or [] if isinstance(c, dict)]
    if chosen and request.get('choice_id') is None:
        request.update(choice_id=chosen[0], choice=chosen[0], choices=chosen)
    reply = previous(self, mid, request)

    def complete(out):
        team = _team(self, previous, req)
        out.setdefault('ml_event_match_result_list', [_match_result(team)])
        out.setdefault('episode_update_info', dict(
            gameplayer_exp_list=[], gameplayer_list=[],
            ml_event_player_list=copy.deepcopy((team.get('ml_event_team') or {}).get('player_list') or [])))
    return _guarded(reply, complete)


def _episode(entry):
    entry = entry if isinstance(entry, dict) else {}
    detail = entry.get('detail_info') if isinstance(entry.get('detail_info'), dict) else {}
    return dict(label=str(entry.get('label') or entry.get('kind') or entry.get('choice') or ''),
                fixture=int(entry.get('fixture') or 0),
                effect_info_list=copy.deepcopy(entry.get('effect_info_list') or []),
                detail_info=dict(choices_info_list=copy.deepcopy(detail.get('choices_info_list') or []),
                                 result_info_list=copy.deepcopy(detail.get('result_info_list') or [])))


def episode_history(self, previous, mid, req):
    reply = previous(self, mid, req)

    def complete(out):
        if out.get('ml_event_episode_list'):
            return
        stories = out.get('episode_history') or []
        out['ml_event_episode_list'] = ([_episode(e) for e in stories]
                                        if stories else _played_round_episodes(_state(self)))
    return _guarded(reply, complete)


def _played_round_episodes(state):
    """Round summaries consumed by the verified native history-only bridge.

    Official labels are string enum literals, not free display text. Our marker
    is handled only at the history conversion call sites; real stories still
    use the game's normal localization. This projection never writes state.
    """
    from html import escape
    import ziru_data
    team = int(state.get('team_id') or 0)
    played = state.get('played_matches') or {}
    if not team or not isinstance(played, dict):
        return []
    episodes = []
    rounds = [(int(key), row) for key, row in played.items()
              if str(key).isdigit() and int(key) > 0 and isinstance(row, dict)]
    for fixture, row in sorted(rounds, key=lambda pair: pair[0]):
        match = next((m for m in row.get('matches') or [] if isinstance(m, dict)
                      and team in (m.get('home_team_id'), m.get('away_team_id'))), None)
        if match is None:
            continue
        home, away = match.get('home_goals'), match.get('away_goals')
        if any(type(score) is not int or score < 0 for score in (home, away)):
            continue
        mine, other = (home, away) if match['home_team_id'] == team else (away, home)
        outcome = 'Thắng' if mine > other else 'Hòa' if mine == other else 'Thua'
        home_name = ziru_data.team_label(match['home_team_id']) or str(match['home_team_id'])
        away_name = ziru_data.team_label(match['away_team_id']) or str(match['away_team_id'])
        title = '%s · %s %d–%d %s' % (outcome, home_name, home, away, away_name)
        body = ('<!doctype html><html lang="vi"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<style>body{margin:0;padding:24px;background:#101b31;color:#fff;'
                'font:20px -apple-system,sans-serif}h1{font-size:24px}'
                '.score{font-size:36px;font-weight:bold;margin:24px 0}'
                '.teams{display:flex;justify-content:space-between;gap:24px}'
                '.result{color:#bdff51}</style></head><body>'
                '<h1>Mùa giải %d · Vòng %d</h1><div class="teams"><span>%s</span>'
                '<span>%s</span></div><div class="score">%d – %d</div>'
                '<p class="result">%s</p><p>Kết quả trận đấu đã được ghi nhận.</p></body></html>'
                % (int(state.get('season') or 1), fixture, escape(home_name), escape(away_name),
                   home, away, escape(outcome)))
        # 26 Oct (Claude): the client only understands its own episode enum literals (PESmobile string
        # table: SEASON_OPENING, FULL_TEAM_PRACTICE, SELF_ANALYSIS, REST_SMALL ...). Free text/HTML in
        # `label` rendered black cards and a blank detail page, so map each played round to a team-level one.
        label = ('SEASON_OPENING' if fixture == 1 else 'FULL_TEAM_PRACTICE' if mine > other
                 else 'REST_SMALL' if mine == other else 'SELF_ANALYSIS')
        episodes.append(_episode(dict(label=label, fixture=fixture)))
    return episodes


# --- transfer market -------------------------------------------------------------------

def _state_signature(self):
    """Only who is in the ML team changes a market list (prices and is_in_squad),
    not points, lives or story progress."""
    state = _state(self)
    roster = dict(squad=state.get('squad'), ml_players=state.get('ml_players'), coach=state.get('coach'),
                  team=state.get('team_id'), season=state.get('season'))
    return hashlib.sha1(json.dumps(roster, sort_keys=True, default=str).encode()).hexdigest()


_LIBRARY_OVERALL: dict = {}


def _library_overall(conn):
    sig = conn.execute('SELECT count(*), coalesce(max(rowid),0) FROM managed_cards').fetchone()
    if sig not in _LIBRARY_OVERALL:
        table = {}
        for card_id, overall in conn.execute("SELECT card_id, json_extract(payload,'$._overall') FROM managed_cards"):
            if overall is not None:
                table[int(card_id)] = int(overall)
        _LIBRARY_OVERALL.clear()
        _LIBRARY_OVERALL[sig] = table
    return _LIBRARY_OVERALL[sig]


def _overall(player, library=None):
    value = player.get('_overall') if isinstance(player, dict) else None
    if type(value) is int:
        return value
    ident = _ident(player)
    if library and ident and ident['id'] in library:
        return library[ident['id']]
    try:
        import native_overall
        import player_parameters
        return int(native_overall.rating(player_parameters.owned_parameters(player)))
    except Exception:  # noqa: BLE001
        return 0


def _market_item(entry, is_sale=True, library=None):
    """MlEventMarketPlayerInfo from a v16 market entry or an ML team player."""
    player = entry.get('player_info') or entry.get('gameplayer') or {}
    if isinstance(player, dict) and isinstance(player.get('gameplayer'), dict):
        player = player['gameplayer']  # an MlEventPlayer
    item = dict(player_info=copy.deepcopy(player), price=int(entry.get('price', entry.get('sell_point', 0)) or 0),
                is_sale='YES' if is_sale and entry.get('is_in_squad') != 'YES' else 'NO')
    item['_overall'] = _overall(player, library)
    return item


def _full_list(self, previous, mid, req):
    key = (mid, _state_signature(self))
    if key not in _market_cache:
        library = _library_overall(self.conn)
        if mid == 'CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST':
            team = _team(self, previous, req)
            items = [_market_item(p, is_sale=True, library=library)
                     for p in ((team.get('ml_event_team') or {}).get('player_list') or [])]
        else:
            reply = previous(self, mid, dict(req, rqid=_internal_rqid()))
            if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
                return None, reply
            items = [_market_item(e, library=library) for e in reply.get('gameplayer_list') or [] if isinstance(e, dict)]
        for stale in [k for k in _market_cache if k[0] == mid]:
            _market_cache.pop(stale, None)
        _market_cache[key] = items
    return _market_cache[key], None


def _match(item, search):
    params = (item['player_info'] or {}).get('parameters') or [None]

    def accepts(value, actual):
        if value in (None, '', [], {}, 0, 'NONE', 'ALL'):
            return True
        if isinstance(value, list):
            return actual in value or not value
        if isinstance(value, dict):
            low = value.get('min', value.get('low', value.get('from')))
            high = value.get('max', value.get('high', value.get('to')))
            return (low is None or actual >= low) and (high is None or actual <= high)
        return actual == value
    player = item['player_info'] or {}
    checks = (('position', params[0]), ('overall', item['_overall']),
              ('team_id', player.get('initial_base_team_id')), ('nation_id', player.get('_nation_id')),
              ('league_id', player.get('_league_id')), ('rarity', player.get('default_rarity')))
    try:
        return all(accepts(search.get(name), actual) for name, actual in checks if name in search)
    except TypeError:
        return True


def _sorted(items, search):
    kind = str(search.get('sort_type') or '').upper()
    ascending = str(search.get('ascending_order') or '').upper() in ('YES', 'TRUE', '1')
    if 'PRICE' in kind:
        key = lambda i: i['price']  # noqa: E731
    elif 'LEVEL' in kind:
        key = lambda i: int(((i['player_info'] or {}).get('level_info') or {}).get('level') or 0)  # noqa: E731
    else:
        key = lambda i: i['_overall']  # noqa: E731 - default and OVERALL
    return sorted(items, key=key, reverse=not ascending)


def market_players(self, previous, mid, req):
    try:
        items, failed = _full_list(self, previous, mid, req)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return previous(self, mid, req)
    if items is None:
        return failed
    search = req.get('search_info') if isinstance(req.get('search_info'), dict) else {}
    kept = [i for i in items if _match(i, search)]
    if items and not kept:
        kept = list(items)   # 26 Oct: a search field we read wrongly must not leave the market empty
    chosen = _sorted(kept, search)
    _debug_log(mid + '#counts', dict(search=search, start_index=req.get('start_index')),
               dict(total=len(items), after_filter=len(chosen)))
    try:
        start = max(0, int(req.get('start_index') or search.get('start_index') or 0))
    except (TypeError, ValueError):
        start = 0
    page = [{k: v for k, v in i.items() if k != '_overall'} for i in chosen[start:start + PAGE_SIZE]]
    return dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), gameplayer_list=copy.deepcopy(page),
                gameplayer_list_total=len(chosen))


def market_coaches(self, previous, mid, req):
    reply = previous(self, mid, req)

    def complete(out):
        import efx_ml_event_v16 as ml_event
        price = getattr(ml_event, 'COACH_MARKET_PRICE', 150)
        coaches = [dict(coach_info=copy.deepcopy(c), price=price)
                   for c in out.get('coach_list') or [] if isinstance(c, dict)]
        if mid == 'CMD_GET_ML_EVENT_MARKET_MYTEAM_COACHLIST':
            out.setdefault('market_coach_list', coaches)
            return
        try:
            start = max(0, int(req.get('start_index') or 0))
        except (TypeError, ValueError):
            start = 0
        out['market_coach_list'] = coaches[start:start + PAGE_SIZE]
        out['marketcoach_list_total'] = len(coaches)
    return _guarded(reply, complete)


# --- career plan tables ------------------------------------------------------------

# LOGIN's common_careerplan_info (captured official reply). The client's
# CMD_USE_ML_EVENT_CAREERPLAN builder indexes each player's data_list by group
# and aborts (out-of-range) when GET_ML_EVENT_INFO has no table for the player.
CAREERPLAN_GROUPS = [
    ('SHOOT', ['ABILITY_SHOT', 'ABILITY_PLACE_KICKING', 'ABILITY_BALL_SPIN_CONTROL']),
    ('PASS', ['ABILITY_SHORT_PASS', 'ABILITY_LONG_PASS']),
    ('DRIBLE', ['ABILITY_DRIBBLE', 'ABILITY_BALL_CONTROL', 'ABILITY_BALL_TOUCH']),
    ('QUICKNESS', ['ABILITY_OFFENSE_DECISION', 'ABILITY_EXPLOSIVE_POWER', 'ABILITY_BODY_CONTROL']),
    ('STRENGTH', ['ABILITY_KICKING_POWER', 'ABILITY_SPEED', 'ABILITY_STAMINA']),
    ('AERIAL', ['ABILITY_HEADING', 'ABILITY_JUMP', 'ABILITY_BODY_BALANCE']),
    ('DEFENCE', ['ABILITY_DEFENSE_DECISION', 'ABILITY_INTERCEPT', 'ABILITY_AGGRESSIVENESS', 'ABILITY_CONSCIOUS_DEFENSE']),
    ('GK1', ['ABILITY_GK_DECISION', 'ABILITY_JUMP']),
    ('GK2', ['ABILITY_CLEARANCES', 'ABILITY_DEFLECTING']),
    ('GK3', ['ABILITY_CATCHING', 'ABILITY_COLLAPSING']),
]


def _careerplan_tables(self, gameplayer):
    plan = []
    builder = getattr(self, '_careerplan_list', None)
    if builder is not None:
        plan = builder([gameplayer]) or []
    usable = [info for info in plan if isinstance(info, dict)
              and len(info.get('data_list') or []) >= len(CAREERPLAN_GROUPS)]
    if usable:
        return usable
    return [dict(type='PARAMETER', effect=1,
                 data_list=[dict(parameter_type=kind, count=0, parameter_list=list(names), point=1)
                            for kind, names in CAREERPLAN_GROUPS])]


def _original_parameters(self, ident, gameplayer):
    import club_store as store
    try:
        owned = store.player_by_key(self.conn, ident['id'], ident['serial'])
    except Exception:  # noqa: BLE001 - ML-only identities are not in gameplayers
        owned = None
    base = (owned or {}).get('_careerplan_base_parameters')
    if isinstance(base, list) and len(base) == len(gameplayer.get('parameters') or []):
        return list(base)
    return list(gameplayer.get('parameters') or [])


def ml_info(self, previous, mid, req):
    def complete(out):
        known = {}
        for entry in out.get('careerplan_info_list') or []:
            ident = _ident(entry) if isinstance(entry, dict) else None
            if ident and entry.get('careerplan_list'):
                known[json.dumps(ident)] = entry
        rows = []
        for entry in ((out.get('ml_event_team') or {}).get('player_list') or []):
            gameplayer = entry.get('gameplayer') if isinstance(entry, dict) else None
            ident = _ident(gameplayer)
            if ident is None:
                continue
            rows.append(known.get(json.dumps(ident)) or dict(
                gameplayer_id=ident, careerplan_list=_careerplan_tables(self, gameplayer),
                original_parameters=_original_parameters(self, ident, gameplayer)))
        out['careerplan_info_list'] = rows
        schedule = out.get('schedule') or {}
        for f in schedule.get('fixture_info_list') or []:
            if f.get('fixture') in TRANSFER_WINDOWS:
                f['is_transfer'] = 'YES'
        # 26 Oct: the schedule may sit under another key; open the window wherever a fixture carries is_transfer.
        windows = TRANSFER_WINDOWS
        def mark(o):
            if isinstance(o, dict):
                if 'is_transfer' in o and (o.get('fixture') in windows or o.get('fixture_no') in windows):
                    o['is_transfer'] = 'YES'
                for v in o.values():
                    mark(v)
            elif isinstance(o, list):
                for v in o:
                    mark(v)
        mark(out)
    return _guarded(previous(self, mid, req), complete)


def _complete_progress_replies(self, previous, mid, req, reply):
    """Every native ML progress update replaces the client's sale vector.

    In particular PROCEED and the nested VSCOM result must advertise the market
    too. Updating GET_INFO alone was undone at the next successful match.
    Keep other modes' progress_info (including campaign pass) untouched.
    """
    if not isinstance(reply, dict) or reply.get('result') != 'NOERR' or not isinstance(req, dict):
        return reply
    targets = []
    def collect(value, in_ml=False):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == 'progress_info' and in_ml and isinstance(child, dict):
                    targets.append(child)
                elif key in ('ml_event_match_result', 'ml_event_match_result_list'):
                    collect(child, True)
                elif isinstance(child, (dict, list)):
                    collect(child, False if key == 'campaign_pass_result' else in_ml)
        elif isinstance(value, list):
            for child in value:
                collect(child, in_ml)
    collect(reply, isinstance(mid, str) and 'ML_EVENT' in mid)
    if not targets:
        return reply
    try:
        state = _state(self)
        ids = None
        for progress in targets:
            fixture = int(progress.get('fixture') or state.get('fixture') or 0)
            explicit = progress.get('is_transfer')
            opened = explicit == 'YES' if explicit is not None else fixture in TRANSFER_WINDOWS
            if opened and state.get('phase') == 'ACTIVE':
                if ids is None:
                    ids = _sale_player_ids(self, previous, req)
                progress['sale_player_id_list'] = copy.deepcopy(ids)
            else:
                progress['sale_player_id_list'] = []
    except Exception:
        traceback.print_exc()
    _open_transfer_windows(reply)
    return reply


def _open_transfer_windows(reply):
    """26 Oct (Claude): PROCEED / match-result replies carry the schedule too; the client keeps the
    latest one, so the transfer windows must be open there as well as in GET_ML_EVENT_INFO."""
    def mark(o):
        if isinstance(o, dict):
            if 'is_transfer' in o and (o.get('fixture') in TRANSFER_WINDOWS or o.get('fixture_no') in TRANSFER_WINDOWS):
                o['is_transfer'] = 'YES'
            for v in o.values():
                mark(v)
        elif isinstance(o, list):
            for v in o:
                mark(v)
    try:
        mark(reply)
    except Exception:
        traceback.print_exc()


def _sale_player_ids(self, previous, req):
    """Project the real transfer catalog as native GameplayerId definitions."""
    items, _ = _full_list(self, previous, 'CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST', req)
    ids = set()
    for item in items or []:
        if item.get('is_sale') != 'YES':
            continue
        ident = _ident(item.get('player_info'))
        if ident is not None and type(ident['id']) is int and ident['id'] > 0:
            ids.add(ident['id'])
    return [dict(id=pid, serial=0) for pid in sorted(ids)]



# --- supporters / league ranking after a Master League match (26 Oct) ---------------

def _ranking_rows(self):
    import ml_event_match
    import ziru_data
    state = _state(self)
    team = int(state.get('team_id') or 0)
    table = []
    try:
        table = list(ml_event_match.ranking(state) or []) if team else []
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    rows = []
    for r in table:
        if not isinstance(r, dict):
            continue
        tid = int(r.get('team_id') or 0)
        if not tid:
            continue
        g = lambda k: int(r.get(k) or 0)  # noqa: E731
        rows.append(dict(team_id=tid, team_name=ziru_data.team_label(tid) or 'Team %d' % tid, is_user=tid == team,
                         winning_points=g('winning_points') or g('points'), wins=g('wins'), draws=g('draws'),
                         losses=g('losses'), goals=g('goals'), goals_against=g('goals_against'),
                         diff=g('diff') or g('goals') - g('goals_against')))
    if team and not any(x['is_user'] for x in rows):
        rows.insert(0, dict(team_id=team, team_name=ziru_data.team_label(team) or 'Team %d' % team, is_user=True,
                            winning_points=0, wins=0, draws=0, losses=0, goals=0, goals_against=0, diff=0))
    fans = int(state.get('fans') or 0)
    for x in rows:
        x['fans'] = fans if x['is_user'] else 1000 + x['wins'] * 300 + x['draws'] * 100 + x['goals'] * 10
    return rows


def ranking(self, previous, mid, req):
    options = [o for o in (req.get('ranking_option_list') or req.get('ranking_request') or []) if isinstance(o, dict)]
    if not options or not all(str(o.get('ranking_type') or '').startswith('ML_EVENT') for o in options):
        return previous(self, mid, req)
    try:
        import time
        import club_store as store
        rows = _ranking_rows(self)
        try:
            user_name = store.get_meta(self.conn, 'user_name', '') or 'EFX'
        except Exception:  # noqa: BLE001
            user_name = 'EFX'
        user_id = int(req.get('user_id') or 0)
        now = int(time.time())
        lists = []
        for opt in options:
            kind = opt['ranking_type']
            if kind == 'ML_EVENT_FANS':
                order = sorted(rows, key=lambda x: (-x['fans'], -x['winning_points'], -x['diff'], x['team_id']))
            else:
                order = sorted(rows, key=lambda x: (-x['winning_points'], -x['diff'], -x['goals'], x['team_id']))
            data = []
            for rank, x in enumerate(order, 1):
                mine = x['is_user']
                score = x['fans'] if kind == 'ML_EVENT_FANS' else x['winning_points']
                data.append(dict(
                    rank=rank,
                    user_info=dict(user_id=user_id if mine else 0, user_name=user_name if mine else x['team_name'],
                                   platform='IOS', is_deleted='NO',
                                   avatar=dict(is_already_set='NO', player_id=0, special_id=0, background_id=0,
                                               special_id_background=0, is_enable_player='NO')),
                    team_id=x['team_id'], selected_team_id=x['team_id'], team_name=x['team_name'],
                    rating=score, value=score, record=score, winning_points=x['winning_points'],
                    match_num=x['wins'] + x['draws'] + x['losses'], wins=x['wins'], losses=x['losses'],
                    draws=x['draws'], goals=x['goals'], goals_against=x['goals_against'], diff=x['diff'],
                    trophy_type=0, accomplished_time=0, is_com='NO' if mine else 'YES', is_myself='YES' if mine else 'NO'))
            lists.append(dict(date=now, ranking_type=kind, ranking_state='STATE_PUBLISHED', total_rank_num=len(data),
                              is_exist_myself='YES' if any(x['is_user'] for x in rows) else 'NO',
                              start_index=int(opt.get('start_index') or 0), ranking_data_list=data))
        reply = dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), online_last_update=now, ranking_data_lists=lists)
        _debug_log(mid, req, reply)
        return reply
    except Exception:  # noqa: BLE001 - never worse than the normal reply
        traceback.print_exc()
        return previous(self, mid, req)



def enter_event(self, previous, mid, req):
    """26 Oct: the client picks the ML club in SET_EVENT_ENTER (is_first YES, select_team_id) and sends no
    CMD_CREATE_ML_EVENT_SQUAD; create the club from its official roster so the main squad is never used."""
    reply = previous(self, mid, req)
    try:
        if (req.get('event_id') != 1030006 or str(req.get('is_first') or '').upper() != 'YES'
                or not isinstance(reply, dict) or reply.get('result') != 'NOERR'):
            return reply
        team_id = int(req.get('select_team_id') or 0)
        state = _state(self)
        if team_id <= 0 or (state.get('phase') == 'ACTIVE' and state.get('club_roster_compat')):
            return reply
        if not _club_defaults()['teams'].get(str(team_id)):
            return reply
        import efx_ml_event_v16 as ml_event
        native = ml_event._native_team(self.conn, state)['squad']['squad_data']
        data = dict(squad_gameplan=copy.deepcopy(native.get('squad_gameplan') or {}))
        _club_members(self, team_id, data, default_roster=True)   # official roster + formation
        create = dict(msgid='CMD_CREATE_ML_EVENT_SQUAD', rqid=_internal_rqid(), event_id=1030006,
                      cpu_level=req.get('cpu_level'), squad_data=dict(selected_team_id=team_id, squad_data=data))
        out = create_club(self, previous, 'CMD_CREATE_ML_EVENT_SQUAD', create)
        if req.get('cpu_level'):
            st = _state(self)
            if st.get('cpu_level') != req.get('cpu_level'):
                st['cpu_level'] = req.get('cpu_level')
                ml_event.save(self.conn, st)
        _debug_log('CMD_SET_EVENT_ENTER#create', create, out)
    except Exception:  # noqa: BLE001 - never worse than the plain entry
        traceback.print_exc()
    return reply


HANDLERS = {
    'CMD_SET_EVENT_ENTER': enter_event,
    'CMD_GET_RANKING': ranking,
    'CMD_GET_ML_EVENT_INFO': ml_info,
    'CMD_CREATE_ML_EVENT_SQUAD': create_club,
    'CMD_SEND_ML_EVENT_RESTART': restart_club,
    'CMD_BUY_ML_EVENT_MARKET_PLAYER': buy_player,
    'CMD_SELL_ML_EVENT_PLAYER': sell_player,
    'CMD_BUY_ML_EVENT_LIFE': buy_life,
    'CMD_BUY_ML_EVENT_MARKET_COACH': buy_coach,
    'CMD_SET_ML_EVENT_SQUAD_INFO': set_squad,
    'CMD_USE_ML_EVENT_CAREERPLAN': use_careerplan,
    'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO': episode_choices,
    'CMD_GET_ML_EVENT_EPISODE_HISTORY': episode_history,
    'CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST': market_players,
    'CMD_GET_ML_EVENT_MARKET_FREE_PLAYERLIST': market_players,
    'CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST': market_players,
    'CMD_GET_ML_EVENT_MARKET_STANDARD_COACHLIST': market_coaches,
    'CMD_GET_ML_EVENT_MARKET_MYTEAM_COACHLIST': market_coaches,
}
