"""Authenticated TURN probes, including TLS and relayed application data.

Credentials are supplied by the private API and never printed. Allocations are
released on exit. This verifies transport, not the game's native match protocol.
"""
import base64
import hashlib
import hmac
import os
import socket
import ssl
import struct

MAGIC = 0x2112A442


def attribute(kind, value):
    return struct.pack('!HH', kind, len(value)) + value + b'\0' * (-len(value) % 4)


def parse_attributes(packet):
    if len(packet) < 20 or len(packet) != 20 + struct.unpack_from('!H', packet, 2)[0]:
        raise RuntimeError('Malformed TURN response')
    result, pos = {}, 20
    while pos < len(packet):
        if pos + 4 > len(packet):
            raise RuntimeError('Truncated TURN attribute header')
        kind, size = struct.unpack_from('!HH', packet, pos)
        if pos + 4 + size > len(packet):
            raise RuntimeError('Truncated TURN attribute')
        result[kind] = packet[pos + 4:pos + 4 + size]
        pos += 4 + size + (-size % 4)
    return result


def xor_address(address):
    ip, port = address
    return (struct.pack('!BBH', 0, 1, port ^ (MAGIC >> 16)) +
            bytes(a ^ b for a, b in zip(socket.inet_aton(ip), struct.pack('!I', MAGIC))))


class TurnProbe:
    def __init__(self, endpoint, account, transport='udp'):
        self.account = account
        self.transport = transport
        self.nonce = self.realm = self.key = None
        self.relay = None
        self.sock = None
        self.server = (endpoint['address'], endpoint['tls_port'] if transport == 'tls' else endpoint['port'])
        if transport == 'tls':
            cert = base64.b64decode(account['server_certificate'], validate=True)
            if not cert or len(cert) != account['server_certificate_data_size']:
                raise RuntimeError('Missing or incorrectly sized native TURN certificate')
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cadata=cert)
            raw = socket.create_connection(self.server, timeout=8)
            try:
                self.sock = context.wrap_socket(raw, server_hostname=self.server[0])
            except BaseException:
                raw.close()
                raise
            # Pin the endpoint to exactly the certificate sent to the native game.
            if self.sock.getpeercert(binary_form=True) != cert:
                self.sock.close()
                raise RuntimeError('TURN endpoint certificate differs from the native API certificate')
        elif transport == 'udp':
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.settimeout(8)
            self.sock.connect(self.server)
        else:
            raise ValueError('Unsupported TURN probe transport')

    def _read_exact(self, size):
        data = b''
        while len(data) < size:
            part = self.sock.recv(size - len(data))
            if not part:
                raise RuntimeError('TURN TLS connection closed')
            data += part
        return data

    def _receive(self):
        if self.transport == 'udp':
            return self.sock.recv(65535)
        head = self._read_exact(4)
        kind, size = struct.unpack('!HH', head)
        if kind & 0xC000 == 0x4000:
            return head + self._read_exact(size + (-size % 4))[:size]
        return head + self._read_exact(16 + size)

    def _send(self, packet):
        if self.transport == 'tls':
            self.sock.sendall(packet)
        else:
            self.sock.send(packet)

    def request(self, method, attrs=b'', authenticated=True):
        transaction = os.urandom(12)
        if authenticated:
            attrs += attribute(0x0006, self.account['id'].encode())
            attrs += attribute(0x0014, self.realm) + attribute(0x0015, self.nonce)
            header = struct.pack('!HHI12s', method, len(attrs) + 24, MAGIC, transaction)
            attrs += attribute(0x0008, hmac.new(self.key, header + attrs, hashlib.sha1).digest())
        self._send(struct.pack('!HHI12s', method, len(attrs), MAGIC, transaction) + attrs)
        answer = self._receive()
        if len(answer) < 20 or answer[8:20] != transaction:
            raise RuntimeError('Unexpected TURN transaction')
        return struct.unpack_from('!H', answer)[0], parse_attributes(answer)

    def allocate(self):
        attrs = attribute(0x0019, b'\x11\0\0\0')
        kind, fields = self.request(0x0003, attrs, authenticated=False)
        if kind != 0x0113 or fields.get(0x0009, b'')[2:4] != b'\x04\x01':
            raise RuntimeError('TURN did not issue a 401 authentication challenge')
        self.realm, self.nonce = fields[0x0014], fields[0x0015]
        self.key = hashlib.md5(self.account['id'].encode() + b':' + self.realm + b':' + self.account['pw'].encode()).digest()
        kind, fields = self.request(0x0003, attrs)
        if kind != 0x0103 or 0x0016 not in fields:
            raise RuntimeError('Authenticated TURN allocation failed')
        relay = fields[0x0016]
        if len(relay) != 8 or relay[1] != 1:
            raise RuntimeError('TURN probe requires an IPv4 relay')
        port = struct.unpack_from('!H', relay, 2)[0] ^ (MAGIC >> 16)
        ip = socket.inet_ntoa(bytes(a ^ b for a, b in zip(relay[4:8], struct.pack('!I', MAGIC))))
        self.relay = (ip, port)
        return {'authenticated_allocation': True, 'transport': self.transport,
                'relay_ip': ip, 'relay_port': port, 'certificate_verified': self.transport == 'tls'}

    def bind(self, peer, channel=0x4001):
        attrs = attribute(0x000C, struct.pack('!HH', channel, 0)) + attribute(0x0012, xor_address(peer))
        kind, _ = self.request(0x0009, attrs)
        if kind != 0x0109:
            raise RuntimeError('TURN channel bind failed')

    def send_data(self, data, channel=0x4001):
        packet = struct.pack('!HH', channel, len(data)) + data
        if self.transport == 'tls':
            packet += b'\0' * (-len(data) % 4)
        self._send(packet)

    def receive_data(self, channel=0x4001):
        packet = self._receive()
        actual, size = struct.unpack_from('!HH', packet)
        if actual != channel or len(packet) < 4 + size:
            raise RuntimeError('Unexpected TURN application-data frame')
        return packet[4:4 + size]

    def close(self):
        if self.sock is not None:
            try:
                if self.relay:
                    kind, _ = self.request(0x0004, attribute(0x000D, b'\0' * 4))
                    if kind != 0x0104:
                        raise RuntimeError('TURN release failed')
            finally:
                self.sock.close()
                self.sock = None


def check_turn(endpoint, account, transport='udp'):
    probe = TurnProbe(endpoint, account, transport)
    try:
        return probe.allocate()
    finally:
        probe.close()


def check_tls_relay(endpoint, first_account, second_account):
    clients = []
    try:
        for account in [first_account, second_account]:
            client = TurnProbe(endpoint, account, 'tls')
            clients.append(client)
            client.allocate()
        first, second = clients
        first.bind(second.relay)
        second.bind(first.relay)
        forward = b'Efootxi relay forward ' + os.urandom(17)
        first.send_data(forward)
        if second.receive_data() != forward:
            raise RuntimeError('Forward relay payload mismatch')
        backward = b'Efootxi relay backward ' + os.urandom(19)
        second.send_data(backward)
        if first.receive_data() != backward:
            raise RuntimeError('Backward relay payload mismatch')
        return {'two_tls_clients': True, 'channel_bind': True, 'bidirectional_data_verified': True}
    finally:
        for client in clients:
            try:
                client.close()
            except (OSError, RuntimeError):
                pass
