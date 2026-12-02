"""Two-device LAN lobby prototype. No native match startup or save writes.

Only the panel thread reads SQLite. The HTTP worker exchanges immutable JSON
snapshots in memory; it never enters the gateway lock or the game database.
"""
import copy
import ctypes
import http.client
import hashlib
import ipaddress
import json
import secrets
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

PORT = 8086
PROTOCOL = 1
MAX_BODY = 524288
LEASE = 25
PATH = '/efx-lan/v1'


def game_fingerprint(executable, manifest):
    """Compare native content, excluding signatures changed by IPA re-signing."""
    digest = hashlib.sha256()
    with executable.open('rb') as stream:
        header = stream.read(32)
        if len(header) != 32 or struct.unpack_from('<I', header)[0] != 0xfeedfacf:
            raise ValueError('Không nhận diện được bản game iOS.')
        count, size = struct.unpack_from('<II', header, 16)
        commands = stream.read(size)
        offset = 0
        for _ in range(count):
            command, length = struct.unpack_from('<II', commands, offset)
            if length < 8 or offset + length > size:
                raise ValueError('Thông tin bản game không hợp lệ.')
            if command == 0x19:
                name = commands[offset+8:offset+24].rstrip(b'\0')
                start, total = struct.unpack_from('<QQ', commands, offset+40)
                if total and name != b'__LINKEDIT':
                    end = start + total
                    if name == b'__TEXT':
                        sections = struct.unpack_from('<I', commands, offset+64)[0]
                        # The signed Mach-O header/load commands precede the sections.
                        offsets = [struct.unpack_from('<I', commands, offset+72+i*80+48)[0]
                                   for i in range(sections)]
                        start = min(n for n in offsets if n)
                    digest.update(name)
                    stream.seek(start)
                    while start < end:
                        chunk = stream.read(min(1024 * 1024, end-start))
                        if not chunk:
                            raise ValueError('File game không đầy đủ.')
                        digest.update(chunk)
                        start += len(chunk)
            offset += length
    digest.update(manifest.read_bytes())
    return digest.hexdigest()


def lan_address(value):
    try:
        ip = ipaddress.IPv4Address(value)
        return ip.is_private and not (ip.is_loopback or ip.is_link_local or
                                      ip.is_multicast or ip.is_unspecified or ip.is_reserved)
    except ipaddress.AddressValueError:
        return False


# x37f: Wi-Fi first, then the Personal Hotspot bridge (when this iPhone is the hotspot),
# then any other private LAN interface. Cellular (pdp_ip*) and VPN (utun*/ipsec*) are skipped.
WIFI_PREFERENCE = ('en0', 'bridge100', 'bridge', 'en')
WIFI_SKIP = ('pdp_ip', 'utun', 'ipsec', 'lo', 'awdl', 'llw', 'anpi', 'ap')


def _rank(name):
    for index, prefix in enumerate(WIFI_PREFERENCE):
        if name == prefix or (prefix in ('bridge', 'en') and name.startswith(prefix)):
            return index
    return len(WIFI_PREFERENCE)


def _getifaddrs():
    class Ifaddrs(ctypes.Structure):
        pass
    Ifaddrs._fields_ = [('next', ctypes.POINTER(Ifaddrs)), ('name', ctypes.c_char_p),
                       ('flags', ctypes.c_uint), ('addr', ctypes.c_void_p),
                       ('mask', ctypes.c_void_p), ('destination', ctypes.c_void_p),
                       ('data', ctypes.c_void_p)]
    lib = ctypes.CDLL(None)
    lib.getifaddrs.argtypes = [ctypes.POINTER(ctypes.POINTER(Ifaddrs))]
    lib.getifaddrs.restype = ctypes.c_int
    lib.freeifaddrs.argtypes = [ctypes.POINTER(Ifaddrs)]
    lib.freeifaddrs.restype = None
    head = ctypes.POINTER(Ifaddrs)()
    if lib.getifaddrs(ctypes.byref(head)) != 0:
        raise ValueError('Không đọc được địa chỉ Wi-Fi. Hãy thử lại.')
    rows = []
    try:
        current = head
        while current:
            row = current.contents
            # IFF_UP (1) and IFF_RUNNING (0x40)
            if row.name and row.addr and row.flags & 1:
                # Darwin sockaddr_in: length, family, port, IPv4 bytes.
                raw = ctypes.string_at(row.addr, 8)
                if raw[1] == socket.AF_INET:
                    rows.append((row.name.decode('ascii', 'replace'), socket.inet_ntoa(raw[4:8])))
            current = row.next
    finally:
        lib.freeifaddrs(head)
    return rows


