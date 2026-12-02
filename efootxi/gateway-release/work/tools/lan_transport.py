"""Bounded LAN rendezvous transport; gameplay UDP remains in libUE4.

Socket creation is explicit. No module-level listener or gateway monkeypatch.
"""
from __future__ import annotations

import copy
import ipaddress
import json
import os
import secrets
import select
import socket
import socketserver
import threading
import time
from contextlib import ExitStack

from lan_session import (
    ENVIRONMENT_FIELD, INTERNAL_COMMANDS, LEGACY_DIRECT_ROOM_BASE, NATIVE_COMMANDS,
    LanError, Room, _profile, checked_fingerprint, room_number, unicast_ipv4,
)
from lan_identity import AndroidUnavailable, IdentityError, android_application_context

PROTOCOL = 'efootxi-lan-control/2'
TCP_PORT, DISCOVERY_PORT = 38085, 38086
DISCOVERY_RETRY_SECONDS = .35
DISCOVERY_TIMEOUT_SECONDS = 1.5
MAX_BODY = 512 * 1024

# Older builds encode some host addresses in the eight-digit room number.
# Other room numbers are discovered over the local network.
ROOM_HINT_BASE = 80000000
ROOM_NETWORKS = tuple(ipaddress.IPv4Network(value) for value in
                      ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
LEGACY_CGNAT_NETWORK = ipaddress.IPv4Network('100.64.0.0/10')


def room_address_number(address):
    try:
        ip = ipaddress.IPv4Address(address)
    except (ValueError, TypeError):
        return None
    if ip in LEGACY_CGNAT_NETWORK:
        return LEGACY_DIRECT_ROOM_BASE + int(ip) - int(LEGACY_CGNAT_NETWORK.network_address)
    base = ROOM_HINT_BASE
    for network in ROOM_NETWORKS:
        if ip in network:
            return base + int(ip) - int(network.network_address)
        base += network.num_addresses
    return None


def room_address_hint(number):
    if type(number) is not int:
        return None
    if LEGACY_DIRECT_ROOM_BASE <= number < LEGACY_DIRECT_ROOM_BASE + LEGACY_CGNAT_NETWORK.num_addresses:
        return str(LEGACY_CGNAT_NETWORK[number - LEGACY_DIRECT_ROOM_BASE])
    offset = number - ROOM_HINT_BASE
    for network in ROOM_NETWORKS:
        if 0 <= offset < network.num_addresses:
            return str(network.network_address + offset)
        offset -= network.num_addresses
    return None


def _wire(req):
    # Native account tokens are meaningful only to the local gateway.
    allowed = {'user_id', 'rqid', 'room_id', 'mode', 'core_settings', 'match_settings',
               'room_core_settings', 'room_match_settings', 'address_ipv4', 'entry_side',
               'is_squad_enable', 'game_id', 'game_sycom', 'error_code', 'payload', 'report',ENVIRONMENT_FIELD}
    if req.get('game_sycom') == 'P2P' and 'error_code' in req:
        # Native check metadata (serializer 0x77a2a38), needed when only the
        # host phone can be connected for diagnosis. Never forward credentials.
        allowed.update(('failed_reason', 'link_type', 'matching_num', 'antenna_min',
                        'create_session_time', 'background_times'))
    return {key: copy.deepcopy(value) for key, value in req.items() if key in allowed}


def _encode(value):
    raw = json.dumps(value, separators=(',', ':'), allow_nan=False).encode('utf-8') + b'\n'
    if len(raw) > MAX_BODY:
        raise LanError('control-message-too-large')
    return raw


def _read(stream):
    raw = stream.readline(MAX_BODY + 1)
    if not raw.endswith(b'\n') or len(raw) > MAX_BODY:
        raise LanError('invalid-control-frame')
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise LanError('invalid-control-message')
    return value


def _bind_control_network(sock, route):
    """Android per-socket binding; never change the process default network."""
    if route is None:
        return None
    try:
        from java import jclass
        _bind_android_network(sock, route[0], jclass('android.os.ParcelFileDescriptor'))
        return route
    except Exception:
        raise LanError('android-network-binding-unavailable', 'ERR_ROOM_NOT_FOUND') from None


def _ipv4_interfaces(links):
    interfaces = []
    if links is not None:
        addresses = links.getLinkAddresses()
        for index in range(addresses.size()):
            address = addresses.get(index)
            text = str(address.getAddress().getHostAddress())
            if unicast_ipv4(text):
                interfaces.append(ipaddress.IPv4Interface(f'{text}/{address.getPrefixLength()}'))
    return interfaces


def _network_ipv4_route(manager, network):
    if network is not None and (interfaces := _ipv4_interfaces(manager.getLinkProperties(network))):
        return network, interfaces
    return None


def _android_routes(app):
    manager = app.getSystemService('connectivity')
    active_network = manager.getActiveNetwork()
    active = _network_ipv4_route(manager, active_network)
    attached = []
    for network in manager.getAllNetworks():
        caps = manager.getNetworkCapabilities(network)
        # Wi-Fi, Ethernet or an additional VPN visible to this app.
        if caps is None or not any(caps.hasTransport(kind) for kind in (1, 3, 4)):
            continue
        route = active if network == active_network else _network_ipv4_route(manager, network)
        if route is not None:
            attached.append(route)
    return manager, active, attached


def _control_routes():
    try:
        app = android_application_context()
    except AndroidUnavailable:
        return None, None, []
    except IdentityError:
        raise LanError('android-application-unavailable', 'ERR_ROOM_NOT_FOUND') from None
    return _android_routes(app)


def _broadcasts(route):
    return [str(interface.network.broadcast_address) for interface in route[1]
            if interface.network.prefixlen < 31] if route else []


def _all_routes(active, attached):
    return ([active] if active is not None else []) + [route for route in attached if route != active]


def _matching_route_prefix(manager, network, peer):
    props = manager.getLinkProperties(network)
    if props is None:
        return -1
    routes = props.getRoutes()
    best = -1
    for index in range(routes.size()):
        destination = routes.get(index).getDestination()
        address = str(destination.getAddress().getHostAddress())
        if ':' not in address:
            prefix = destination.getPrefixLength()
            if peer in ipaddress.IPv4Network(f'{address}/{prefix}', strict=False):
                best = max(best, prefix)
    return best


def _android_peer_route(app, address):
    """Use the most specific local route, preferring the active route on ties."""
    manager, active, attached = _android_routes(app)
    routes = _all_routes(active, attached)
    if not routes:
        raise LanError('ipv4-route-unavailable', 'ERR_ROOM_NOT_FOUND')
    if len(routes) == 1:
        return routes[0]
    peer = ipaddress.IPv4Address(address)

    def prefix(route):
        network, interfaces = route
        attached_prefix = max((interface.network.prefixlen for interface in interfaces
                               if peer in interface.network), default=-1)
        return max(attached_prefix, _matching_route_prefix(manager, network, peer))

    return max(routes, key=prefix)


def _bind_android_network(sock, network, parcel_file_descriptor):
    duplicate, descriptor = os.dup(sock.fileno()), None
    try:
        descriptor = parcel_file_descriptor.adoptFd(duplicate)
        duplicate = None
        network.bindSocket(descriptor.getFileDescriptor())
    finally:
        if descriptor is not None:
            descriptor.close()
        elif duplicate is not None:
            os.close(duplicate)


def _ios_wifi_addresses():
    try:
        from java import jclass  # noqa: F401
        return []
    except ImportError:
        pass
    try:
        import efootxi_lan_ios
        return [a for a in efootxi_lan_ios.wifi_addresses() if unicast_ipv4(a)]
    except Exception:
        return []


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 4


class _Host:
    def __init__(self, room, address, transport, route):
        self.room, self.transport = room, transport
        self.stopped = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        owner = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                if not owner.slots.acquire(blocking=False):
                    return
                try:
                    peer_address = self.client_address[0]
                    self.connection.settimeout(3)
                    message = _read(self.rfile)
                    if message.get('protocol') != PROTOCOL:
                        return
                    if message.get('command') == 'LAN_DISCOVER':
                        with room.lock:
                            room._expire()
                            if not room.number or message.get('room') != room.number:
                                return
                            self.wfile.write(_encode(dict(protocol=PROTOCOL, room=room.number,
                                nonce=message.get('nonce'), port=owner.endpoint[1])))
                        return
                    mid, req = message.get('command'), message.get('request')
                    if mid not in (NATIVE_COMMANDS | INTERNAL_COMMANDS) - {'CMD_CREATEJOIN_ROOM'}:
                        return
                    try:
                        with room.lock:
                            response = room.handle(mid, req, message.get('profile'), message.get('token'), remote=True,
                                installation_fingerprint=message.get('installation_fingerprint'), remote_address=peer_address)
                            token = None
                            if mid == 'CMD_JOIN_ROOM':
                                token = room.tokens[req['user_id']]
                            answer = dict(response=response, token=token)
                            if mid == 'CMD_GET_GAME_SESSION' and room.match:
                                # Private transport metadata, captured under the
                                # same lock as these endpoints. The native
                                # serializer sends room_id, not game_id.
                                answer['lan_scope'] = dict(room=room.number,game_id=room.match['game_id'])
                    except LanError as error:
                        answer = dict(error=error.reason, result=error.result)
                    self.wfile.write(_encode(answer))
                except (OSError, ValueError, KeyError, TypeError):
                    return
                finally:
                    owner.slots.release()

        self.server = _Server((address, transport.tcp_port), Handler, bind_and_activate=False)
        self.discovery = None
        try:
            self.route = transport.bind_control(self.server.socket, route)
            self.server.server_bind()
            self.server.server_activate()
            self.discovery = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            transport.bind_control(self.discovery, self.route)
            self.discovery.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.discovery.bind((address if transport.loopback else '', transport.discovery_port))
            self.discovery.settimeout(0.2)
        except Exception:
            self.server.server_close()
            if self.discovery is not None:
                self.discovery.close()
            raise
        self.endpoint = self.server.server_address
        hint = room_address_number(self.endpoint[0])
        with room.lock:
            if hint is not None:
                room.number = hint
            if not transport.loopback:
                room.control_addresses[room.owner] = address
        self.discovery_port = self.discovery.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .05}, daemon=True).start()
        threading.Thread(target=self._discover, daemon=True).start()

    def _discover(self):
        while not self.stopped.is_set():
            try:
                raw, peer = self.discovery.recvfrom(1024)
                query = json.loads(raw)
                if not isinstance(query, dict):
                    continue
                with self.room.lock:
                    self.room._expire()
                    if (query.get('protocol') != PROTOCOL or not self.room.number or
                            query.get('room') != self.room.number):
                        continue
                    response = dict(protocol=PROTOCOL, room=self.room.number,
                                    nonce=query.get('nonce'), port=self.endpoint[1])
                self.discovery.sendto(_encode(response), peer)
            except (OSError, ValueError, TypeError):
                continue

    def close(self):
        self.stopped.set()
        self.discovery.close()
        self.server.shutdown()
        self.server.server_close()


