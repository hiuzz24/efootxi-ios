"""LAN control state for the existing native Friend Match protocol.

No account writes, identity rewriting, simulation, or fabricated native success.
The production gateway must explicitly opt in; importing this module starts nothing.
"""
from __future__ import annotations

import copy
import ipaddress
import secrets
import threading
import time
from lan_match_wire import NATIVE_PVP_SCORE_MAX

NATIVE_COMMANDS = frozenset({
    'CMD_CREATEJOIN_ROOM', 'CMD_JOIN_ROOM', 'CMD_GET_ROOM_INFO', 'CMD_LEAVE_ROOM',
    'CMD_SET_ROOM_MATCH_READY', 'CMD_UNSET_ROOM_MATCH_READY',
    'CMD_SET_ROOM_USER_SQUAD_ENABLE', 'CMD_SET_ROOM_USER_ENTRY_SIDE',
    'CMD_SET_ROOM_SETTINGS', 'CMD_GET_MATCHING_RESULT', 'CMD_GET_GAME_ID',
    'CMD_GET_GAME_SESSION', 'CMD_SET_GAME_SESSION_CHECK_RES',
    'CMD_GET_GAME_SESSION_CHECK_RES', 'CMD_GET_TURN_SERVER_LIST',
    'CMD_RETURN_ROOM', 'CMD_CANCEL_MATCHING',
})
INTERNAL_COMMANDS = frozenset({'LAN_SNAPSHOT', 'LAN_PUBLISH_SQUAD', 'LAN_GET_SQUADS',
                               'LAN_SUBMIT_RESULT', 'LAN_GET_RESULTS'})
CONNECT_RETRY_SECONDS = 10  # donor candidate interval, not an official default
ENVIRONMENT_FIELD='efootxi_lan_environment'


class LanError(ValueError):
    def __init__(self, reason, result='ERR_NOT_IN_ROOM'):
        super().__init__(reason)
        self.reason, self.result = reason, result


def reply(mid, req, **fields):
    return dict(msgid=mid, rqid=req.get('rqid'), result='NOERR', **fields)


def room_number(req):
    value = req.get('room_id', 0)
    value = value.get('id', 0) if isinstance(value, dict) else value
    if type(value) is not int:
        raise LanError('invalid-room-id')
    return value


def checked_fingerprint(value):
    if value is None:return None
    if (not isinstance(value,str) or len(value)!=64
            or any(c not in '0123456789abcdef'for c in value)):
        raise LanError('invalid-installation-fingerprint')
    return value


def checked_match_settings(settings):
    """Validate known current native values without inventing optional fields."""
    if not isinstance(settings,dict):raise LanError('missing-room-settings')
    env=settings.get('match_env',{})
    if not isinstance(env,dict):raise LanError('invalid-match-environment')
    conditions={'CONDITION_'+v for v in ('TERRIBLE','BAD','NORMAL','GOOD','EXCELLENT','RANDOM')}
    levels={'VERYEASY','EASY','NORMAL','HARD','VERYHARD','HARDEST','LEGEND'}
    for name in ('condition_home','condition_away'):
        if name in env and (type(env[name])is not str or env[name]not in conditions):raise LanError('invalid-'+name)
    if 'cpu_level'in env and (type(env['cpu_level'])is not str or env['cpu_level']not in levels):raise LanError('invalid-cpu-level')
    for name,choices in (('limitTime',('NOSET','SHORT','MIDDLE','LONG')),('regulation',('NORMAL','GOLDENGOAL'))):
        if name in env and (type(env[name])is not str or env[name]not in choices):raise LanError('invalid-'+name)
    for name in ('injury','exTime','pk','exSubstitution','equalization','can_use_mobile_controller'):
        if name in env and env[name]not in ('YES','NO'):raise LanError('invalid-'+name)
    if 'match_time'in env and (type(env['match_time'])is not int or not 5<=env['match_time']<=15):
        raise LanError('invalid-room-match-time')
    for name in ('substitution_times','substitution'):
        if name in env and (type(env[name])is not int or not 0<=env[name]<=6):raise LanError('invalid-'+name)
    if 'ball_type'in env and (type(env['ball_type'])is not int or not 0<=env['ball_type']<2**31):
        raise LanError('invalid-ball-type')
    return copy.deepcopy(settings)