def _route_probe():
    """Fallback: the local address the kernel would use for a private LAN target (no packet sent)."""
    out = []
    for target in ('192.168.1.1', '10.0.0.1', '172.20.10.1'):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((target, 9))
            value = sock.getsockname()[0]
            if lan_address(value) and value not in out:
                out.append(value)
        except OSError:
            pass
        finally:
            sock.close()
    return out


LAST_INTERFACES = []


def wifi_addresses():
    """Read the Wi-Fi interface directly on iOS. No internet probe, DNS service or VPN route.
    x37f: the embedded Python reports sys.platform == 'ios' (not 'darwin'), so the old check
    fell through to the desktop path and always returned nothing on the iPhone."""
    rows = []
    if sys.platform in ('ios', 'darwin'):
        try:
            rows = _getifaddrs()
        except (OSError, AttributeError, ValueError):
            rows = []
    del LAST_INTERFACES[:]
    LAST_INTERFACES.extend(rows)
    picked = sorted(((_rank(name), name, ip) for name, ip in rows
                     if not name.startswith(WIFI_SKIP) and lan_address(ip)), key=lambda r: r[:2])
    out = []
    for _, _, ip in picked:
        if ip not in out:
            out.append(ip)
    if out or rows:
        # Interfaces were read: no Wi-Fi/hotspot address means the phone is on cellular only.
        return out
    if sys.platform in ('ios', 'darwin'):
        return _route_probe()
    # Desktop verification only.
    try:
        return sorted({r[4][0] for r in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                       if lan_address(r[4][0])}) or _route_probe()
    except OSError:
        return _route_probe()


def invitation(value):
    try:
        endpoint, code = str(value).strip().split('/')
        address, port = endpoint.split(':')
        port = int(port)
        if not lan_address(address) or not 1024 <= port <= 65535 or len(code) != 6 or not code.isascii() or not code.isdigit():
            raise ValueError()
        return address, port, code
    except (ValueError, TypeError):
        raise ValueError('Nhập địa chỉ phòng dạng 192.168.1.15:8086/123456.') from None


def encoded(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    if len(raw) > MAX_BODY:
        raise ValueError('Đội hình vượt giới hạn dữ liệu phòng.')
    return raw


def snapshot(value):
    if not isinstance(value, dict) or value.get('protocol') != PROTOCOL:
        raise ValueError('Hai máy cần dùng cùng phiên bản tính năng LAN.')
    if (not isinstance(value.get('build'), str) or len(value['build']) != 64 or
            not isinstance(value.get('team'), str) or not 1 <= len(value['team']) <= 80 or
            not isinstance(value.get('squad'), dict)):
        raise ValueError('Thông tin đội hình không hợp lệ.')
    rows = value.get('players')
    if not isinstance(rows, list) or not 11 <= len(rows) <= 32:
        raise ValueError('Đội hình cần có từ 11 đến 32 cầu thủ.')
    keys = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str) or len(row['name']) > 180:
            raise ValueError('Thông tin cầu thủ không hợp lệ.')
        gid = (row.get('wire') or {}).get('gameplayer_id', {})
        key = (gid.get('id'), gid.get('serial'))
        if any(type(v) is not int or v < 0 for v in key) or not key[0] or key in keys:
            raise ValueError('Danh tính cầu thủ trong đội hình không hợp lệ.')
        params = row['wire'].get('parameters')
        if not isinstance(params, list) or len(params) != 147 or any(type(v) is not int for v in params):
            raise ValueError('Định dạng chỉ số cầu thủ không tương thích.')
        keys.add(key)
    slots = (value['squad'].get('squad_data') or {}).get('player_list')
    if not isinstance(slots, list) or not 11 <= len(slots) <= 32:
        raise ValueError('Danh sách vị trí đội hình không hợp lệ.')
    selected = []
    for slot in slots:
        gid = slot.get('gameplayer_id') if isinstance(slot, dict) else None
        if not isinstance(gid, dict):
            raise ValueError('Vị trí cầu thủ không hợp lệ.')
        key = (gid.get('id'), gid.get('serial'))
        if key[0]:
            if key not in keys or key in selected:
                raise ValueError('Đội hình chứa cầu thủ trùng hoặc chưa được gửi.')
            selected.append(key)
    if len(selected) < 11 or any(not slot.get('gameplayer_id', {}).get('id') for slot in slots[:11]):
        raise ValueError('Hãy xếp đủ 11 cầu thủ đá chính trước khi kết nối.')
    encoded(value)
    return copy.deepcopy(value)