class SocketTransport:
    def __init__(self, *, tcp_port=TCP_PORT, discovery_port=DISCOVERY_PORT,
                 loopback=False, targets=None, binder=None):
        self.tcp_port, self.discovery_port = tcp_port, discovery_port
        self.loopback, self.targets, self.bind = loopback, targets, binder
        self._discovered_route = None

    def bind_control(self, sock, route=None):
        if self.bind is not None:
            self.bind(sock)
            return None
        return _bind_control_network(sock, route)

    def host(self, room, address):
        route = None
        manager, active, attached = _control_routes()
        if manager is not None:
            lan = next((candidate for candidate in attached if _broadcasts(candidate)), None)
            caps = manager.getNetworkCapabilities(active[0]) if active else None
            if caps is not None and caps.hasTransport(4):
                # A tunnel can host on its own LAN, or use an existing direct room hint.
                if _broadcasts(active) or any(room_address_number(interface.ip) is not None
                                              for interface in active[1]):
                    lan = active
            route = lan or active or next(iter(attached), None)
            if route is None:
                raise LanError('ipv4-route-unavailable', 'ERR_ROOM_NOT_FOUND')
            _, interfaces = route
            addresses = [str(interface.ip) for interface in interfaces]
            if address not in addresses:
                address = addresses[0]
        if manager is None and not self.loopback:
            # iOS (x35): no ConnectivityManager. Host on the Wi-Fi (en0) IPv4 address so the
            # room number carries a direct-connect hint (iOS needs an entitlement for broadcast).
            wifi = _ios_wifi_addresses()
            if wifi and address not in wifi:
                address = wifi[0]
        if not unicast_ipv4(address, loopback=self.loopback):
            raise LanError('ipv4-interface-required')
        return _Host(room, address, self, route)

    def _bind_peer(self, sock, address):
        if self.bind is not None:
            return self.bind_control(sock)
        try:
            route = _android_peer_route(android_application_context(), address)
        except AndroidUnavailable:
            return None
        except IdentityError:
            raise LanError('android-application-unavailable', 'ERR_ROOM_NOT_FOUND') from None
        return self.bind_control(sock, route)

    def discover(self, number):
        nonce = secrets.token_hex(16)
        address = room_address_hint(number)
        if address is not None:
            # Existing encoded room numbers still work on networks without broadcast.
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as direct:
                    route = self._bind_peer(direct, address)
                    direct.settimeout(.75)
                    direct.connect((address, self.tcp_port))
                    direct.sendall(_encode(dict(protocol=PROTOCOL, command='LAN_DISCOVER',
                                                room=number, nonce=nonce)))
                    with direct.makefile('rb') as stream:
                        answer = _read(stream)
                    if (answer.get('protocol') == PROTOCOL and answer.get('room') == number
                            and answer.get('nonce') == nonce and answer.get('port') == self.tcp_port):
                        endpoint = address, self.tcp_port
                        self._discovered_route = endpoint, route
                        return endpoint
            except (OSError, ValueError):
                pass
        return self._discover_local(number, nonce)

    def _discover_local(self, number, nonce):
        query = _encode(dict(protocol=PROTOCOL, room=number, nonce=nonce))
        routes = [None]
        if self.bind is None:
            manager, active, attached = _control_routes()
            if manager is not None:
                routes = _all_routes(active, attached)
        with ExitStack() as stack:
            endpoints = {}
            for route in routes:
                try:
                    sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                    if self.bind is None:
                        self.bind_control(sock, route)
                        broadcasts = _broadcasts(route)
                    else:
                        broadcasts = self.bind(sock) or []
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.setblocking(False)
                except (OSError, LanError):
                    continue
                targets = self.targets or list(dict.fromkeys([*broadcasts, '255.255.255.255']))
                endpoints[sock] = route, targets
            if not endpoints:
                raise LanError('ipv4-route-unavailable', 'ERR_ROOM_NOT_FOUND')
            deadline = time.monotonic() + DISCOVERY_TIMEOUT_SECONDS
            next_send = 0.0
            sent = False
            while time.monotonic() < deadline:
                now = time.monotonic()
                if now >= next_send:
                    for sock, (_, targets) in endpoints.items():
                        for address in targets:
                            try:
                                sock.sendto(query, (address, self.discovery_port))
                                sent = True
                            except OSError:
                                continue
                    if not sent:
                        raise LanError('lan-discovery-send-failed', 'ERR_ROOM_NOT_FOUND')
                    next_send = now + DISCOVERY_RETRY_SECONDS
                ready, _, _ = select.select(list(endpoints), [], [], max(0, min(deadline, next_send) - now))
                for sock in ready:
                    try:
                        raw, peer = sock.recvfrom(1024)
                        answer = json.loads(raw)
                        if not isinstance(answer, dict):
                            continue
                        port = answer.get('port')
                        if (answer.get('protocol') == PROTOCOL and answer.get('nonce') == nonce and
                                answer.get('room') == number and type(port) is int and 0 < port < 65536):
                            endpoint = peer[0], port
                            self._discovered_route = endpoint, endpoints[sock][0]
                            return endpoint
                    except (OSError, ValueError, TypeError):
                        continue
        raise LanError('lan-discovery-timeout', 'ERR_ROOM_NOT_FOUND')

    def call(self, endpoint, mid, req, profile=None, token=None,*,installation_fingerprint=None):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            discovered = self._discovered_route
            if discovered and endpoint == discovered[0] and discovered[1] is not None:
                route = self.bind_control(sock, discovered[1])
            else:
                route = self._bind_peer(sock, endpoint[0])
            sock.settimeout(3)
            sock.connect(endpoint)
            if route:
                network, interfaces = route
                local = sock.getsockname()[0]
                route = network, [interface for interface in interfaces if str(interface.ip) == local]
            sock.sendall(_encode(dict(protocol=PROTOCOL, command=mid, request=_wire(req),
                profile=_profile(req['user_id'], profile or {}), token=token,
                installation_fingerprint=checked_fingerprint(installation_fingerprint))))
            with sock.makefile('rb') as stream:
                result = _read(stream)
        if 'error' in result:
            raise LanError(result['error'], result.get('result', 'ERR_NOT_IN_ROOM'))
        if not isinstance(result.get('response'), dict):
            raise LanError('invalid-control-response')
        for key in ('_lan_private_scope', '_lan_local_route', '_lan_local_wifi_route'):
            result['response'].pop(key, None)
        if mid == 'CMD_GET_GAME_SESSION' and 'lan_scope' in result:
            scope = result['lan_scope']
            if (not isinstance(scope,dict) or set(scope) != {'room','game_id'}
                    or scope.get('room') != room_number(req) or type(scope.get('game_id')) is not int
                    or not 0 < scope['game_id'] < 2**63):
                raise LanError('invalid-private-session-scope')
            result['response']['_lan_private_scope'] = scope
            if route:
                result['response']['_lan_local_route'] = route
        for name in ('checks', 'reports'):
            values = result['response'].get(name)
            if isinstance(values, dict):
                result['response'][name] = {int(uid): value for uid, value in values.items()}
        return result['response'], result.get('token')


