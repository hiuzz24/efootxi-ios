"""Synchronize Mbappé's persisted rule to its authenticated in-process word.

No remote process, executable page or arbitrary address is writable here. The
native hook defaults to E even if self-memory access is denied. A later manual
choice must report whether this exact native word was actually synchronized.
"""
from __future__ import annotations

import logging
import os
import struct
import threading
import time

import game_language
import live_condition_policy as policy

GETTER = 0x82B80F0
HOOK = bytes.fromhex('149b9014')
GETTER_BYTES = HOOK + bytes.fromhex(
    'f30b00f9fd030091f30300aaf539fe97bc230094a0010036f239fe971d029997'
    'b9230094e10313aabb2300941f040031480080520418457a0001801af30b40f9'
    'fd7bc2a8c0035fd6a0008052f30b40f9fd7bc2a8c0035fd6')
HELPER = 0xA6DED40
HELPER_BYTES = bytes.fromhex('08444092c90f96522900a0721f0109ebc1000054c8ffffd0080149b9'
                            '1f11007100919f1ac0035fd6fd7bbea9e2646f17')
HUIJSEN_HELPER = 0xB4A8000
HUIJSEN_HOOK = bytes.fromhex('c4bfc714')
HUIJSEN_HELPER_BYTES = bytes.fromhex('0844409249ec8d524900a0721f0109eb400000544bdbc817e0031f2ac0035fd6')
FIXED_CARD_HELPER_BYTES = bytes.fromhex(
    '286e80d20800a2f24822caf21f0008ebc001005448f49ed26800a2f24822caf21f0008eb20010054'
    '0844409249ec8d524900a0721f0109eb4000005441dbc817e0031f2ac0035fd660008052c0035fd6')
STATE = 0xA6D8900
logger = logging.getLogger(__name__)


class NativeStateWriter:
    def __init__(self):
        self.pid = os.getpid()
        self.fd = None
        self.base = 0
        self.retry_at = 0.0
        self.disabled = False
        self.reported_failure = False
        self.last_grade = None
        self.lock = threading.Lock()

    def _close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def _failure(self):
        if not self.reported_failure:
            logger.warning('EFOOTXI_LIVE_CONDITION native synchronization unavailable; '
                           'stored choice pending; native application is not confirmed')
            self.reported_failure = True

    def _initialize(self):
        with open('/proc/self/maps', encoding='utf-8') as stream:
            text = stream.read()
        self.base, image_ranges = game_language._image_maps(text)

        def check_executable(offset, length):
            start = self.base + offset
            if not any(a <= start and start + length <= b and 'r' in p and 'x' in p
                       for a, b, p, _, _ in image_ranges):
                raise ValueError('condition code outside the verified image')
            return start

        getter = check_executable(GETTER, len(GETTER_BYTES))
        helper = check_executable(HELPER, len(HELPER_BYTES))
        # ELF zero-filled BSS has an anonymous RW mapping. Accept only the
        # exact reserved word, never a path belonging to another mapped file.
        address = self.base + STATE
        writable = []
        for line in text.splitlines():
            fields = line.split(None, 5)
            if len(fields) < 5:
                continue
            left, right = (int(x,16) for x in fields[0].split('-'))
            path = fields[5] if len(fields) == 6 else ''
            if left <= address and address + 4 <= right:
                writable.append('r' in fields[1] and 'w' in fields[1] and 'x' not in fields[1]
                                and (not path or path.startswith('[anon:')
                                     or path.endswith('/libUE4.so')))
        if writable != [True] or address % 4:
            raise ValueError('condition state is not the reserved aligned RW word')
        self.fd = os.open('/proc/self/mem', os.O_RDWR | getattr(os,'O_CLOEXEC',0))
        code = os.pread(self.fd, len(GETTER_BYTES), getter)
        if code == HUIJSEN_HOOK + GETTER_BYTES[len(HOOK):]:
            fixed = check_executable(HUIJSEN_HELPER, len(FIXED_CARD_HELPER_BYTES))
            fixed_code = os.pread(self.fd, len(FIXED_CARD_HELPER_BYTES), fixed)
            if fixed_code != FIXED_CARD_HELPER_BYTES and not fixed_code.startswith(HUIJSEN_HELPER_BYTES):
                raise ValueError('condition hook preimage mismatch')
        elif code != GETTER_BYTES:
            raise ValueError('condition hook preimage mismatch')
        if os.pread(self.fd, len(HELPER_BYTES), helper) != HELPER_BYTES:
            raise ValueError('condition hook preimage mismatch')

    def write(self, grade):
        if type(grade) is not int or not 0 <= grade <= 4:
            raise ValueError('invalid native live-condition grade')
        with self.lock:
            if self.pid != os.getpid():
                self._close()
                self.pid = os.getpid()
                self.disabled = self.reported_failure = False
                self.retry_at = 0.0
                self.last_grade = None
            if self.disabled or (self.fd is None and time.monotonic() < self.retry_at):
                return False
            try:
                if self.fd is None:
                    self._initialize()
                if self.last_grade == grade:
                    return True
                raw = struct.pack('<I', grade)
                if os.pwrite(self.fd, raw, self.base + STATE) != 4:
                    raise OSError('short native condition write')
                if os.pread(self.fd, 4, self.base + STATE) != raw:
                    raise OSError('native condition readback differs')
                self.last_grade = grade
                logger.info('EFOOTXI_LIVE_CONDITION synchronized grade=%s', grade)
                return True
            except Exception as exc:
                self._close()
                self.last_grade = None
                self.disabled = isinstance(exc,(ValueError,PermissionError,AttributeError))
                self.retry_at = time.monotonic() + 10.0
                self._failure()
                return False


_writer = NativeStateWriter()


def synchronize(conn):
    """Read only committed SQL, called before commands and after startup install."""
    if conn.in_transaction:
        return False
    try:
        rule = policy.get_rule(conn, policy.KYLIAN_MBAPPE)
        return bool(rule is not None and _writer.write(rule['grade']))
    except Exception:
        _writer._failure()
        return False


def set_manual(conn, *, grade, request_id):
    result = policy.set_manual(conn, person=policy.KYLIAN_MBAPPE, grade=grade, request_id=request_id)
    applied = synchronize(conn)
    return dict(result, native_applied=applied,
                status='applied' if applied else 'stored-awaiting-native-synchronization')
