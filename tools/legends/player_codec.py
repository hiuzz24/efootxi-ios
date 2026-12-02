"""Player.bin (400-byte row) <-> owned-card 147-parameter codec, fitted on 6,293 native cards
(93.5% exact rows; stats 14..40 are 6-bit fields stored as value-40)."""
import json, sys
from pathlib import Path
from paths import EF
sys.path.insert(0, str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools'))
import native_overall
_C = json.loads((Path(__file__).parent / 'player_codec.json').read_text())
DEC = {int(k): v for k, v in _C['decoder'].items()}
SKILLS = {int(k): v for k, v in _C['skills'].items()}
GK = (16, 29, 30, 31, 32)
STATS = [i for i in range(14, 41) if i not in GK + (33,)]
def decode(row):
    v = int.from_bytes(row, 'little'); out = []
    for i in range(147):
        d = DEC[i]
        out.append(d[1] if d[0] == 'c' else ((v >> d[0]) & ((1 << d[1]) - 1)) + d[2])
    return out
def set_stat(row, i, value):
    o, w, c = DEC[i]; value -= c; assert 0 <= value < (1 << w), (i, value)
    v = int.from_bytes(row, 'little'); v = (v & ~(((1 << w) - 1) << o)) | (value << o)
    return v.to_bytes(len(row), 'little')
def boost(row, target=105, cap=103):
    """Raise outfield stats evenly (weak stats <60 by half) until the native base rating reaches target."""
    a = decode(row)
    if native_overall.rating(a) >= target: return row, 0
    for d in range(1, 64):
        b = list(a)
        for i in STATS: b[i] = min(cap, a[i] + (d if a[i] >= 60 else d // 2))
        if native_overall.rating(b) >= target: break
    for i in STATS: row = set_stat(row, i, b[i])
    assert decode(row)[14:41] == b[14:41]
    return row, d

def cap_rating(row, target=89, keep=(40,), floor=40):
    """Lower outfield stats evenly (weak stats <60 by half) until the native base rating is at most target.
    Stats in keep (Stamina) are left as they are. Rows already at or below target are unchanged."""
    a = decode(row)
    if native_overall.rating(a) <= target: return row, 0
    idx = [i for i in STATS if i not in keep]
    for d in range(1, 64):
        b = list(a)
        for i in idx: b[i] = max(floor, a[i] - (d if a[i] >= 60 else d // 2))
        if native_overall.rating(b) <= target: break
    for i in idx: row = set_stat(row, i, b[i])
    assert decode(row)[14:41] == b[14:41]
    return row, -d