def checked_environment(value):
    fields={'schema','timezone','season','weather','weather_aux'}
    if (not isinstance(value,dict) or set(value)!=fields
            or any(type(value[k])is not int for k in fields) or value['schema']!=1
            or value['timezone']not in (0,1,2) or value['season']not in (0,1,2)
            or (value['weather'],value['weather_aux'])not in ((0,0),(1,2),(2,2))):
        raise LanError('invalid-lan-environment')
    return copy.deepcopy(value)


LEGACY_DIRECT_ROOM_BASE = 75000000


def unicast_ipv4(value, *, loopback=False):
    if not isinstance(value, (str, ipaddress.IPv4Address)):
        return False
    try:
        ip = ipaddress.IPv4Address(value)
        # Zero-net, multicast and reserved space are not peer addresses.
        return 1 <= ip.packed[0] < 224 and (loopback or not ip.is_loopback)
    except ValueError:
        return False


def endpoint(value, *, loopback=False):
    """Preserve actual host/reflexive observations; never invent a duplicate."""
    if not isinstance(value, dict):
        raise LanError('missing-native-endpoint')
    host, port = value.get('host_address'), value.get('host_port')
    if (not unicast_ipv4(host, loopback=loopback)
            or type(port) is not int or not 0 < port < 65536):
        raise LanError('invalid-native-host-endpoint')
    reflexive, reflexive_port = '', 0
    try:
        candidate = ipaddress.IPv4Address(value.get('reflexive_address', ''))
        candidate_port = value.get('reflexive_port')
        if (not any((candidate.is_unspecified, candidate.is_multicast,
                     candidate.is_loopback, candidate.is_reserved))
                and type(candidate_port) is int and 0 < candidate_port < 65536):
            reflexive, reflexive_port = str(candidate), candidate_port
    except (ValueError, TypeError):
        pass
    nat = value.get('nat_type', 0)
    # The native IPv4 DTO carries a NAT flag word, including high bits even
    # for a direct LAN peer. Do not truncate it to a one-byte NAT category.
    if type(nat) is not int or not 0 <= nat <= 0xffffffff:
        raise LanError('invalid-nat-type')
    return dict(host_address=str(host), host_port=port, reflexive_address=reflexive,
                reflexive_port=reflexive_port, nat_type=nat)


def _room_entry_endpoint(value, *, loopback):
    # The control room can exist before the native gameplay socket is open.
    if value is None or (isinstance(value, dict) and
            (value.get('host_address') in ('', '0.0.0.0') or
             type(value.get('host_port')) is int and value['host_port'] == 0)):
        return None
    return endpoint(value, loopback=loopback)


def _profile(uid, value):
    # Native public user_info fields only; account/session credentials never cross LAN.
    allowed = ('user_name', 'user_name_language', 'base_team_id', 'region',
               'avatar', 'avatar_id', 'badge_id', 'name_plate_id', 'team_name')
    out = {k: copy.deepcopy(value[k]) for k in allowed if k in value}
    out.update(user_id=uid)
    out.setdefault('user_name', 'LAN Player')
    return out