class Lobby:
    def __init__(self, local, code=None):
        self.lock = threading.Lock()
        self.local = snapshot(local)
        self.code = code or ('%06d' % secrets.randbelow(1000000))
        self.peer = None
        self.peer_id = None
        self.seen = 0

    def expire(self):
        if self.peer_id and time.monotonic() - self.seen > LEASE:
            self.peer = self.peer_id = None

    def exchange(self, req, code, session):
        if not secrets.compare_digest(code, self.code):
            raise ValueError('Mã phòng không đúng hoặc phòng đã được tạo lại.')
        action = req.get('action')
        if action not in ('join', 'poll', 'leave'):
            raise ValueError('Yêu cầu phòng không hợp lệ.')
        incoming = snapshot(req.get('snapshot')) if action != 'leave' else None
        with self.lock:
            self.expire()
            if action == 'join':
                if not isinstance(session, str) or not 20 <= len(session) <= 80:
                    raise ValueError('Phiên kết nối không hợp lệ.')
                if self.peer_id and not secrets.compare_digest(session, self.peer_id):
                    raise ValueError('Phòng đã có đủ hai người.')
            elif not self.peer_id or not secrets.compare_digest(session, self.peer_id):
                raise ValueError('Phiên đã hết hạn. Hãy vào phòng lại.')
            if incoming and incoming['build'] != self.local['build']:
                raise ValueError('Hai máy khác bản game hoặc dữ liệu native. Hãy dùng cùng bản IPA.')
            if action == 'leave':
                self.peer = self.peer_id = None
            else:
                self.peer, self.peer_id, self.seen = incoming, session, time.monotonic()
            return {'ok': True, 'protocol': PROTOCOL, 'snapshot': copy.deepcopy(self.local),
                    'can_start_match': False}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 4

    def server_bind(self):
        # HTTPServer normally reverse-resolves the IP here. LAN rooms must
        # start without waiting for a DNS server or internet connectivity.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(3)
        return sock, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            if self.path != PATH or self.headers.get('Transfer-Encoding'):
                raise ValueError('Đường dẫn phòng không hợp lệ.')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY:
                raise ValueError('Kích thước dữ liệu không hợp lệ.')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('Chưa nhận đủ dữ liệu.')
            req = json.loads(raw)
            if not isinstance(req, dict):
                raise ValueError('Yêu cầu phòng không hợp lệ.')
            result = self.server.lobby.exchange(req, self.headers.get('X-EFX-Code', ''),
                                                self.headers.get('X-EFX-Session', ''))
            status = 200
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            # Detailed lobby failures are safe to display, including wrong build/full room.
            exc = sys.exc_info()[1]
            result, status = {'ok': False, 'error': str(exc)}, 400
        try:
            body = encoded(result)
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


