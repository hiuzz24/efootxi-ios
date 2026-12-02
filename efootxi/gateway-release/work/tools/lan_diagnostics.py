"""Bounded LAN connection evidence without account credentials or player data.

The outer gate result only acknowledges a command. The native P2P error_code
is a different field and must be retained unchanged for connection diagnosis.
Nothing in this module can create a socket or change a native check result.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import threading
import time

TRACE_PATH = Path(__file__).resolve().parents[2] / 'outputs/efootball/lan-connection-feedback.json'
SOCKET_TRACE_PATH = TRACE_PATH.with_name('lan-socket-feedback.json')
SOCKET_TRACE_LOCK = threading.Lock()
SOCKET_COUNTS = ('send_peer_ok', 'send_peer_failed', 'send_other',
                 'receive_peer', 'receive_other', 'receive_failed')
MAX_EVENTS = 128
MAX_BYTES = 128 * 1024
COMMANDS = frozenset({
    'CMD_CREATEJOIN_ROOM', 'CMD_JOIN_ROOM', 'CMD_GET_ROOM_INFO', 'CMD_LEAVE_ROOM',
    'CMD_SET_ROOM_MATCH_READY', 'CMD_UNSET_ROOM_MATCH_READY',
    'CMD_SET_ROOM_USER_SQUAD_ENABLE', 'CMD_SET_ROOM_SETTINGS',
    'CMD_GET_MATCHING_RESULT', 'CMD_GET_GAME_ID', 'CMD_GET_GAME_SESSION',
    'CMD_GET_TURN_SERVER_LIST', 'CMD_SET_GAME_SESSION_CHECK_RES',
    'CMD_GET_GAME_SESSION_CHECK_RES', 'CMD_RETURN_ROOM', 'CMD_CANCEL_MATCHING',
    'LAN_SNAPSHOT', 'LAN_PUBLISH_SQUAD', 'LAN_GET_SQUADS', 'CMD_START_GAME',
    'CMD_SET_GAME_RESULT', 'CMD_GET_GAME_RESULT', 'CMD_CHECK_GAME_RESULT',
    'LAN_SUBMIT_RESULT', 'LAN_GET_RESULTS',
})
START_FAILURES = frozenset({
    'stale_lan_game', 'lan_native_side_mismatch', 'lan_native_start_refs_not_reviewed',
    'lan_started_roster_changed', 'lan_peer_squad_timeout',
    'lan_account_identity_mismatch', 'lan_installation_identity_unavailable',
    'lan_identity_restart_required', 'invalid_lan_identity', 'invalid_lan_roster',
    'invalid_lan_roster_reference', 'duplicate_lan_player', 'incomplete_lan_squad',
    'missing_lan_saved_plan', 'missing_lan_owned_instance', 'missing_lan_owned_coach',
    'invalid_lan_native_team', 'invalid_lan_peer_squad', 'invalid_lan_peer_parameters',
    'invalid_lan_peer_team', 'invalid_lan_peer_uniforms', 'invalid_lan_peer_coach',
    'lan_peer_squad_not_ready', 'lan_own_snapshot_changed', 'missing_lan_start_schema',
    'missing_lan_native_schema', 'native-handshake-not-successful', 'not-in-lan-room',
})
RESULT_FAILURES = frozenset({
    'lan_result_before_start', 'stale_lan_result', 'invalid_lan_terminal_report',
    'invalid_lan_terminal_scores', 'invalid_lan_match_members',
    'invalid_lan_result_owners', 'lan_peer_result_disagreement',
    'abnormal_lan_result', 'lan_penalty_result_incomplete',
    'missing_lan_result_schema', 'missing_lan_native_schema',
    'lan_account_identity_mismatch', 'lan_identity_restart_required',
    'lan_installation_identity_unavailable', 'invalid_lan_identity',
    'stale-game-id', 'not-in-lan-room', 'no-active-match',
})


def _fingerprint(kind, value):
    if type(value) is int and 0 < value < 2**63:
        return hashlib.sha256(f'efootxi-lan-{kind}:{value}'.encode('ascii')).hexdigest()[:16]
    return None


def _label(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,96}', value) else None


def record_socket(state, binding, counts=None, *, failure_stage=None, failure_errno=None):
    """Keep only the latest match's bounded, explicitly copyable socket summary."""
    row = dict(schema=1, scope=_label(state), wifi_binding=_label(binding),
               at_ms=int(time.time() * 1000))
    if counts is not None:
        row.update(zip(SOCKET_COUNTS, counts))
    if failure_stage is not None:
        row['failure_stage'] = _label(failure_stage)
    if type(failure_errno) is int and 0 < failure_errno <= 4095:
        row['failure_errno'] = failure_errno
    try:
        with SOCKET_TRACE_LOCK:
            SOCKET_TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
            temporary = SOCKET_TRACE_PATH.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(row, separators=(',', ':')), encoding='utf-8')
            os.replace(temporary, SOCKET_TRACE_PATH)
    except OSError:
        pass


