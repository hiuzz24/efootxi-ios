"""Publish one authenticated LAN host pair to the verified native reservation.

Only this process's fixed RW scope is writable. The native code remains RX and
still constructs/handshakes the connection itself. Missing scope fails closed.
"""
from __future__ import annotations

import errno
import hashlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import socket
import struct
import threading
from contextlib import contextmanager
from functools import lru_cache

import game_language
from lan_diagnostics import record_socket
from lan_session import unicast_ipv4

CONTRACT = Path(__file__).resolve().parents[2]/'outputs/reference/lan-native-host-scope.json'
PATCH = 0x7DF0160
MAGIC = 0x4C414E36
SIZE = 64
IDLE_PATCH = 0x6B14494
IDLE_OFFSET = 0x800
SOCKET_TRACE_OFFSET = SIZE + 8
SOCKET_TRACE_SIZE = 56
SOCKET_TRACE_HOOKS = ((0x7CB7178, 0x1000), (0x7CB7488, 0x1200))
SCOPE_PUBLISHER_OFFSET = 0x1400
SOURCE = '28d32b4d69f9791e297bdf69fce267b2840e4b15e9b7cff5b366f31e91c1d3a0'
# The native guard uses /32 for an exact pair across a verified control route.
ROUTED_SCOPE_MASK = ipaddress.IPv4Address('255.255.255.255')
RESET_COMMANDS = frozenset(('CMD_CREATEJOIN_ROOM','CMD_JOIN_ROOM','CMD_LEAVE_ROOM',
    'CMD_CANCEL_MATCHING','CMD_RETURN_ROOM','CMD_UNSET_ROOM_MATCH_READY',
    'CMD_SET_ROOM_SETTINGS','CMD_SET_GAME_SESSION_CHECK_RES','CMD_START_GAME'))
ROUTE_END_COMMANDS = frozenset(('CMD_LEAVE_ROOM', 'CMD_CANCEL_MATCHING',
    'CMD_RETURN_ROOM', 'CMD_UNSET_ROOM_MATCH_READY'))
SO_MARK = 36  # Linux UAPI on Android ARM64.
MARK_EXPLICIT = 1 << 16
MARK_VPN_PROTECTED = 1 << 17
logger = logging.getLogger(__name__)


