"""Explicit, disabled-by-default LAN routing before owned-reference rewriting.

Only the room adapter owns its exact game IDs. The native engine still performs
the connection and simulation. Its installation view maps to the original local
account; persistent account IDs, VSCOM states and saves retain their own identity.
"""
from __future__ import annotations

import copy
from functools import lru_cache
import json
from pathlib import Path
import time

import lan_match_wire as wire

RESULT_COMMANDS = frozenset({'CMD_SET_GAME_RESULT', 'CMD_GET_GAME_RESULT', 'CMD_CHECK_GAME_RESULT'})
OPEN_COMMANDS = frozenset({'CMD_CREATEJOIN_ROOM', 'CMD_JOIN_ROOM', 'CMD_GET_ROOM_INFO'})
RELAY_QUALITY_COMMAND = 'CMD_GET_GAMERELAY_QUALITYCHECK_LIST'
POLICY_PATH = Path(__file__).resolve().parents[2]/'outputs/reference/lan-mode-policy.json'
_RENDEZVOUS_FAILURES = frozenset({
    'android-application-unavailable', 'android-network-binding-unavailable',
    'wifi-network-unavailable', 'ipv4-interface-required', 'ipv4-route-unavailable',
    'direct-room-unreachable', 'invalid-routed-room-peer', 'routed-room-peer-changed',
    'lan-discovery-send-failed', 'lan-discovery-timeout',
    'lan_installation_identity_unavailable', 'lan_account_identity_mismatch',
    'native-user-id-collision', 'installation-identity-collision',
    'missing-room-settings', 'unsupported-room-mode-or-password',
    'missing-native-endpoint', 'invalid-native-host-endpoint', 'invalid-nat-type',
    'invalid-room-match-time', 'invalid-match-environment', 'invalid-lan-environment',
})


@lru_cache(maxsize=1)
def _policy():
    value = json.loads(POLICY_PATH.read_text(encoding='utf-8'))
    if value.get('schema') != 1 or type(value.get('runtime_enabled')) is not bool:
        raise ValueError('Invalid LAN policy')
    return value


def _enabled(logic):
    return getattr(logic, '_lan_policy', None) or _policy()


def native_identity_view(logic):
    """One installation identity for native caches; account storage stays local."""
    existing=getattr(logic,'_lan_native_view',None)
    if existing is not None:return existing
    if getattr(logic,'_lan_identity_checked',False):return None
    policy=_enabled(logic)
    if policy.get('native_identity_enabled')is not True:return None
    logic._lan_identity_checked=True
    from lan_identity import load_identity,NativeIdentityView,AndroidUnavailable,IdentityError
    try:
        identity=load_identity()
        import club_store as store
        uid=store.get_meta(logic.conn,'user_id','')
        if not uid:
            uid=((getattr(logic,'responses',{}).get('CMD_LOGIN')or{}).get('pes_user_info')or{}).get('user_id',0)
        if type(uid)is bool:raise IdentityError('invalid_saved_account_identity')
        view=NativeIdentityView(identity,account_uid=int(uid or 0))
    except AndroidUnavailable:
        # Ordinary host tools have no Android Context. They may inject a view
        # explicitly; production LAN requires one and fails at its entry below.
        logic._lan_identity_error='android_identity_context_unavailable'
        return None
    except (IdentityError,ValueError,OSError)as error:
        logic._lan_identity_error=type(error).__name__
        return None
    logic._lan_native_view=view
    return view


def completed_login(logic):
    """End the previous LAN session after the account accepted a new login."""
    adapter = getattr(logic, '_lan_adapter', None)
    import lan_native_candidates
    lan_native_candidates.set_idle_game(None)
    if adapter is not None:
        lan_native_candidates.release_route()
        _remember(logic, adapter)
        adapter.abandon_session()
        logic._lan_start_snapshots = {}
    if getattr(logic, '_lan_running_game_id', None) is not None:
        logic._lan_running_game_id = None
        logic.session_match_running = False


