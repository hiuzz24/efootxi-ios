"""Read this process's verified native language setting, never the OS locale.

Addresses/preimages are bound to the shipped v1.4/v1.5 arm64 engine. An unknown
engine, unavailable self-memory, or unsupported language preserves saved meta.
No native function is executed and no process memory is written.
"""
from __future__ import annotations

import logging
import os
import struct
import threading
import time

GETTER = 0x822EC4C
GETTER_BYTES = bytes.fromhex('28c200b0005d4eb9c0035fd6')
CONVERTER = 0x822EC14
CONVERTER_BYTES = bytes.fromhex('0803805269ba00d029c13291087ca89b206968f8c0035fd6')
SETTING = 0x9A73E5C
TABLE = 0x997CCB0
CODES = ('eng', 'fra', 'ger', 'ita', 'spa', 'jpn', 'kor', 'chi', 'use',
         'pol', 'por', 'mex', 'rus', 'xxx', 'xxx', 'xxx', 'bra', 'tur',
         'zha', 'ara', 'ind', 'ags', 'chl', 'man', 'can', 'tha')
logger = logging.getLogger(__name__)


def _image_maps(text, *, allow_houdini=False):
    """Select one file-backed libUE4 image; unrelated readable memory is excluded."""
    rows = []
    for line in text.splitlines():
        parts = line.split(None, 5)
        if len(parts) != 6 or not parts[5].endswith('/libUE4.so'):
            continue
        start, end = (int(v, 16) for v in parts[0].split('-'))
        rows.append((start, end, parts[1], int(parts[2], 16), tuple(parts[3:])))
    bases = [r for r in rows if r[3] == 0 and 'r' in r[2]]
    if not bases:
        raise OSError('native image not loaded')
    if len(bases) != 1 or len({r[4] for r in rows}) != 1:
        raise ValueError('ambiguous native image')
    if not any('x' in r[2] for r in rows):
        # MuMu's ARM64 guest code is file-backed and read-only. Houdini
        # executes its translations in separate host code mappings.
        if not allow_houdini or not any(
                line.endswith(' /system/lib64/libhoudini.so') and 'x' in line.split()[1]
                for line in text.splitlines()):
            raise ValueError('native image has no executable mapping')
    return bases[0][0], rows


class NativeLanguageReader:
    def __init__(self):
        self.pid = os.getpid()
        self.fd = None
        self.base = 0
        self.ranges = []
        self.translated = False
        self.retry_at = 0.0
        self.disabled = False
        self.reported_failure = False
        self.lock = threading.Lock()

    def _failure(self):
        if not self.reported_failure:
            logger.info('EFOOTXI_LANGUAGE read unavailable; retaining saved language')
            self.reported_failure = True

    def _close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def _read(self, address, size, executable=False):
        if not any(a <= address and address + size <= b and 'r' in p
                   and (not executable or 'x' in p or self.translated and p == 'r--p')
                   for a, b, p, _, _ in self.ranges):
            raise ValueError('read outside the verified image')
        raw = os.pread(self.fd, size, address)
        if len(raw) != size:
            raise OSError('short native language read')
        return raw

    def _initialize(self):
        with open('/proc/self/maps', encoding='utf-8') as stream:
            self.base, self.ranges = _image_maps(stream.read(), allow_houdini=True)
        self.translated = not any('x' in row[2] for row in self.ranges)
        self.fd = os.open('/proc/self/mem', os.O_RDONLY | getattr(os, 'O_CLOEXEC', 0))
        for offset, expected in ((GETTER, GETTER_BYTES), (CONVERTER, CONVERTER_BYTES)):
            if self._read(self.base + offset, len(expected), True) != expected:
                raise ValueError('unsupported native language getter')
        raw = self._read(self.base + TABLE, len(CODES) * 24)
        for index, code in enumerate(CODES):
            pointer = struct.unpack_from('<Q', raw, index * 24)[0]
            if self._read(pointer, 4) != code.encode('ascii') + b'\0':
                raise ValueError('unsupported native language table')
        # Validate the setting range before caching the image. Later requests
        # perform only this bounded 4-byte read, with no maps scan or file hash.
        self._read(self.base + SETTING, 4)

    def read(self):
        with self.lock:
            if self.pid != os.getpid():
                self._close()
                self.pid = os.getpid()
                self.disabled = self.reported_failure = False
                self.retry_at = 0.0
            if self.disabled or (self.fd is None and time.monotonic() < self.retry_at):
                return None
            try:
                if self.fd is None:
                    self._initialize()
                index = struct.unpack('<I', self._read(self.base + SETTING, 4))[0]
                code = CODES[index] if index < len(CODES) else None
                if not code or code == 'xxx':
                    self._failure()
                    return None
                return code
            except Exception as exc:
                self._close()
                self.disabled = isinstance(exc, (ValueError, PermissionError, AttributeError))
                self.retry_at = time.monotonic() + 10.0
                self._failure()
                return None


_reader = NativeLanguageReader()
_sync_lock = threading.Lock()
_last_connection = None
_last_code = None


def synchronize(conn):
    """Run before a command's transaction; never commit/rollback someone else's work."""
    global _last_connection, _last_code
    timeout = None
    own_transaction = False
    try:
        code = _reader.read()
        if code is None:
            return
        with _sync_lock:
            if conn is _last_connection and code == _last_code:
                return
            if conn.in_transaction:
                return
            timeout = conn.execute('PRAGMA busy_timeout').fetchone()[0]
            conn.execute('PRAGMA busy_timeout=0')
            conn.execute('BEGIN IMMEDIATE')
            own_transaction = True
            row = conn.execute("SELECT value FROM meta WHERE key='game_language'").fetchone()
            changed = row is None or row[0] != code
            if changed:
                conn.execute("INSERT INTO meta(key,value) VALUES('game_language',?) "
                             'ON CONFLICT(key) DO UPDATE SET value=excluded.value', (code,))
            conn.commit()
            own_transaction = False
            _last_connection, _last_code = conn, code
            if changed:
                logger.info('EFOOTXI_LANGUAGE changed: %s', code)
    except Exception:
        if own_transaction:
            try:
                conn.rollback()
            except Exception:
                pass
        _reader._failure()
    finally:
        if timeout is not None:
            try:
                conn.execute('PRAGMA busy_timeout=' + str(int(timeout)))
            except Exception:
                pass