class Adapter:
    def __init__(self, user_id, *, transport=None,installation_fingerprint=None,diagnostics=None):
        if type(user_id) is not int or not 0 < user_id < 2**31:
            raise LanError('invalid-native-user-id')
        self.user_id, self.transport = user_id, transport or SocketTransport()
        self.installation_fingerprint=checked_fingerprint(installation_fingerprint)
        self.diagnostics = diagnostics
        self.room = Room(loopback=self.transport.loopback, diagnostics=diagnostics)
        self.host = self.endpoint = self.token = None
        self.remote_number, self._game_id = 0, None
        self.session_route = None
        self._previous_guest_seat = None

    @property
    def active(self):
        return bool(self.host and self.room.number or self.remote_number)

    @property
    def room_number(self):
        return self.room.number if self.host else self.remote_number

    @property
    def game_id(self):
        if self.host:
            match = self.room.match
            return match['game_id'] if match else None
        return self._game_id

    def owns_game(self, gid):
        return self.active and type(gid) is int and gid == self.game_id

    def _handle(self, mid, req, profile=None):
        if self.diagnostics is None or self.host or mid == 'CMD_CREATEJOIN_ROOM':
            return self._handle_request(mid, req, profile)
        response, error = None, None
        try:
            response = self._handle_request(mid, req, profile)
            return response
        except Exception as caught:
            error = caught
            raise
        finally:
            try:
                self.diagnostics.record(mid, req, response, source='guest', error=error)
            except Exception:
                pass

    def _handle_request(self, mid, req, profile=None):
        req = copy.deepcopy(req)
        if req.get('user_id') != self.user_id:
            raise LanError('native-identity-changed')
        if mid == 'CMD_GET_GAME_SESSION':
            self.session_route = None
        if mid != 'CMD_CREATEJOIN_ROOM' and not room_number(req) and self.active:
            req['room_id'] = {'id': self.room_number}
        if mid == 'CMD_CREATEJOIN_ROOM':
            if self.host and not self.room.number:
                self.host.close()
                self.host = None
            if self.active:
                if self.host:
                    return self.room.handle(mid, req, profile,installation_fingerprint=self.installation_fingerprint)
                raise LanError('room-already-active')
            response = self.room.handle(mid, req, profile,installation_fingerprint=self.installation_fingerprint)
            try:
                native_endpoint = req.get('address_ipv4') or {}
                self.host = self.transport.host(self.room, native_endpoint.get('host_address'))
                response['room_id'] = {'id': self.room.number}
                self._previous_guest_seat = None
            except Exception:
                self.room.reset()
                raise
        elif self.host:
            response = self.room.handle(mid, req, profile,installation_fingerprint=self.installation_fingerprint)
            if mid == 'CMD_GET_GAME_SESSION' and self.host.route:
                network, interfaces = self.host.route
                local = self.host.endpoint[0]
                self.session_route = network, [interface for interface in interfaces if str(interface.ip) == local]
        else:
            number = room_number(req)
            if self.remote_number and number != self.remote_number:
                raise LanError('different-lan-room-already-active')
            # Discovery/call failure must not discard the current peer/token.
            # Commit a new endpoint only after a valid control reply.
            peer, credential = self.endpoint, self.token
            if not peer or self.remote_number != number:
                if mid not in {'CMD_JOIN_ROOM', 'CMD_GET_ROOM_INFO'}:
                    raise LanError('not-in-lan-room')
                peer = self.transport.discover(number)
                credential = None
            extra=({'installation_fingerprint':self.installation_fingerprint}
                   if self.installation_fingerprint is not None else{})
            previous = self._previous_guest_seat
            if previous is not None and (number, peer) == previous[:2]:
                # A host may still hold the old authenticated seat. Release
                # it before a fresh lookup/join so the old match and endpoint
                # cannot survive a new login. Keep it if the network fails.
                try:
                    self.transport.call(peer, 'CMD_LEAVE_ROOM',
                        {'user_id': self.user_id, 'room_id': {'id': number}},
                        token=previous[2], **extra)
                except LanError as error:
                    if error.reason not in {'room-not-found', 'member-not-authorized'}:
                        raise
                self._previous_guest_seat = None
            response, token = self.transport.call(peer, mid, req, profile, credential,**extra)
            private_scope = response.pop('_lan_private_scope',None)
            route = response.pop('_lan_local_route', None)
            if private_scope is not None:
                if (mid != 'CMD_GET_GAME_SESSION' or not isinstance(private_scope,dict)
                        or private_scope.get('room') != number or type(private_scope.get('game_id')) is not int
                        or not 0 < private_scope['game_id'] < 2**63):
                    raise LanError('invalid-private-session-scope')
                self._game_id = private_scope['game_id']
                self.session_route = route
            if mid == 'CMD_JOIN_ROOM':
                if not isinstance(token, str) or not token:
                    raise LanError('invalid-lan-join-token')
                self.remote_number, self.token = number, token
                self._previous_guest_seat = None
            self.endpoint = peer
        if type(response.get('game_id')) is int:
            self._game_id = response['game_id']
        if mid in {'CMD_CANCEL_MATCHING', 'CMD_UNSET_ROOM_MATCH_READY', 'CMD_RETURN_ROOM'}:
            self._game_id = None
            self.session_route = None
        return response

    def handle(self, mid, req, profile=None):
        if mid not in NATIVE_COMMANDS:
            raise LanError('internal-command-not-a-native-route')
        previous_gid = self.game_id
        # Leaving is also a local lifecycle boundary. An unreachable host must
        # not trap the guest in its previous room or prevent hosting next time.
        # A foreign identity/room or replayed game must not close this session.
        leaving = (mid == 'CMD_LEAVE_ROOM' and type(req.get('user_id')) is int
                   and req['user_id'] == self.user_id
                   and self.active and room_number(req) in (0, self.room_number)
                   and ('game_id' not in req or type(req['game_id']) is int
                        and req['game_id'] == previous_gid))
        response = None
        try:
            response = self._handle(mid, req, profile)
        finally:
            if leaving:
                if response is None:
                    self.abandon_session()
                else:
                    self.close()
        if mid == 'CMD_RETURN_ROOM' and not self.host and previous_gid is not None and self.active:
            # RETURN has no mandatory game_id. The first returning peer may
            # still receive the other terminal report; ask the private control
            # state instead of assuming either continued play or completion.
            try:
                self._internal('LAN_SNAPSHOT', dict(req, game_id=previous_gid))
            except (LanError, OSError):
                self._game_id = None
        return response

    def _internal(self, mid, req, **extra):
        if not self.active:
            raise LanError('not-in-lan-room')
        return self._handle(mid, dict(req, **extra))

    def snapshot(self, req):
        return self._internal('LAN_SNAPSHOT', req)

    def publish_squad(self, req, payload):
        return self._internal('LAN_PUBLISH_SQUAD', req, payload=payload)

    def get_squads(self, req):
        return self._internal('LAN_GET_SQUADS', req)

    def submit_result(self, req, report):
        return self._internal('LAN_SUBMIT_RESULT', req, report=report)

    def get_results(self, req):
        return self._internal('LAN_GET_RESULTS', req)

    def abandon_session(self):
        # Retain one room-scoped credential solely to remove the abandoned
        # seat if the next lookup finds the same host. This makes no remote call.
        previous = self._previous_guest_seat
        if self.remote_number and self.endpoint and self.token:
            previous = (self.remote_number, self.endpoint, self.token)
        self.close()
        self._previous_guest_seat = previous

    def close(self):
        if self.host:
            self.host.close()
        with self.room.lock:
            self.room.reset()
        self.host = self.endpoint = self.token = None
        self.remote_number, self._game_id = 0, None
        self.session_route = None
        self._previous_guest_seat = None