def completed_login_identity_view(logic,view):
    """Adopt a rotated ID only at a real successful native login boundary."""
    if (view is None or not getattr(logic,'_lan_identity_restart_required',False)
            or getattr(logic,'session_match_running',False)):
        return view
    from lan_identity import load_identity,NativeIdentityView,IdentityError
    try:
        identity=load_identity()
        if identity.native_uid==view.native_uid:return view
        replacement=NativeIdentityView(identity,account_uid=view.account_uid)
    except (IdentityError,OSError,ValueError):
        return view
    adapter=getattr(logic,'_lan_adapter',None)
    if adapter is not None:
        if adapter.active:return view
        adapter.close()
    logic._lan_adapter=None
    logic._lan_native_view=replacement
    logic._lan_identity_restart_required=False
    return replacement


def _template(logic, mid):
    field = 'squad_data_home' if mid == 'CMD_START_GAME' else 'game_end_result'
    for name in ('_lan_templates', 'responses', 'templates'):
        value = getattr(logic, name, {}).get(mid)
        if isinstance(value, dict) and isinstance(value.get(field), dict):
            return copy.deepcopy(value)
    import ziru_data
    value = (ziru_data.ml_start_game() if mid == 'CMD_START_GAME'
             else ziru_data.payload('vscom_game_result_template.json'))
    if not isinstance(value, dict) or not isinstance(value.get(field), dict):
        raise wire.LanWireError('missing_lan_native_schema')
    return copy.deepcopy(value)


def _profile(logic, req):
    import club_store as store
    profile = copy.deepcopy((getattr(logic, 'responses', {}).get('CMD_LOGIN') or {}).get('pes_user_info') or {})
    uid = req.get('user_id')
    wire.positive(uid)
    stored = store.get_meta(logic.conn, 'user_id', '')
    view=native_identity_view(logic)
    if view is not None:
        if uid!=view.native_uid or stored and str(view.account_uid)!=stored:
            raise wire.LanWireError('lan_account_identity_mismatch')
    elif _enabled(logic).get('require_native_identity')is True:
        raise wire.LanWireError('lan_installation_identity_unavailable')
    elif stored and str(uid) != stored:
        raise wire.LanWireError('lan_account_identity_mismatch')
    profile.update(user_id=uid, user_name=store.get_meta(logic.conn, 'user_name', profile.get('user_name', 'LAN Player')))
    return profile


def _remember(logic, adapter):
    gid = adapter.game_id
    if type(gid) is int and gid > 0:
        if not hasattr(logic, '_lan_seen_games'):
            logic._lan_seen_games = set()
        logic._lan_seen_games.add(gid)
        if hasattr(logic, '_lan_start_snapshots'):
            logic._lan_start_snapshots = {key: value for key, value in logic._lan_start_snapshots.items() if key == gid}


def _start(logic, adapter, req, policy):
    gid = req['game_id']
    snap = adapter.snapshot(req)
    if snap.get('game_id') != gid:
        raise wire.LanWireError('stale_lan_game')
    members = snap.get('members', [])
    own = next((row for row in members if row.get('user_id') == req.get('user_id')), None)
    if own is None or own.get('side') not in ('HOME', 'AWAY') or req.get('side') != own['side']:
        raise wire.LanWireError('lan_native_side_mismatch')
    # This cannot be activated merely because the old donor used a field.
    # Its current PVP serializer and native transport differences need review.
    if policy.get('native_start_refs_reviewed') is not True:
        raise wire.LanWireError('lan_native_start_refs_not_reviewed')
    # SyncTeamData first stores OWN/PEER, then the original START producer
    # selects by physical side. Its serialized lists are therefore HOME/AWAY.
    # Inspecting only the producer loops had incorrectly assumed its input
    # plans were already physical, rejecting the guest's peer-owned references.
    if policy.get('own_refs_convention') != 'physical_side':
        raise wire.LanWireError('lan_native_start_refs_not_reviewed')
    field = 'player_list_'+own['side'].lower()
    refs = req.get(field)
    known = getattr(logic, '_lan_start_snapshots', {}).get(gid)
    if known is not None:
        if wire._refs(refs, empty=True) != known['refs']:
            raise wire.LanWireError('lan_started_roster_changed')
        return dict(copy.deepcopy(known['reply']), rqid=req.get('rqid'))
    own_payload = wire.build_local_squad(logic, req, refs)
    published = adapter.publish_squad(req, own_payload)
    clock = getattr(logic, '_lan_clock', time.monotonic)
    pause = getattr(logic, '_lan_pause', time.sleep)
    deadline = clock()+12  # project rendezvous timeout; not an official value
    while set(published.get('lan_squads', {})) != {'HOME', 'AWAY'}:
        if clock() >= deadline:
            raise wire.LanWireError('lan_peer_squad_timeout')
        pause(.1)
        published = adapter.get_squads(req)
    reply = wire.combine_start(_template(logic, 'CMD_START_GAME'), req, gid,
        published['lan_squads'], own['side'], own_payload)
    if not hasattr(logic, '_lan_start_snapshots'):
        logic._lan_start_snapshots = {}
    logic._lan_start_snapshots[gid] = dict(refs=wire._refs(refs, empty=True), reply=copy.deepcopy(reply))
    logic._lan_running_game_id = gid
    logic.session_match_running = True
    return reply