def _endpoint(value):
    if not isinstance(value, dict):
        return None
    out = {}
    for name in ('host_address', 'reflexive_address'):
        try:
            out[name] = str(ipaddress.IPv4Address(value.get(name)))
        except (ValueError, TypeError, ipaddress.AddressValueError):
            out[name] = ''
    for name, limit in (('host_port', 65535), ('reflexive_port', 65535), ('nat_type', 0xffffffff)):
        number = value.get(name)
        if type(number) is int and 0 <= number <= limit:
            out[name] = number
    return out


def _roster(value):
    if not isinstance(value, list) or len(value) > 40:
        return None
    refs = []
    for row in value:
        ref = row.get('gameplayer_id') if isinstance(row, dict) else None
        if (not isinstance(ref, dict) or set(ref) != {'id', 'serial'}
                or any(type(ref[key]) is not int or not 0 <= ref[key] < 2**63 for key in ref)):
            return {'count': len(value), 'references_valid': False}
        refs.append((ref['id'], ref['serial']))
    raw = json.dumps(refs, separators=(',', ':')).encode('ascii')
    return dict(count=len(refs), nonempty_count=sum(pair != (0, 0) for pair in refs),
                fingerprint=hashlib.sha256(b'efootxi-lan-roster:'+raw).hexdigest()[:16])


def _fields(value):
    if not isinstance(value, dict):
        return {}
    out = {}
    for name in ('result', 'game_sycom', 'error_code', 'errcode', 'failed_reason',
                 'link_type', 'session_use_kind', 'is_check_finished',
                 'is_go_match', 'is_all_squad_enable', 'matching_state',
                 'is_squad_enable', 'entry_side', 'side', 'get_match_result'):
        label = _label(value.get(name))
        if label is not None:
            out[name] = label
    for name in ('connecting_start_time', 'connecting_retry_time', 'failed_reason',
                 'matching_num', 'antenna_min', 'create_session_time', 'background_times'):
        number = value.get(name)
        if type(number) is int and 0 <= number < 2**32:
            out[name] = number
    for name in ('user_id', 'game_id'):
        token = _fingerprint(name, value.get(name))
        if token:
            out[name + '_fingerprint'] = token
    room = value.get('room_id')
    room = room.get('id') if isinstance(room, dict) else room
    room_token = _fingerprint('room', room)
    if room_token:
        out['room_fingerprint'] = room_token
    address = _endpoint(value.get('address_ipv4'))
    if address is not None:
        out['address_ipv4'] = address
    rows = value.get('ntl_address_list')
    if isinstance(rows, list):
        out['ntl_address_list'] = [_fields(row) for row in rows[:2]]
    info = value.get('room_info')
    if isinstance(info, dict):
        out['room_info'] = {key: info[key] for key in ('is_go_match', 'is_all_squad_enable')
                            if info.get(key) in ('YES', 'NO')}
    for side in ('home', 'away'):
        field = 'player_list_'+side
        roster = _roster(value.get(field))
        if roster is not None:
            out[field] = roster
    if isinstance(value.get('lan_squads'), dict):
        out['published_sides'] = [side for side in ('HOME', 'AWAY') if side in value['lan_squads']]
    # Terminal causes were absent from the previous trace, so a match failure
    # could be overwritten by repeated GET_RESULT errors and a later leave.
    terminal = value.get('match_result', value.get('report'))
    if isinstance(terminal, dict):
        summary = {}
        reason = _label(terminal.get('abnormalend_reason'))
        if reason is not None:
            summary['abnormalend_reason'] = reason
        for key in ('is_problem', 'ex_flag', 'pk_flag'):
            if terminal.get(key) in ('YES', 'NO'):
                summary[key] = terminal[key]
        rows = terminal.get('match_stat_side_info_list')
        if isinstance(rows, list) and len(rows) == 2:
            scores = [row.get('score') if isinstance(row, dict) else None for row in rows]
            if all(type(score) is int and 0 <= score <= 1275 for score in scores):
                summary['scores'] = scores
        out['terminal'] = summary
    reports = value.get('reports')
    if isinstance(reports, dict) and len(reports) <= 2:
        out['terminal_reports'] = [_fields({'report': report}).get('terminal', {})
                                   for report in reports.values()]
    return out