class Room:
    def __init__(self):
        self.server = self.thread = self.lobby = None
        self.remote = self.peer = self.local = self.session = None
        self.error = ''

    def host(self, local, address, port=PORT):
        self.close()
        lobby = Lobby(local)
        try:
            server = Server((address, port), Handler)
        except OSError as exc:
            raise ValueError('Không mở được phòng. Kiểm tra quyền Mạng cục bộ/Wi-Fi và thử lại. (%s)' % exc) from None
        server.lobby = lobby
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
        try:
            thread.start()
        except Exception:
            server.server_close()
            raise
        self.server, self.thread, self.lobby = server, thread, lobby
        self.local = snapshot(local)
        return self.view()

    def request(self, action, local=None):
        address, port, code = self.remote
        conn = http.client.HTTPConnection(address, port, timeout=2)
        try:
            data = {'action': action}
            if action != 'leave':
                data['snapshot'] = local
            conn.request('POST', PATH, body=encoded(data), headers={
                'Content-Type': 'application/json', 'X-EFX-Code': code, 'X-EFX-Session': self.session})
            response = conn.getresponse()
            raw = response.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise ValueError('Dữ liệu phòng vượt giới hạn.')
            result = json.loads(raw)
            if not isinstance(result, dict) or not result.get('ok'):
                raise ValueError(result.get('error', 'Không kết nối được phòng.') if isinstance(result, dict)
                                 else 'Phản hồi phòng không hợp lệ.')
            if response.status != 200 or result.get('protocol') != PROTOCOL:
                raise ValueError('Phiên bản phòng không tương thích.')
            remote = snapshot(result.get('snapshot'))
            if remote['build'] != self.local['build']:
                raise ValueError('Hai máy cần dùng cùng bản IPA.')
            return remote
        except (OSError, http.client.HTTPException):
            raise ValueError('Không liên lạc được máy chủ phòng. Kiểm tra cùng Wi-Fi và quyền Mạng cục bộ trên cả hai máy.') from None
        except (json.JSONDecodeError, UnicodeError):
            raise ValueError('Địa chỉ này không trả về dữ liệu phòng EFX hợp lệ.') from None
        finally:
            conn.close()

    def join(self, local, address):
        endpoint = invitation(address)
        local = snapshot(local)
        self.close()
        self.remote, self.local, self.session = endpoint, local, secrets.token_urlsafe(24)
        try:
            self.peer = self.request('join', local)
        except Exception:
            self.remote = self.local = self.session = None
            raise
        return self.view()

    def refresh(self, local=None):
        if local is not None and (self.server or self.remote):
            local = snapshot(local)
            if self.lobby:
                with self.lobby.lock:
                    self.lobby.local = local
            self.local = local
        if self.remote:
            try:
                self.peer = self.request('poll', self.local)
                self.error = ''
            except ValueError as exc:
                self.peer = None
                self.error = str(exc)
        return self.view()

    def view(self):
        mode = 'host' if self.server else 'guest' if self.remote else 'idle'
        peer = self.peer
        address = ''
        if self.server:
            with self.lobby.lock:
                self.lobby.expire()
                peer = copy.deepcopy(self.lobby.peer)
            ip, port = self.server.server_address
            address = '%s:%d/%s' % (ip, port, self.lobby.code)
        elif self.remote:
            address = '%s:%d/%s' % self.remote

        def summary(value):
            if value is None:
                return None
            return {'team': value['team'], 'players': [
                {'name': row['name'], 'id': row['wire']['gameplayer_id']['id'],
                 'position': row.get('position', '?')} for row in value['players']]}

        return {'mode': mode, 'connected': peer is not None, 'address': address,
                'local': summary(self.local), 'peer': summary(peer), 'error': self.error,
                'can_start_match': False}

    def close(self):
        if self.remote:
            try:
                self.request('leave')
            except Exception:
                pass
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=1)
        self.server = self.thread = self.lobby = None
        self.remote = self.peer = self.local = self.session = None
        self.error = ''


ROOM = Room()