def _trace_match(adapter, command, request, response=None, error=None):
    trace = getattr(adapter, 'diagnostics', None)
    if trace is not None:
        try:
            trace.record(command, request, response, source='gateway', error=error)
        except Exception:
            pass


def dispatch(logic, mid, req):
    """A native reply for this LAN session, or None for every other mode."""
    import lan_native_candidates as native_candidates
    policy = _enabled(logic)
    if policy.get('runtime_enabled') is not True:
        native_candidates.clear()
        native_candidates.release_route()
        native_candidates.set_idle_game(None)
        return None
    if not isinstance(req, dict):
        return None
    # Revoke before processing cancellation/new-entry or a terminal native
    # connection report, including requests which subsequently fail validation.
    if (mid in native_candidates.RESET_COMMANDS or mid in ('CMD_LOGIN','CMD_LOGOUT')
            or mid == 'CMD_SET_ROOM_USER_SQUAD_ENABLE' and req.get('is_squad_enable') == 'NO'):
        native_candidates.clear()
    if mid == 'CMD_LOGOUT':
        native_candidates.release_route()
        native_candidates.set_idle_game(None)
    if mid == RELAY_QUALITY_COMMAND:
        # This offline client does not use a public match relay. Replaying the
        # captured list launches real Internet probes before a LAN room exists.
        out = copy.deepcopy(getattr(logic, 'responses', {}).get(mid) or {})
        return dict(out, msgid=mid, rqid=req.get('rqid'), result='NOERR',
                    quality_check_data_list=[], quality_check_data_list_num=0,
                    quality_list=[], quality_list_num=0)
    from lan_session import LanError, NATIVE_COMMANDS
    if mid not in NATIVE_COMMANDS | RESULT_COMMANDS | {'CMD_START_GAME'}:
        return None
    adapter = getattr(logic, '_lan_adapter', None)
    nested = req.get('match_result')
    gid = req.get('game_id')
    seen_games = getattr(logic, '_lan_seen_games', ())
    if isinstance(nested, dict) and nested.get('game_id') is not None:
        nested_gid = nested['game_id']
        if gid is not None and gid != nested_gid:
            if not any(type(value) is int and (value in seen_games
                       or adapter is not None and adapter.owns_game(value)) for value in (gid, nested_gid)):
                return None
            return dict(msgid=mid, rqid=req.get('rqid'), result='ERR_NOT_IN_ROOM')
        gid = nested_gid
    if mid in RESULT_COMMANDS | {'CMD_START_GAME'}:
        if type(gid) is not int or not 0 < gid < 2**63:
            return None
        if adapter is None or not adapter.owns_game(gid):
            if gid not in seen_games:
                return None
            reply = dict(msgid=mid, rqid=req.get('rqid'), result='ERR_NOT_IN_ROOM')
            _trace_match(adapter, mid, req, reply)
            return reply
    elif adapter is None and mid not in OPEN_COMMANDS:
        return None
    if mid in ('CMD_START_GAME', 'CMD_SET_GAME_RESULT'):
        _trace_match(adapter, mid, req)
    try:
        if getattr(logic,'_lan_identity_restart_required',False):
            raise wire.LanWireError('lan_identity_restart_required')
        profile = _profile(logic, req)
        if adapter is None:
            # Imported and bound only after an explicit enabled room request.
            from lan_transport import Adapter
            from lan_diagnostics import Trace
            view=native_identity_view(logic)
            adapter = Adapter(req['user_id'],installation_fingerprint=view.full_fingerprint if view is not None else None,
                              diagnostics=Trace())
            logic._lan_adapter = adapter
        if mid == 'CMD_START_GAME':
            reply = _start(logic, adapter, dict(req, game_id=gid), policy)
            if getattr(logic, '_lan_running_game_id', None) == gid:
                native_candidates.set_idle_game(gid)
            _trace_match(adapter, mid, req, reply)
            return reply
        if mid in RESULT_COMMANDS:
            if gid not in getattr(logic, '_lan_start_snapshots', {}):
                raise wire.LanWireError('lan_result_before_start')
            request = dict(req, game_id=gid, msgid=mid)
            if mid == 'CMD_SET_GAME_RESULT':
                adapter.submit_result(request, wire.result_report(nested, gid))
                reply = dict(msgid=mid, rqid=req.get('rqid'), result='NOERR')
                _trace_match(adapter, mid, req, reply)
                return reply
            state = adapter.get_results(request)
            reply = wire.result_reply(_template(logic, 'CMD_GET_GAME_RESULT'), request, gid,
                state.get('reports'), state.get('members'), req['user_id'])
            if reply.get('get_match_result') == 'YES' and getattr(logic, '_lan_running_game_id', None) == gid:
                native_candidates.set_idle_game(None)
                logic._lan_running_game_id = None
                logic.session_match_running = False
            _trace_match(adapter, mid, req, reply)
            return reply
        reply = adapter.handle(mid, req, profile)
        _remember(logic, adapter)
        native_candidates.after_reply(adapter, mid, req, reply)
        if mid in ('CMD_LEAVE_ROOM', 'CMD_CANCEL_MATCHING', 'CMD_RETURN_ROOM', 'CMD_UNSET_ROOM_MATCH_READY'):
            if not adapter.owns_game(adapter.game_id):
                logic._lan_start_snapshots = {}
            if getattr(logic, '_lan_running_game_id', None) is not None:
                native_candidates.set_idle_game(None)
                logic._lan_running_game_id = None
                logic.session_match_running = False
        return reply
    except (LanError, wire.LanWireError, ValueError, OSError, KeyError, TypeError) as error:
        native_candidates.clear()
        if adapter is not None and not adapter.active:
            native_candidates.release_route()
        if mid in RESULT_COMMANDS | {'CMD_START_GAME'}:
            _trace_match(adapter, mid, req, error=error)
        if mid in OPEN_COMMANDS:
            from gateway_runtime import feedback_lan_failure
            reason = getattr(error, 'reason', '')
            label = (reason.replace('-', '_') if isinstance(reason, str) and reason in _RENDEZVOUS_FAILURES
                     else 'socket_error' if isinstance(error, OSError) else 'room_request_failed')
            feedback_lan_failure(mid, label)
        if (getattr(error,'reason','')in ('native-user-id-collision','installation-identity-collision')
                and adapter is not None and not adapter.active):
            view=native_identity_view(logic)
            if view is not None:
                try:
                    from lan_identity import rotate_identity
                    rotate_identity(expected_fingerprint=view.full_fingerprint)
                    # All native caches retain the old view until a fresh LOGIN.
                    # Do not switch only one cache midway through this process.
                    logic._lan_identity_restart_required=True
                    adapter.close()
                    logic._lan_adapter=None
                    _identity_restart_notice()
                except (ValueError,OSError):
                    logic._lan_identity_error='identity_collision_rotation_failed'
        return dict(msgid=mid, rqid=req.get('rqid'), result=getattr(error, 'result', 'ERR_NOT_IN_ROOM'))
    finally:
        if mid == 'CMD_LEAVE_ROOM' and adapter is not None and not adapter.active:
            logic._lan_start_snapshots = {}
            if getattr(logic, '_lan_running_game_id', None) is not None:
                native_candidates.set_idle_game(None)
                logic._lan_running_game_id = None
                logic.session_match_running = False


def _identity_restart_notice():
    try:
        from java import jclass
        app=jclass('com.chaquo.python.Python').getPlatform().getApplication()
        jclass('org.efootballrevival.bootstrap.LanIdentityNotice').show(app)
    except Exception:
        pass