def scope(adapter, req, reply, interfaces):
    """Derive an exact pair from a successful private room response only."""
    # Adapter normalizes an omitted room only inside its transport copy. This
    # hook sees the original request after that authenticated call succeeded.
    # Explicit malformed/foreign rooms must never inherit the active room.
    room = req.get('room_id', adapter.room_number)
    room = room.get('id') if isinstance(room,dict) else room
    if (not adapter.active or not adapter.owns_game(adapter.game_id)
            or type(room) is not int or room != adapter.room_number
            or 'game_id' in req and not adapter.owns_game(req['game_id'])
            or type(req.get('user_id')) is not int or req['user_id'] != adapter.user_id
            or reply.get('result') != 'NOERR'
            or reply.get('game_sycom') != 'P2P' or getattr(adapter.transport,'loopback',False)):
        raise ValueError('inactive-lan-scope')
    rows = reply.get('ntl_address_list')
    if not isinstance(rows,list) or len(rows) != 2:
        raise ValueError('two-native-endpoints-required')
    ids = [row.get('user_id') for row in rows if isinstance(row,dict)]
    if (len(ids) != 2 or any(type(uid) is not int or not 0 < uid < 2**31 for uid in ids)
            or len(set(ids)) != 2 or ids.count(adapter.user_id) != 1):
        raise ValueError('invalid-lan-peer-identities')
    own, peer = sorted(rows,key=lambda row: row['user_id'] != adapter.user_id)
    endpoints = []
    for row in (own,peer):
        address = row.get('address_ipv4')
        if not isinstance(address,dict): raise ValueError('missing-host-address')
        ip = ipaddress.IPv4Address(address.get('host_address'))
        port = address.get('host_port')
        if (not unicast_ipv4(ip)
                or type(port) is not int or not 0 < port < 65536):
            raise ValueError('invalid-ipv4-host-endpoint')
        endpoints.append((ip,port))
    (own_ip,own_port),(peer_ip,peer_port) = endpoints
    if own_ip == peer_ip: raise ValueError('distinct-native-hosts-required')
    if adapter.host:
        observed = getattr(getattr(adapter, 'room', None), 'control_addresses', {}).get(peer['user_id'])
        if observed is not None and observed != str(peer_ip):
            raise ValueError('authenticated-control-host-differs')
    elif not adapter.token or not adapter.endpoint or adapter.endpoint[0] != str(peer_ip):
        raise ValueError('authenticated-control-host-differs')
    else:
        observed = adapter.endpoint[0]
    matches = [interface for interface in interfaces if isinstance(interface, ipaddress.IPv4Interface)
        and interface.ip == own_ip and 0 < interface.network.prefixlen < 31
        and peer_ip in interface.network
        and own_ip not in (interface.network.network_address,interface.network.broadcast_address)
        and peer_ip not in (interface.network.network_address,interface.network.broadcast_address)]
    if len(matches) == 1:
        mask, route_address = matches[0].network.netmask, None
    else:
        # Only use the interface selected by the successful control TCP call.
        # The peer is the authenticated room endpoint, not a claimed UDP IP.
        local = {interface.ip for interface in interfaces if isinstance(interface, ipaddress.IPv4Interface)
                 and unicast_ipv4(interface.ip)}
        if observed != str(peer_ip) or len(local) != 1 or peer_ip in local:
            raise ValueError('verified-control-route-required')
        mask, route_address = ROUTED_SCOPE_MASK, local.pop()
    return dict(own_ip=own_ip,own_port=own_port,peer_ip=peer_ip,peer_port=peer_port,
        mask=mask,route_address=route_address,own_uid=own['user_id'],peer_uid=peer['user_id'],
        game_id=adapter.game_id,room_number=adapter.room_number)


def packed_scope(value, handle, sequence, *, native_handle=False):
    # Native 7e04330 stores ports in network order after REV/LSR. IPv4 address
    # bytes are likewise inet_pton output, not integer host order.
    word = lambda ip: int.from_bytes(ip.packed,'little')
    port = lambda num: int.from_bytes(struct.pack('>H',num),'little')
    return struct.pack('<8IQIIQQ', sequence,MAGIC,word(value['own_ip']),word(value['peer_ip']),
        word(value['mask']),port(value['own_port']),port(value['peer_port']),value['peer_uid'],
        handle,value['own_uid'],int(native_handle),value['game_id'],value['room_number'])


def _loaded_scope_publisher(checks, state, publisher):
    """Find the app's fixed publisher through the Android dynamic linker."""
    import ctypes as c

    class Header(c.Structure):
        _fields_ = [('kind', c.c_uint32), ('flags', c.c_uint32),
                    *[(name, c.c_uint64) for name in ('offset', 'va', 'pa', 'filesz', 'memsz', 'align')]]

    class Image(c.Structure):
        _fields_ = [('base', c.c_uint64), ('name', c.c_char_p),
                    ('headers', c.POINTER(Header)), ('count', c.c_uint16)]

    images = []
    callback = c.CFUNCTYPE(c.c_int, c.POINTER(Image), c.c_size_t, c.c_void_p)

    @callback
    def inspect(info, size, _):
        if size < Image.count.offset + c.sizeof(c.c_uint16):
            return 0
        image = info.contents
        if image.name and image.name.rsplit(b'/', 1)[-1] == b'libUE4.so':
            if image.base and image.headers and 0 < image.count <= 64:
                loads = [(header.va, header.va + header.memsz, header.flags & 7)
                         for header in image.headers[:image.count] if header.kind == 1]
                images.append((image.base, loads))
        return 0

    iterate = c.CDLL(None).dl_iterate_phdr
    iterate.argtypes = [callback, c.c_void_p]
    iterate.restype = c.c_int
    if c.sizeof(c.c_void_p) != 8 or iterate(inspect, None) != 0 or len(images) != 1:
        raise ValueError('native-lan-loaded-image-unavailable')
    base, loads = images[0]
    if not any(start <= state and state + SIZE <= end and flags == 6 for start, end, flags in loads):
        raise ValueError('native-lan-state-not-reserved-rw')
    for offset, expected in checks:
        if not any(start <= offset and offset + len(expected) <= end and flags == 5
                   for start, end, flags in loads):
            raise ValueError('native-lan-code-outside-image')
        if c.string_at(base + offset, len(expected)) != expected:
            raise ValueError('native-lan-code-preimage-differs')
    return c.CFUNCTYPE(c.c_int, c.c_char_p)(base + publisher)