def room_state(room):
    """Call while holding the room lock; never retain an alias to live state."""
    match = room.match
    out = {'room_fingerprint': _fingerprint('room', room.number),
           'has_match': match is not None, 'members': []}
    for uid, member in list(room.members.items())[:2]:
        out['members'].append({
            'user_id_fingerprint': _fingerprint('user_id', uid),
            'side': member.get('entry_side'),
            'ready': member.get('is_match_ready'),
            'squad_enable': member.get('is_squad_enable'),
            'address_ipv4': _endpoint(room.addresses.get(uid)),
        })
    if match:
        out['game_id_fingerprint'] = _fingerprint('game_id', match.get('game_id'))
        out['checks'] = {_fingerprint('user_id', uid): _label(code)
                         for uid, code in match['checks'].items()}
        out['published_sides'] = [side for side in ('HOME', 'AWAY') if side in match['squads']]
        out['session_addresses'] = [dict(user_id_fingerprint=_fingerprint('user_id', uid),
                                        address_ipv4=_endpoint(address))
                                    for uid, address in match['addresses'].items()]
    return out


class Trace:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else TRACE_PATH
        self.events, self.last = [], {}
        self.lock = threading.RLock()
        self.started = time.monotonic()

    def record(self, command, request, response=None, *, source, state=None, error=None):
        """Best-effort only. Polling cannot erase the preceding failure evidence."""
        try:
            if command not in COMMANDS or source not in ('room_local', 'room_remote', 'guest', 'gateway'):
                return
            row = dict(command=command, source=source,
                       request=_fields(request), response=_fields(response))
            if state is not None:
                row['room'] = state
            if error is not None:
                row['failure'] = {'type': type(error).__name__}
                # Only domain errors carry a reviewed machine-readable reason.
                if type(error).__name__ in ('LanError', 'LanWireError'):
                    reason = getattr(error, 'reason', '')
                    allowed = (START_FAILURES if command == 'CMD_START_GAME' else
                               RESULT_FAILURES if command in ('CMD_SET_GAME_RESULT', 'CMD_GET_GAME_RESULT',
                                                               'CMD_CHECK_GAME_RESULT') else None)
                    if allowed is None or reason in allowed:
                        row['failure']['reason'] = _label(reason)
            signature = json.dumps(row, sort_keys=True, separators=(',', ':'))
            key = (source, command, row['request'].get('user_id_fingerprint'))
            with self.lock:
                if self.last.get(key) == signature:
                    return
                self.last[key] = signature
                row.update(at_ms=int(time.time() * 1000), elapsed_ms=int((time.monotonic()-self.started)*1000))
                self.events = (self.events + [row])[-MAX_EVENTS:]
                raw = json.dumps(dict(schema=1, events=self.events), separators=(',', ':')).encode('utf-8')
                while len(raw) > MAX_BYTES and len(self.events) > 1:
                    self.events.pop(0)
                    raw = json.dumps(dict(schema=1, events=self.events), separators=(',', ':')).encode('utf-8')
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix('.json.tmp')
                temporary.write_bytes(raw)
                os.replace(temporary, self.path)
        except Exception:
            pass