class Room:
    def __init__(self, *, clock=time.monotonic, loopback=False, idle_seconds=120,
                 match_seconds=7200, diagnostics=None):
        self.clock, self.loopback = clock, loopback
        self.diagnostics = diagnostics
        self.idle_seconds, self.match_seconds = idle_seconds, match_seconds
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        self.number = self.owner = self.created = 0
        self.members, self.tokens, self.addresses, self.seen = {}, {}, {}, {}
        self.control_addresses = {}
        self.fingerprints={}
        self.core, self.settings, self.match = {}, {}, None
        self.environment,self.environment_revision=None,0

    def _cancel(self):
        self.match = None
        for member in self.members.values():
            member['is_match_ready'] = 'NO'

    def _expire(self):
        now = self.clock()
        if self.match and now - self.match['started'] < self.match_seconds:
            return
        if self.owner and now - self.seen[self.owner] > self.idle_seconds:
            self.reset()
            return
        for uid in list(self.members):
            if now - self.seen[uid] > self.idle_seconds:
                for values in (self.members, self.tokens, self.addresses, self.seen, self.fingerprints,
                               self.control_addresses):
                    values.pop(uid, None)
                self._cancel()
        if self.match and now - self.match['started'] >= self.match_seconds:
            self._cancel()

    def _configuration(self, core, settings):
        if not isinstance(core, dict) or not isinstance(settings, dict):
            raise LanError('missing-room-settings')
        # PRESET needs a different roster contract; this candidate supports owned squads.
        if (core.get('kind') != 'SINGLE' or core.get('mode') != 'CUSTOM' or
                core.get('entry_restriction') != 'NONE' or type(core.get('capacity'))is not int or core.get('capacity') != 2 or
                type(core.get('observer_capacity',0))is not int or core.get('observer_capacity', 0) != 0):
            raise LanError('unsupported-room-mode-or-password')
        core = copy.deepcopy(core)
        core.pop('password', None)
        return core, checked_match_settings(settings)

    def _member(self, uid, profile, side):
        # SINGLE/CUSTOM/NONE is an unrestricted owned-squad room. The shipped
        # client checks its squad locally, then sends MATCH_READY directly;
        # it does not send USER_SQUAD_ENABLE on this path (phone trace 2026-11-09).
        # A separate explicit disable still blocks readiness. P2P checks remain
        # mandatory before any squad exchange or START_GAME reply.
        return dict(user_info=_profile(uid, profile), is_match_ready='NO', is_guest='NO',
                    entry_side=side, is_entry_side_leader='YES', is_squad_enable='YES',
                    comment_id=0, event_account_type='GAME_PLAYER',
                    strike_arena_selected_info=[], is_enable_cross_platform='NO')

    def _start_if_ready(self):
        if self.match or len(self.members) != 2:
            return
        if not all(m['is_match_ready'] == 'YES' and m['is_squad_enable'] == 'YES'
                   and uid in self.addresses for uid, m in self.members.items()):
            return
        members = []
        for order, (uid, member) in enumerate(self.members.items()):
            members.append(dict(user_id=uid, side=member['entry_side'],
                user_info=copy.deepcopy(member['user_info']), matching_order=order,
                is_owner='YES' if uid == self.owner else 'NO',
                team_name=member['user_info']['user_name'], base_team_id=0,
                team_power=0, manner=0, retry_num=0, division=0, rank=0,
                control_style='NORMAL', rating=0,
                address_ipv4=copy.deepcopy(self.addresses[uid]),
                address_ipv6=dict(host_address='::', host_port=0,
                                  reflexive_address='::', reflexive_port=0, nat_type=0)))
        self.match = dict(game_id=secrets.randbelow(2**52 - 1) + 1,
                          started=self.clock(), members=members, checks={},
                          addresses=copy.deepcopy(self.addresses), squads={}, reports={}, returned=set(),
                          settings=copy.deepcopy(self.settings),environment=self._environment_view())

    def _environment_view(self):
        return (dict(self.environment,revision=self.environment_revision)
                if self.environment is not None else None)

    def _snapshot(self):
        if not self.match:
            raise LanError('no-active-match')
        return dict(game_id=self.match['game_id'], members=copy.deepcopy(self.match['members']),
                    settings=copy.deepcopy(self.match['settings']),checks=copy.deepcopy(self.match['checks']),
                    environment=copy.deepcopy(self.match['environment']))

    def info(self):
        info=dict(room_id={'id': self.number}, room_create_time=self.created,
            owner_info=copy.deepcopy(self.members[self.owner]['user_info']),
            room_core_settings=copy.deepcopy(self.core), room_match_settings=copy.deepcopy(self.settings),
            num_users=len(self.members), user_list={'room_users': copy.deepcopy(list(self.members.values()))},
            force_proceed_time=0, is_go_match='YES' if self.match else 'NO',
            go_match_users=[dict(user_id=m['user_id'], side=m['side'], is_side_leader='YES')
                            for m in self.match['members']] if self.match else [],
            gamephase='ENTRY', is_all_squad_enable='YES' if len(self.members) == 2 and
                all(m['is_squad_enable'] == 'YES' for m in self.members.values()) else 'NO',
            kicked_users=[], platform_session_id_info={'ps_session_id': '', 'xb_session_id': ''},
            expire_time=self.created + 7200, coop_room_end_time=0)
        if self.environment is not None:info[ENVIRONMENT_FIELD]=self._environment_view()
        return info

    def handle(self, mid, req, profile=None, token=None, remote=False, *,
               installation_fingerprint=None, remote_address=None):
        if self.diagnostics is None:
            return self._handle(mid, req, profile, token, remote,
                                installation_fingerprint=installation_fingerprint, remote_address=remote_address)
        response, error = None, None
        with self.lock:
            try:
                response = self._handle(mid, req, profile, token, remote,
                                        installation_fingerprint=installation_fingerprint, remote_address=remote_address)
                return response
            except Exception as caught:
                error = caught
                raise
            finally:
                try:
                    from lan_diagnostics import room_state
                    self.diagnostics.record(mid, req, response,
                        source='room_remote' if remote else 'room_local',
                        state=room_state(self), error=error)
                except Exception:
                    pass

    def _handle(self, mid, req, profile, token, remote, *, installation_fingerprint, remote_address):
        if mid not in NATIVE_COMMANDS | INTERNAL_COMMANDS or not isinstance(req, dict):
            raise LanError('unsupported-command')
        with self.lock:
            fingerprint=checked_fingerprint(installation_fingerprint)
            self._expire()
            uid = req.get('user_id')
            if type(uid) is not int or not 0 < uid < 2**31:
                raise LanError('invalid-native-user-id')
            if mid == 'CMD_CREATEJOIN_ROOM':
                if not remote and self.number and uid == self.owner:
                    self.seen[uid] = self.clock()
                    return reply(mid, req, room_id={'id': self.number})
                if remote or self.number:
                    raise LanError('room-already-active')
                core, settings = self._configuration(req.get('core_settings'), req.get('match_settings'))
                # Project LAN default: synchronize both peers even when the
                # host has not opened the environment settings page yet.
                environment=checked_environment(req.get(ENVIRONMENT_FIELD,
                    dict(schema=1,timezone=0,season=0,weather=0,weather_aux=0)))
                address = _room_entry_endpoint(req.get('address_ipv4'), loopback=self.loopback)
                self.number = secrets.randbelow(LEGACY_DIRECT_ROOM_BASE - 10000000) + 10000000
                self.owner, self.created = uid, int(time.time())
                self.core, self.settings = core, settings
                self.environment,self.environment_revision=environment,1
                self.members[uid] = self._member(uid, profile or {}, 'HOME')
                self.tokens[uid] = secrets.token_urlsafe(24)
                self.fingerprints[uid]=fingerprint
                if address is not None:
                    self.addresses[uid] = address
                self.seen[uid] = self.clock()
                return reply(mid, req, room_id={'id': self.number})
            if not self.number or room_number(req) != self.number:
                raise LanError('room-not-found', 'ERR_ROOM_NOT_FOUND')
            if self.control_addresses and remote:
                if not unicast_ipv4(remote_address) or remote_address == self.control_addresses[self.owner]:
                    raise LanError('invalid-routed-room-peer')
                if uid in self.control_addresses and self.control_addresses[uid] != remote_address:
                    raise LanError('routed-room-peer-changed')
            if self.fingerprints.get(self.owner)is not None:
                if fingerprint is None:raise LanError('installation-identity-required')
                known=self.fingerprints.get(uid)
                authorized=(uid in self.members and (not remote or token and
                    secrets.compare_digest(token,self.tokens[uid])))
                if uid in self.members and known!=fingerprint:
                    raise LanError('native-user-id-collision')
                if mid in ('CMD_JOIN_ROOM','CMD_GET_ROOM_INFO')and not authorized:
                    if fingerprint in self.fingerprints.values():
                        raise LanError('installation-identity-collision')
                elif known is not None and known!=fingerprint:
                    raise LanError('room-installation-identity-mismatch')
            if mid == 'CMD_JOIN_ROOM':
                if req.get('mode') != self.core['mode']:
                    raise LanError('room-mode-mismatch')
                if uid in self.members and token and secrets.compare_digest(token, self.tokens[uid]):
                    self.seen[uid] = self.clock()
                    return reply(mid, req)
                if uid in self.members or len(self.members) != 1 or self.match:
                    raise LanError('distinct-native-identity-required-or-room-full')
                if self.control_addresses and not remote:
                    raise LanError('invalid-routed-room-peer')
                address = _room_entry_endpoint(req.get('address_ipv4'), loopback=self.loopback)
                self.members[uid] = self._member(uid, profile or {}, 'AWAY')
                self.tokens[uid] = secrets.token_urlsafe(24)
                self.fingerprints[uid]=fingerprint
                if self.control_addresses:
                    self.control_addresses[uid] = remote_address
                if address is not None:
                    self.addresses[uid] = address
            elif mid == 'CMD_GET_ROOM_INFO' and uid not in self.members:
                if req.get('mode') != self.core['mode']:
                    raise LanError('room-mode-mismatch')
                return reply(mid, req, room_info=self.info())
            elif uid not in self.members or remote and not secrets.compare_digest(token or '', self.tokens[uid]):
                raise LanError('member-not-authorized')
            scoped = INTERNAL_COMMANDS | {'CMD_GET_GAME_SESSION', 'CMD_GET_TURN_SERVER_LIST', 'CMD_SET_GAME_SESSION_CHECK_RES',
                'CMD_GET_GAME_SESSION_CHECK_RES', 'CMD_RETURN_ROOM', 'CMD_CANCEL_MATCHING',
                'CMD_LEAVE_ROOM', 'CMD_SET_ROOM_MATCH_READY', 'CMD_UNSET_ROOM_MATCH_READY',
                'CMD_SET_ROOM_USER_SQUAD_ENABLE', 'CMD_SET_ROOM_USER_ENTRY_SIDE',
                'CMD_SET_ROOM_SETTINGS'}
            if mid in scoped and 'game_id' in req and (
                    type(req['game_id']) is not int or not self.match or req['game_id'] != self.match['game_id']):
                raise LanError('stale-game-id')
            self.seen[uid] = self.clock()
            if 'address_ipv4' in req and mid != 'CMD_JOIN_ROOM':
                self.addresses[uid] = endpoint(req['address_ipv4'], loopback=self.loopback)
            if mid == 'CMD_GET_ROOM_INFO':
                return reply(mid, req, room_info=self.info())
            if mid == 'CMD_LEAVE_ROOM':
                self._cancel()
                if uid == self.owner:
                    self.reset()
                else:
                    for values in (self.members, self.tokens, self.addresses, self.seen, self.fingerprints,
                                   self.control_addresses):
                        values.pop(uid, None)
            elif mid == 'CMD_SET_ROOM_MATCH_READY':
                if uid not in self.addresses:
                    raise LanError('missing-native-endpoint')
                self.members[uid]['is_match_ready'] = 'YES'
                self._start_if_ready()
            elif mid in {'CMD_UNSET_ROOM_MATCH_READY', 'CMD_CANCEL_MATCHING'}:
                self._cancel()
            elif mid == 'CMD_SET_ROOM_USER_SQUAD_ENABLE':
                value = req.get('is_squad_enable')
                if value not in ('YES', 'NO'):
                    raise LanError('invalid-squad-enable')
                self.members[uid]['is_squad_enable'] = value
                if value == 'NO':
                    self._cancel()
                else:
                    self._start_if_ready()
            elif mid == 'CMD_SET_ROOM_USER_ENTRY_SIDE':
                if req.get('entry_side') != self.members[uid]['entry_side']:
                    raise LanError('fixed-home-away-only')
            elif mid == 'CMD_SET_ROOM_SETTINGS':
                if uid != self.owner:
                    raise LanError('owner-required')
                core, settings = self._configuration(req.get('room_core_settings'), req.get('room_match_settings'))
                environment=(checked_environment(req[ENVIRONMENT_FIELD])
                             if ENVIRONMENT_FIELD in req else self.environment)
                if (core,settings,environment)==(self.core,self.settings,self.environment):return reply(mid,req)
                if self.match and self.match['squads']:
                    raise LanError('settings-locked-during-match')
                if environment!=self.environment:
                    if self.environment_revision>=2**31-1:raise LanError('environment-revision-exhausted')
                    self.environment_revision+=1
                self.environment=copy.deepcopy(environment)
                self._cancel()
                self.core, self.settings = core, settings
            elif mid == 'CMD_GET_MATCHING_RESULT':
                members = copy.deepcopy(self.match['members']) if self.match else []
                if self.control_addresses:
                    for member in members:
                        self._route_peer_address(member['address_ipv4'], member['user_id'], uid)
                return reply(mid, req, matching_state='FINISH' if self.match else 'SEARCHING',
                             member=members)
            elif mid == 'CMD_RETURN_ROOM':
                self.members[uid]['is_match_ready'] = 'NO'
                if self.match:
                    self.match['returned'].add(uid)
                    if self.match['returned'] == set(self.members):
                        self._cancel()
            elif mid not in {'CMD_JOIN_ROOM'}:
                return self._match_command(mid, req, uid)
            return reply(mid, req)

    def _route_peer_address(self, address, peer, viewer):
        observed = self.control_addresses.get(peer)
        if peer != viewer and observed is not None and observed != address['host_address']:
            # Keep the native socket port. The host IP comes from the same TCP
            # path that admitted this member.
            address.update(host_address=observed, reflexive_address='', reflexive_port=0)
        return address

    def _match_command(self, mid, req, uid):
        snap = self._snapshot()
        if mid == 'CMD_GET_GAME_ID':
            return reply(mid, req, game_id=snap['game_id'])
        if mid == 'CMD_GET_TURN_SERVER_LIST':
            # Reviewed LAN-MATCH-010 replies acknowledge this optional task
            # without providing a relay. Native P2P still reports its own check.
            return reply(mid, req)
        if mid == 'CMD_GET_GAME_SESSION':
            addresses = [dict(user_id=m['user_id'], xuid='',
                address_ipv4=self._route_peer_address(copy.deepcopy(self.match['addresses'][m['user_id']]),
                                                      m['user_id'], uid),
                address_ipv6=dict(host_address='::', host_port=0, reflexive_address='::',
                                  reflexive_port=0, nat_type=0)) for m in snap['members']]
            return reply(mid, req, game_sycom='P2P',
                gamerelay=dict(name='', region='', ip_addr='', port=0),
                ntl_address_list=addresses, ping=0, connecting_start_time=0,
                connecting_retry_time=CONNECT_RETRY_SECONDS)
        if mid == 'CMD_SET_GAME_SESSION_CHECK_RES':
            code = req.get('error_code')
            if not isinstance(code, str) or not 0 < len(code) <= 128 or req.get('game_sycom') != 'P2P':
                raise LanError('invalid-native-session-report')
            prior = self.match['checks'].get(uid)
            if prior is not None and prior != code:
                raise LanError('native-session-report-changed')
            self.match['checks'][uid] = code
            return reply(mid, req)
        if mid == 'CMD_GET_GAME_SESSION_CHECK_RES':
            codes = self.match['checks']
            complete = set(codes) == set(self.members)
            # A failed handshake remains a room-level result even when the
            # other client reported success. Both must be able to return.
            reported = next((code for code in codes.values() if code != 'NOERR'),
                            'NOERR' if codes else '')
            return reply(mid, req, is_check_finished='YES' if complete else 'NO',
                         error_code=reported)
        if req.get('game_id') != snap['game_id']:
            raise LanError('stale-game-id')
        if mid == 'LAN_SNAPSHOT':
            return reply(mid, req, **snap)
        if set(snap['checks']) != set(self.members) or set(snap['checks'].values()) != {'NOERR'}:
            raise LanError('native-handshake-not-successful')
        if mid == 'LAN_PUBLISH_SQUAD':
            payload = req.get('payload')
            if not isinstance(payload, dict) or not isinstance(payload.get('squad'), dict):
                raise LanError('invalid-squad-snapshot')
            players = payload['squad'].get('player_list')
            if not isinstance(players, list) or not 11 <= len(players) <= 32:
                raise LanError('invalid-squad-player-count')
            side = self.members[uid]['entry_side']
            previous = self.match['squads'].get(side)
            if previous is not None and previous != payload:
                raise LanError('squad-snapshot-changed')
            self.match['squads'][side] = copy.deepcopy(payload)
        if mid in ('LAN_PUBLISH_SQUAD', 'LAN_GET_SQUADS'):
            return reply(mid, req, lan_squads=copy.deepcopy(self.match['squads']))
        if mid == 'LAN_SUBMIT_RESULT':
            report = req.get('report')
            if not isinstance(report, dict) or report.get('game_id') != snap['game_id']:
                raise LanError('invalid-result-report')
            allowed = {'game_id', 'abnormalend_reason', 'is_problem', 'ex_flag', 'pk_flag', 'match_stat_side_info_list'}
            if set(report) != allowed:
                raise LanError('unexpected-result-fields')
            rows = report.get('match_stat_side_info_list')
            if (not isinstance(rows, list) or len(rows) != 2 or
                    any(not isinstance(row, dict) or set(row) != {'score'} or
                        type(row['score']) is not int or not 0 <= row['score'] <= NATIVE_PVP_SCORE_MAX for row in rows) or
                    not isinstance(report.get('abnormalend_reason'), str) or
                    not 0 < len(report['abnormalend_reason']) <= 80 or
                    any(report.get(k) not in ('YES', 'NO') for k in ('is_problem', 'ex_flag', 'pk_flag'))):
                raise LanError('invalid-minimal-result')
            prior = self.match['reports'].get(uid)
            if prior is not None and prior != report:
                raise LanError('result-report-changed')
            self.match['reports'][uid] = copy.deepcopy(report)
        if mid in ('LAN_SUBMIT_RESULT', 'LAN_GET_RESULTS'):
            return reply(mid, req, reports=copy.deepcopy(self.match['reports']), **snap)
        raise LanError('unsupported-match-command')