@lru_cache(maxsize=1)
def _network_setter():
    import ctypes
    setter = ctypes.CDLL('libandroid.so', use_errno=True).android_setsocknetwork
    setter.argtypes = [ctypes.c_uint64, ctypes.c_int]
    setter.restype = ctypes.c_int
    return setter


def _set_socket_network(handle, fd):
    import ctypes
    if _network_setter()(handle, fd) != 0:
        raise OSError(ctypes.get_errno(), 'android_setsocknetwork failed')


@contextmanager
def _duplicate_socket(fd):
    duplicate = os.dup(fd)
    try:
        sock = socket.socket(fileno=duplicate)
    except Exception:
        os.close(duplicate)
        raise
    with sock:
        yield sock


def _socket_mark(sock):
    # Read only. The NDK delegates changes to netd.
    return struct.unpack('<I', sock.getsockopt(socket.SOL_SOCKET, SO_MARK, 4))[0]


class GameplayRoute:
    def __init__(self):
        self.binding = None

    def bind(self, fd, network, own_ip, own_port):
        handle = int(network.getNetworkHandle()) & ((1 << 64) - 1)
        if not handle:
            raise ValueError('missing-wifi-network-handle')
        with _duplicate_socket(fd) as sock:
            if sock.family not in (socket.AF_INET, socket.AF_INET6) or sock.type != socket.SOCK_DGRAM:
                raise ValueError('unexpected-kernel-udp-socket')
            host, port = sock.getsockname()[:2]
            if sock.family == socket.AF_INET6:
                if sock.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY):
                    raise ValueError('native-udp-socket-is-ipv6-only')
                address = ipaddress.IPv6Address(host)
                host = '0.0.0.0' if address.is_unspecified else str(address.ipv4_mapped)
            if port != own_port or host not in (str(own_ip), '0.0.0.0'):
                raise ValueError('kernel-udp-endpoint-differs-from-room')
            try:
                sock.getpeername()
            except OSError as error:
                if error.errno != errno.ENOTCONN:
                    raise
            else:
                raise ValueError('native-udp-socket-already-connected')
            identity = os.fstat(sock.fileno())
            key = (identity.st_dev, identity.st_ino)
            mark = _socket_mark(sock)
            if self.binding == (fd, key, handle, mark):
                return
            self.clear()
            mark = _socket_mark(sock)
            # AOSP Fwmark: bits 16/17 are explicit selection and VPN protection.
            # Existing policy on this socket belongs to its original owner.
            if mark & (MARK_EXPLICIT | MARK_VPN_PROTECTED):
                raise ValueError('native-udp-socket-already-routed')
            _set_socket_network(handle, sock.fileno())
            self.binding = (fd, key, handle, None)
            try:
                mark = _socket_mark(sock)
                self.binding = (fd, key, handle, mark)
                if not mark & MARK_EXPLICIT:
                    raise ValueError('wifi-binding-not-applied')
            except (OSError, ValueError):
                self.clear()
                raise

    def clear(self):
        if self.binding is None:
            return
        fd, key, _, mark = self.binding
        try:
            with _duplicate_socket(fd) as sock:
                identity = os.fstat(sock.fileno())
                if (identity.st_dev, identity.st_ino) == key and (mark is None or _socket_mark(sock) == mark):
                    _set_socket_network(0, sock.fileno())
        except OSError as error:
            if error.errno not in (errno.EBADF, errno.ENOTSOCK):
                raise
        self.binding = None


