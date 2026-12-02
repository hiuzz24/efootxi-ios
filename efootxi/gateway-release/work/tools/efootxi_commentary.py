"""A/B voice once per accepted match; duplicate replies retain that match's voice.

Requires the verified native cue-lookup patch and the dual-profile dt510 CPK.
No file relinking, no per-cue randomness, no sound-bank unloading in a match.
"""
import ctypes
import logging
import sys
import time

MODE_OFFSET = 0x0781FFE0
MARKER_OFFSET = 0x05D7C100
LOGGER = logging.getLogger(__name__)


def _set_native_voice(voice):
    if sys.platform not in ('ios', 'darwin'):
        return False
    lib = ctypes.CDLL(None)
    header = lib._dyld_get_image_header
    header.argtypes = [ctypes.c_uint32]
    header.restype = ctypes.c_void_p
    base = header(0)
    if not base or ctypes.string_at(base + MARKER_OFFSET, 8) != b'EFXBLV1\0':
        return False
    ctypes.c_uint32.from_address(base + MODE_OFFSET).value = voice
    return True


def on_reply(conn, command, request, response, native_setter=None):
    if command != 'CMD_START_GAME' or response.get('result') != 'NOERR':
        return None
    game_id = response.get('game_id') or request.get('game_id')
    if not game_id and isinstance(request.get('match_result'), dict):
        game_id = request['match_result'].get('game_id')
    if isinstance(game_id, bool) or not str(game_id or '').isdigit() or int(game_id) <= 0:
        LOGGER.warning('BLV: accepted start without game_id; retaining current voice')
        return None
    setter = native_setter or _set_native_voice
    key = str(int(game_id))
    conn.execute('SAVEPOINT efx_commentary_select')
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_commentary_matches('
                     'seq INTEGER PRIMARY KEY AUTOINCREMENT,game_id TEXT UNIQUE NOT NULL,'
                     'voice INTEGER NOT NULL CHECK(voice IN (0,1)),at INTEGER NOT NULL)')
        row = conn.execute('SELECT voice FROM efootxi_commentary_matches WHERE game_id=?', (key,)).fetchone()
        if row is None:
            last = conn.execute('SELECT voice FROM efootxi_commentary_matches ORDER BY seq DESC LIMIT 1').fetchone()
            voice = 0 if last is None else 1 - last[0]
        else:
            voice = row[0]
        if not setter(voice):
            conn.execute('ROLLBACK TO efx_commentary_select')
            conn.execute('RELEASE efx_commentary_select')
            LOGGER.error('BLV: native cue patch unavailable; match was not counted')
            return dict(active=False, reason='native_patch_unavailable')
        if row is None:
            conn.execute('INSERT INTO efootxi_commentary_matches(game_id,voice,at) VALUES(?,?,?)',
                         (key, voice, int(time.time())))
        conn.execute('RELEASE efx_commentary_select')
        result = dict(active=True, game_id=key, voice='A' if voice == 0 else 'B', duplicate=row is not None)
        LOGGER.info('BLV match voice: %s', result)
        return result
    except Exception:
        conn.execute('ROLLBACK TO efx_commentary_select')
        conn.execute('RELEASE efx_commentary_select')
        raise
