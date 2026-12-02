"""Persist per-card Live Update A-E and publish it to the native form lookup.

The native adapter falls through to the original game logic for unselected IDs.
The separate player parameter 49 is deliberately not involved here.
"""
from contextlib import contextmanager
import ctypes
import hashlib
import json
import logging
import struct
import sys
import threading

REPAIR_BUILD = 'EFX-20261028-R2'
META_KEY = 'efootxi-player-live-forms-v2'
FORM_RANK = {'A': 4, 'B': 3, 'C': 2, 'D': 1, 'E': 0}
RANK_FORM = {value: key for key, value in FORM_RANK.items()}
PATCH_OFFSET = 0x05D7E000
SLOT_OFFSET = 0x0781FFD0
MAX_FORMS = 60000

ADAPTER_SHA256 = '7b9756cec658f779a5813c5542eb041dccabb4b5772be222a6b538a0612a28b2'
NATIVE_HOOKS = {
    0x4bc9568: b'\xdb\xd2F\x14',
    0x47e8658: b'\xa8VV\x14',
    0xedca04: b'\xcb\x85:\x15',
}
LOGGER = logging.getLogger(__name__)
_backend = None
_lock = threading.RLock()


def card_id(value):
    if isinstance(value, bool):
        raise ValueError('ID thẻ không hợp lệ')
    result = int(value)
    if str(result) != str(value) or not 0 < result <= (1 << 63) - 1:
        raise ValueError('ID thẻ không hợp lệ')
    return str(result)


def read_choices(conn):
    row = conn.execute('SELECT value FROM meta WHERE key=?', (META_KEY,)).fetchone()
    choices = json.loads(row[0]) if row else {}
    if not isinstance(choices, dict) or len(choices) > MAX_FORMS:
        raise ValueError('Dữ liệu phong độ A–E không hợp lệ')
    for key, form in choices.items():
        if card_id(key) != key or not isinstance(form, str) or form not in FORM_RANK:
            raise ValueError('Dữ liệu phong độ A–E không hợp lệ')
    return choices


def snapshot(choices):
    ordered = sorted((int(key), FORM_RANK[value]) for key, value in choices.items())
    return struct.pack('<QQ', len(ordered), 2) + b''.join(
        struct.pack('<QII', key, rank, 0) for key, rank in ordered)


class NativeBackend:
    def __init__(self):
        if sys.platform not in ('ios', 'darwin'):
            raise RuntimeError('Bản vá phong độ native chỉ hoạt động trong game iOS')
        lib = ctypes.CDLL(None)
        header = lib._dyld_get_image_header
        header.argtypes, header.restype = [ctypes.c_uint32], ctypes.c_void_p
        self.base = header(0)
        if not self.base or ctypes.string_at(self.base, 4) != b'\xcf\xfa\xed\xfe':
            raise RuntimeError('Không nhận diện được game iOS')
        header_data = ctypes.string_at(self.base, 32)
        _, cpu, _, _, commands, command_bytes, _, _ = struct.unpack('<8I', header_data)
        if cpu != 0x100000c or not 0 < commands <= 128 or not 0 < command_bytes <= 16384:
            raise RuntimeError('Game không đúng bản ARM64 được hỗ trợ')
        load_commands = ctypes.string_at(self.base + 32, command_bytes)
        position, segments = 0, {}
        for _ in range(commands):
            command, size = struct.unpack_from('<II', load_commands, position)
            if size < 8 or position + size > len(load_commands):
                raise RuntimeError('Cấu trúc game không hợp lệ')
            if command == 0x19:
                name, address, length = struct.unpack_from('<16sQQ', load_commands, position + 8)
                segments[name.rstrip(b'\0')] = (address, length)
            position += size
        text, text_size = segments.get(b'__TEXT', (0, 0))
        data, data_size = segments.get(b'__DATA', (0, 0))
        if (text_size < PATCH_OFFSET + 4096
                or not data <= text + SLOT_OFFSET < text + SLOT_OFFSET + 16 <= data + data_size):
            raise RuntimeError('Game không có vùng bản vá Form A–E')
        marker = ctypes.string_at(self.base + PATCH_OFFSET, 32)
        if marker[:8] != b'EFXFORM2':
            raise RuntimeError('Thiếu bản vá Form A–E trong IPA; hãy dùng bản IPA mới')
        revision, lookup, publish, size, slot = struct.unpack('<IIIIQ', marker[8:])
        if (revision != 2 or slot != SLOT_OFFSET or not 0 < size <= 4096 - 32
                or not PATCH_OFFSET + 32 <= lookup < PATCH_OFFSET + 32 + size
                or not PATCH_OFFSET + 32 <= publish < PATCH_OFFSET + 32 + size):
            raise RuntimeError('Bản vá Form A–E không đúng phiên bản')
        # Filled by the patch builder; validates both adapter and its three entry points.
        if hashlib.sha256(ctypes.string_at(self.base + PATCH_OFFSET, 32 + size)).hexdigest() != ADAPTER_SHA256:
            raise RuntimeError('Bản vá Form A–E bị thay đổi hoặc không tương thích')
        for offset, expected in NATIVE_HOOKS.items():
            if ctypes.string_at(self.base + offset, len(expected)) != expected:
                raise RuntimeError('Điểm đọc phong độ của game chưa được cập nhật')
        self._publish = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(self.base + publish)
        self._get = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint64)(self.base + 0x04BC9568)
        self._snapshot = None

    def publish(self, choices):
        data = ctypes.create_string_buffer(snapshot(choices))
        # Native release-store + reader quiescence makes replacing/freeing the
        # previous immutable snapshot safe while the UI reads it on another thread.
        self._publish(ctypes.addressof(data))
        self._snapshot = data

    def get(self, pid):
        return self._get(int(pid))


def native():
    global _backend
    if _backend is None:
        _backend = NativeBackend()
    return _backend


def current_form(conn, pid):
    pid = card_id(pid)
    choices = read_choices(conn)
    if pid in choices:
        return choices[pid]
    try:
        return RANK_FORM.get(native().get(pid))
    except RuntimeError:
        LOGGER.warning('Native Live Update form unavailable', exc_info=True)
        return None


@contextmanager
def edit(conn, pid, form):
    """Commit the player edit, persisted choice and native snapshot together."""
    pid = card_id(pid)
    if not isinstance(form, str) or form.strip().upper() not in FORM_RANK:
        raise ValueError('Phong độ phải là A, B, C, D hoặc E')
    form = form.strip().upper()
    with _lock:
        backend = native()  # Preflight the native adapter before writing anything.
        previous = read_choices(conn)
        updated = dict(previous, **{pid: form})
        if len(updated) > MAX_FORMS:
            raise ValueError('Đã đạt giới hạn số thẻ chỉnh phong độ')
        try:
            with conn:
                conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)',
                             (META_KEY, json.dumps(updated, separators=(',', ':'))))
                yield form
                backend.publish(updated)
        except BaseException:
            try:
                backend.publish(previous)
            except Exception:
                LOGGER.exception('Could not restore previous native form snapshot')
            raise


def sync(conn, strict=False):
    with _lock:
        try:
            choices = read_choices(conn)
            native().publish(choices)
            return dict(active=True, cards=len(choices))
        except Exception as exc:
            if strict:
                raise
            LOGGER.exception('Live Update form restoration failed')
            return dict(active=False, error=str(exc))