class NativeScopeWriter:
    def __init__(self):
        self.fd = None
        self.base = 0
        self.state = 0
        self.state_size = SIZE
        self.idle_state = None
        self.socket_state = None
        self.socket_trace_active = False
        self.binding = 'not_attempted'
        self.sequence = 0
        self.last = None
        self.lock = threading.RLock()
        self.ranges = []
        self.image_identity = None
        self.reported = False
        self.route = GameplayRoute()
        self.scope_stage = None
        self.publisher = None

    def _read(self, address, size):
        if not any(a <= address and address+size <= b and 'r' in perms for a,b,perms in self.ranges):
            raise ValueError('native-object-outside-readable-mapping')
        data = os.pread(self.fd,size,address)
        if len(data) != size: raise OSError('short-native-read')
        return data

    def _refresh_ranges(self):
        # A new session may allocate its backend/socket objects in a new heap
        # mapping. The first session's maps are not authority for later reads.
        self.ranges = []
        with open('/proc/self/maps',encoding='utf8') as stream: maps = stream.read()
        base,image = game_language._image_maps(maps)
        if base != self.base or image[0][4] != self.image_identity:
            raise ValueError('native-lan-image-changed')
        ranges, writable = [], []
        for line in maps.splitlines():
            fields = line.split(None,5)
            if len(fields) < 5: continue
            a,b = (int(x,16) for x in fields[0].split('-'))
            ranges.append((a,b,fields[1]))
            if a <= self.state and self.state+self.state_size <= b:
                name = fields[5] if len(fields) == 6 else ''
                writable.append('r' in fields[1] and 'w' in fields[1] and 'x' not in fields[1]
                    and (not name or name.startswith('[anon:') or tuple(fields[3:]) == self.image_identity))
        if writable != [True]:
            raise ValueError('native-lan-state-not-reserved-rw')
        self.ranges = ranges

    def _contract(self):
        self.scope_stage = 'read_contract'
        data = CONTRACT.read_bytes()
        if len(data) > 16384: raise ValueError('oversized-native-lan-contract')
        contract = json.loads(data)
        if (contract.get('schema') != 'lan-native-host-scope-v1' or contract.get('source_sha256') != SOURCE
                or contract.get('patch_va') != PATCH or contract.get('state_size') != SIZE):
            raise ValueError('unreviewed-native-lan-contract')
        helper,state = contract['helper_va'],contract['state_va']
        code,patch = bytes.fromhex(contract['helper_hex']),bytes.fromhex(contract['patch_hex'])
        if (type(helper) is not int or type(state) is not int or not PATCH < helper < 0x18000000
                or state-helper != 0x6DB200 or state%64 or not 0 < len(code) <= 4096 or len(patch) != 4
                or hashlib.sha256(code).hexdigest() != contract['helper_sha256']):
            raise ValueError('invalid-native-lan-reservation')
        insn = int.from_bytes(patch,'little')
        offset = insn & 0x3ffffff
        if offset & 0x2000000: offset -= 0x4000000
        if insn >> 26 != 5 or PATCH+offset*4 != helper:
            raise ValueError('native-lan-hook-target-differs')
        checks = [(PATCH, patch), (helper, code)]
        idle = contract.get('idle')
        if idle is not None:
            if not isinstance(idle, dict):
                raise ValueError('invalid-native-lan-idle-contract')
            idle_helper = helper + IDLE_OFFSET
            idle_state = state + SIZE
            idle_code, idle_patch = bytes.fromhex(idle['helper_hex']), bytes.fromhex(idle['patch_hex'])
            # Both sites must jump into their pinned RX helpers.
            branch = 0x14000000 | (((idle_helper-IDLE_PATCH)//4) & 0x3ffffff)
            if (idle.get('patch_va') != IDLE_PATCH or idle.get('helper_va') != idle_helper
                    or idle.get('state_va') != idle_state or not 0 < len(idle_code) <= IDLE_OFFSET
                    or hashlib.sha256(idle_code).hexdigest() != idle.get('helper_sha256')
                    or idle_patch != struct.pack('<I', branch)):
                raise ValueError('invalid-native-lan-idle-reservation')
            checks.extend(((IDLE_PATCH, idle_patch), (idle_helper, idle_code)))
            self.idle_state, self.state_size = idle_state, SIZE+8
        else:
            self.idle_state, self.state_size = None, SIZE
        observation = contract.get('socket_trace')
        self.socket_state = None
        if observation is not None:
            socket_state = state + SOCKET_TRACE_OFFSET
            hooks = observation['hooks']
            if observation['state_va'] != socket_state or len(hooks) != len(SOCKET_TRACE_HOOKS):
                raise ValueError('invalid-native-lan-observation-reservation')
            for hook, (site, offset) in zip(hooks, SOCKET_TRACE_HOOKS):
                target = helper + offset
                branch = struct.pack('<I', 0x94000000 | (((target-site)//4) & 0x3ffffff))
                raw = bytes.fromhex(hook['helper_hex'])
                if (hook['patch_va'] != site or hook['helper_va'] != target
                        or bytes.fromhex(hook['patch_hex']) != branch
                        or not 0 < len(raw) <= 0x200
                        or hashlib.sha256(raw).hexdigest() != hook['helper_sha256']):
                    raise ValueError('invalid-native-lan-observation-hook')
                checks.extend(((site, branch), (target, raw)))
            self.socket_state = socket_state
            self.state_size = SOCKET_TRACE_OFFSET + SOCKET_TRACE_SIZE
        publisher = contract.get('scope_publisher')
        publisher_va = None
        if publisher is not None:
            publisher_va = publisher['va']
            raw = bytes.fromhex(publisher['code_hex'])
            if (publisher_va != helper + SCOPE_PUBLISHER_OFFSET or not 0 < len(raw) <= 0x200
                    or hashlib.sha256(raw).hexdigest() != publisher['sha256']):
                raise ValueError('invalid-native-lan-scope-publisher')
            checks.append((publisher_va, raw))
        return state, checks, publisher_va

    def _initialize(self):
        state, checks, _ = self._contract()
        self.scope_stage = 'read_process_maps'
        with open('/proc/self/maps',encoding='utf8') as stream: maps = stream.read()
        self.base,image = game_language._image_maps(maps)
        self.image_identity = image[0][4]
        self.ranges = []
        for line in maps.splitlines():
            fields = line.split(None,5)
            if len(fields) < 5: continue
            a,b = (int(x,16) for x in fields[0].split('-'))
            self.ranges.append((a,b,fields[1]))
        for offset,expected in checks:
            address = self.base+offset
            if not any(a <= address and address+len(expected) <= b and 'r' in p and 'x' in p
                       for a,b,p,_,_ in image): raise ValueError('native-lan-code-outside-image')
        self.state = self.base+state
        writable = []
        for line in maps.splitlines():
            fields = line.split(None,5)
            if len(fields) < 5: continue
            a,b = (int(x,16) for x in fields[0].split('-'))
            name = fields[5] if len(fields) == 6 else ''
            if a <= self.state and self.state+self.state_size <= b:
                writable.append('r' in fields[1] and 'w' in fields[1] and 'x' not in fields[1]
                    and (not name or name.startswith('[anon:') or tuple(fields[3:]) == self.image_identity))
        if writable != [True]: raise ValueError('native-lan-state-not-reserved-rw')
        self.scope_stage = 'open_process_memory'
        self.fd = os.open('/proc/self/mem',os.O_RDWR|getattr(os,'O_CLOEXEC',0))
        try:
            self.scope_stage = 'verify_native_hooks'
            for offset,expected in checks:
                if self._read(self.base+offset,len(expected)) != expected:
                    raise ValueError('native-lan-code-preimage-differs')
        except Exception:
            os.close(self.fd); self.fd = None
            raise

    def clear(self):
        with self.lock:
            self.last = None
            if self.publisher is not None:
                return self.publisher(None) == 1
            if self.fd is None: return True
            try:
                # Reset commands can arrive without another write. Their cached
                # mapping must not authorize a clear after the owner changed.
                self._refresh_ranges()
                self._finish_socket_trace()
                if os.pwrite(self.fd,bytes(4),self.state) != 4: raise OSError('short-scope-clear')
                return self._read(self.state,4) == bytes(4)
            except (OSError,ValueError):
                return False

    def release_route(self):
        with self.lock:
            try:
                self.route.clear()
            except OSError as error:
                logger.warning('EFOOTXI_LAN gameplay_wifi_release=unavailable errno=%s', error.errno)

    def set_idle_game(self, game_id):
        """Suppress the leave action for one authenticated, started native game."""
        if game_id is not None and (type(game_id) is not int or not 0 < game_id < 2**63):
            return False
        with self.lock:
            if self.publisher is not None:
                return False
            if game_id is None and (self.fd is None or self.idle_state is None):
                return False
            try:
                if self.fd is None:
                    self._initialize()
                else:
                    self._refresh_ranges()
                if self.idle_state is None:
                    return False
                address = self.base + self.idle_state
                value = struct.pack('<Q', game_id or 0)
                if self._read(address, 8) != value and os.pwrite(self.fd, value, address) != 8:
                    raise OSError('short-lan-idle-write')
                return self._read(address, 8) == value
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return False

    def _pointer(self, address):
        return struct.unpack('<Q', self._read(address, 8))[0]

    def _ipv4_descriptor(self, backend):
        engine = self._pointer(backend + 0x918)
        engine_vtable = self._pointer(engine)
        if engine_vtable != self.base + 0x99315F0:
            raise ValueError('unexpected-native-candidate-engine')
        if self._pointer(engine_vtable + 0x168) != self.base + 0x7DF70F8:
            raise ValueError('unexpected-native-address-family-selector')
        # The native selector can start at an IPv6 handle and follow its
        # linked IPv4 handle. Apply the same exclusions as 0x7DF70F8.
        handle = self._pointer(backend + 0x920)
        if not handle or handle == self._pointer(engine + 0x948):
            raise ValueError('unavailable-native-primary-handle')
        descriptor = self._pointer(handle)
        if descriptor and struct.unpack('<I', self._read(descriptor + 0x14, 4))[0] == 1:
            return handle, descriptor
        if not descriptor or handle == self._pointer(engine + 0x950):
            raise ValueError('unavailable-native-ipv4-handle')
        handle = self._pointer(handle + 0x88)
        descriptor = self._pointer(handle) if handle else 0
        if not descriptor or struct.unpack('<I', self._read(descriptor + 0x14, 4))[0] != 1:
            raise ValueError('unavailable-native-ipv4-handle')
        return handle, descriptor

    def _gameplay_socket_fd(self, descriptor):
        manager = self._pointer(descriptor + 0x58)
        socket_handle = self._pointer(manager + 8)
        proxy = self._pointer(socket_handle)
        outer = self._pointer(proxy + 8)
        if self._pointer(outer) != self.base + 0x992C5B8:
            raise ValueError('unexpected-native-udp-wrapper')
        inner = self._pointer(outer + 0x10)
        if self._pointer(inner) != self.base + 0x992CB60:
            raise ValueError('unexpected-native-udp-socket')
        return struct.unpack('<i', self._read(inner + 0x10, 4))[0]

    def _bind_route(self, descriptor, value, network):
        route_address = value.get('route_address')
        mode = 'routed' if route_address is not None else 'wifi'
        try:
            fd = self._gameplay_socket_fd(descriptor)
            source = route_address or value['own_ip']
            self.route.bind(fd, network, source, value['own_port'])
            logger.info('EFOOTXI_LAN gameplay_%s_binding=active', mode)
            return 'active'
        except Exception as error:
            logger.warning('EFOOTXI_LAN gameplay_%s_binding=unavailable reason=%s errno=%s',
                           mode, type(error).__name__, getattr(error, 'errno', None))
            code = getattr(error, 'errno', None)
            return f'errno_{code}' if type(code) is int else type(error).__name__

    def _begin_socket_trace(self, descriptor, sequence):
        if self.socket_state is None:
            return
        address = self.base + self.socket_state
        try:
            fd = self._gameplay_socket_fd(descriptor)
            if fd < 0:
                raise ValueError('invalid-native-udp-descriptor')
            state = struct.pack('<Ii6Q', 0, fd, *([sequence << 32] * 6))
            if (os.pwrite(self.fd, state, address) != len(state)
                    or os.pwrite(self.fd, struct.pack('<I', sequence), address) != 4):
                raise OSError('short-native-observation-write')
            self.socket_trace_active = True
            record_socket('collecting', self.binding)
        except (OSError, ValueError):
            record_socket('socket_observation_unavailable', self.binding)

    def _finish_socket_trace(self):
        if not self.socket_trace_active:
            return
        self.socket_trace_active = False
        address = self.base + self.socket_state
        try:
            if os.pwrite(self.fd, bytes(4), address) != 4:
                raise OSError('short-native-observation-clear')
            counts = tuple(value & 0xffffffff for value in struct.unpack('<6Q', self._read(address + 8, 48)))
            record_socket('finished', self.binding, counts)
        except (OSError, ValueError):
            record_socket('socket_observation_unavailable', self.binding)

    def _publish_without_proc(self, value, *, failure_stage=None, failure_errno=None):
        sequence = (self.sequence + 2) & 0xfffffffe or 2
        if self.publisher(packed_scope(value, 0, sequence, native_handle=True)) != 1:
            self.clear()
            return False
        self.sequence = sequence
        record_socket('active_native_mailbox', 'native_default',
                      failure_stage=failure_stage, failure_errno=failure_errno)
        return True

    def write(self, value, *, network=None):
        with self.lock:
            try:
                if value.get('route_address') is not None and network is None:
                    raise ValueError('routed-gameplay-network-required')
                if self.publisher is not None:
                    return self._publish_without_proc(value)
                if self.fd is None: self._initialize()
                else:
                    self.scope_stage = 'refresh_process_maps'
                    self._refresh_ranges()
                self.scope_stage = 'read_native_socket'
                if not any(a <= self.state and self.state+SIZE <= b and 'r' in p and 'w' in p and 'x' not in p
                           for a,b,p in self.ranges):
                    raise ValueError('native-lan-state-not-reserved-rw')
                backend = struct.unpack('<Q',self._read(self.base+0xA5D95D8,8))[0]
                if struct.unpack('<Q',self._read(backend,8))[0] != self.base+0x9931A78:
                    raise ValueError('unexpected-native-network-backend')
                handle, descriptor = self._ipv4_descriptor(backend)
                own = self._read(descriptor+0x78,12)
                if (int.from_bytes(own[:4],'little') != 1 or own[8:12] != value['own_ip'].packed
                        or own[4:6] != struct.pack('>H',value['own_port'])):
                    raise ValueError('native-current-socket-differs-from-room')
                next_sequence = (self.sequence+2)&0xfffffffe or 2
                data = packed_scope(value,handle,next_sequence)
                if self.last == data[4:]:
                    if network is not None:
                        self.binding = self._bind_route(descriptor, value, network)
                    if value.get('route_address') is not None and self.binding != 'active':
                        raise ValueError('routed-gameplay-binding-unavailable')
                    return True
                self._finish_socket_trace()
                self.scope_stage = 'publish_scope'
                # Publish a new even sequence only after the complete pair is
                # stored. The native reader samples it twice with acquire/DMB.
                if os.pwrite(self.fd,struct.pack('<I',next_sequence-1),self.state) != 4:
                    raise OSError('short-scope-begin')
                if os.pwrite(self.fd,data[4:],self.state+4) != SIZE-4:
                    raise OSError('short-scope-body')
                if os.pwrite(self.fd,data[:4],self.state) != 4 or self._read(self.state,SIZE) != data:
                    raise OSError('scope-readback-differs')
                self.sequence = next_sequence
                self.last = data[4:]
                self.binding = (self._bind_route(descriptor, value, network)
                                if network is not None else 'no_wifi_route')
                if value.get('route_address') is not None and self.binding != 'active':
                    raise ValueError('routed-gameplay-binding-unavailable')
                self._begin_socket_trace(descriptor, next_sequence)
                logger.info('EFOOTXI_LAN host_candidate_scope=active')
                return True
            except (OSError,ValueError,KeyError,TypeError,AttributeError) as error:
                self.clear()
                stage = self.scope_stage
                if (isinstance(error, PermissionError) and self.fd is None
                        and stage in ('read_process_maps', 'open_process_memory', 'verify_native_hooks')):
                    try:
                        state, checks, publisher = self._contract()
                        if publisher is not None:
                            self.publisher = _loaded_scope_publisher(checks, state, publisher)
                            if self._publish_without_proc(value, failure_stage=stage, failure_errno=error.errno):
                                return True
                            self.publisher = None
                    except (OSError, ValueError, KeyError, TypeError, AttributeError):
                        self.publisher = None
                reason = str(error)
                if type(error) is not ValueError or reason not in {
                        'unexpected-native-candidate-engine', 'unexpected-native-address-family-selector',
                        'unavailable-native-primary-handle', 'unavailable-native-ipv4-handle',
                        'native-current-socket-differs-from-room', 'native-object-outside-readable-mapping',
                        'routed-gameplay-network-required', 'routed-gameplay-binding-unavailable'}:
                    reason = type(error).__name__
                code = getattr(error, 'errno', None)
                record_socket(reason, 'not_attempted', failure_stage=stage, failure_errno=code)
                if not self.reported:
                    logger.warning('EFOOTXI_LAN host_candidate_scope=unavailable reason=%s stage=%s errno=%s',
                                   reason, stage, code)
                    self.reported = True
                return False


_writer = NativeScopeWriter()


def clear():
    return _writer.clear()


def release_route():
    _writer.release_route()


def set_idle_game(game_id):
    return _writer.set_idle_game(game_id)


def after_reply(adapter, mid, req, reply):
    squad_disabled = mid == 'CMD_SET_ROOM_USER_SQUAD_ENABLE' and req.get('is_squad_enable') == 'NO'
    if (reply.get('result') == 'NOERR' and
            (mid in ROUTE_END_COMMANDS or squad_disabled or
             mid == 'CMD_SET_GAME_SESSION_CHECK_RES' and req.get('error_code') != 'NOERR')):
        release_route()
    if mid in RESET_COMMANDS or squad_disabled:
        return clear()
    if mid != 'CMD_GET_GAME_SESSION': return False
    try:
        network, interfaces = adapter.session_route
        value = scope(adapter,req,reply,interfaces)
        return _writer.write(value, network=network)
    except Exception as error:
        clear()
        if isinstance(reply, dict) and reply.get('result') == 'NOERR':
            reason = str(error)
            if reason not in {
                    'inactive-lan-scope', 'two-native-endpoints-required', 'invalid-lan-peer-identities',
                    'missing-host-address', 'invalid-ipv4-host-endpoint', 'distinct-native-hosts-required',
                    'verified-control-route-required', 'authenticated-control-host-differs'}:
                reason = 'scope_unavailable'
            record_socket(reason, 'not_attempted')
        return False
