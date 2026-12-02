"""Build the merged dt870_mobile_ios.cpk (15 custom legend cards + 76 v1.4.0 cards).
Preserves Stamina 99 for mod legends, ratings cap for NoBuff, era-appropriate ages and labels.
"""
import sys, os, struct, zlib, hashlib, json
from paths import *
from merge_cpk import read_cpk, encode_utf
from repair_ios_tables import repair_cpk_bytes
from wes import unpack_wesys

SRC = dict(base=str(BASE_DT870))
def table(files, name):
    for (d, f), (row, p) in files.items():
        if f == name:
            return (d, f), row, p, (unpack_wesys(p) if p[3:8] == b'WESYS' else p)

OUT = str(LX / 'dt870_mobile_ios.cpk')
base_bytes = open(SRC['base'], 'rb').read()
H, HS, TS, FILES = read_cpk(base_bytes)
def tb(files, name): return table(files, name)[3]
def rows(raw, n, ko): return {struct.unpack_from('<Q', raw, i + ko)[0]: raw[i:i + n] for i in range(0, len(raw), n)}

R9BT, ZZBT, R9EP, HEN, CR, PG = 0x5111b00092c8, 0x5111b0971555, 0x5013e00092c8, 0x5013e000dc01, 0x5111b00011aa, 0x5111b000afdf

# 1. 15 custom mod legends
SROWS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sources', 'legend_rows.json')))
pick = lambda t: {int(k): bytes.fromhex(v) for k, v in SROWS[t].items()}
bp = tb(FILES, 'Player.bin'); ba = tb(FILES, 'PlayerAppearance.bin'); bv = tb(FILES, 'PlayerVariationDetail.bin')
newP = pick('Player'); newA = pick('Appearance'); newV = pick('VariationDetail')
assert set(newP) == set(newA) == set(newV) and {R9BT, ZZBT, R9EP, HEN, CR, PG} <= set(newP)

def insert_sorted(raw, n, ko, new):
    d = rows(raw, n, ko); assert not set(new) & set(d), 'id clash'
    d.update(new); return b''.join(d[k] for k in sorted(d))

import player_codec
BOOST = {}
from legend_profiles import PROFILES
for k, profile in PROFILES.items():
    if k not in newP: continue
    for i, v in profile.items(): newP[k] = player_codec.set_stat(newP[k], i, v)
    assert all(player_codec.decode(newP[k])[i] == v for i, v in profile.items())

# Default stats (24 Oct): no boost. A legend's base rating is at most that of the strongest official Big Time
# cards (Messi BT 89, the best Epic is 90); profiles keep their shape, cards below stay as they are. Only Stamina is
# high (99) for the added legends.
STAMINA, TOP = 99, 89
# DIY cards (tools/diy/build_diy.py) keep the abilities written in diy_cards.json: no stamina/cap rewrite.
_diy = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sources', 'diy_built.json')
DIY_IDS = {int(v['id']) for v in json.load(open(_diy, encoding='utf-8'))['cards'].values()} if os.path.exists(_diy) else set()
for k in list(newP):
    if k in DIY_IDS:
        continue
    newP[k] = player_codec.set_stat(newP[k], 40, STAMINA)
    newP[k], BOOST[hex(k)] = player_codec.cap_rating(newP[k], TOP)
    assert player_codec.decode(newP[k])[40] == STAMINA
print('stamina', STAMINA, 'rating cap', TOP, BOOST)

# Card-era ages (Player row bit 536, 6 bits, value = age - 10) and subtitles (PlayerVariationDetail +12)
AGES = {
    0x5111b00092c8: 21, 0x5013e00092c8: 21, 0x5111b0971555: 29, 0x5013e000dc01: 28, 0x5111b000dc01: 28,
    0x5111b00011aa: 23, 0x5111b000dc02: 23, 0x5111b000dc03: 33, 0x5111b000afdf: 22, 0x5111b000dc05: 22,
    0x5111b000dc06: 29, 0x5111b0009c42: 27, 0x2100020009da0: 27, 0x5111b0001ca1: 28, 0x5111b097155d: 26
}
LABELS = {
    0x5111b000dc03: 'Big Time Real Madrid 3 Apr 2018', 0x5111b000dc05: 'Big Time Juventus 15-16',
    0x5111b000dc06: 'Big Time Bayern 25 May 2013', 0x5111b0009c42: 'Big Time Bayern 22 Sep 2015',
    0x2100020009da0: 'Big Time PSG 19-20', 0x5111b0001ca1: 'Big Time Real Madrid 24 May 2014',
    0x5111b097155d: 'Big Time Shanghai Port 2018', 0x5111b000dc02: 'Big Time Manchester United 07-08'
}
for k, age in AGES.items():
    if k not in newP: continue
    v = int.from_bytes(newP[k], 'little'); v = (v & ~(63 << 536)) | ((age - 10) << 536); newP[k] = v.to_bytes(400, 'little')
    assert ((int.from_bytes(newP[k], 'little') >> 536) & 63) + 10 == age
for k, label in LABELS.items():
    if k not in newV: continue
    b = bytearray(newV[k]); t = label.encode(); assert len(t) < 100
    b[12:168] = t + bytes(156 - len(t)); newV[k] = bytes(b)
print('ages', len(AGES), 'labels', len(LABELS))

# 2. 76 cards from v1.4.0
V14 = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sources', 'v14_rows.json')))
v14P = {int(k): bytes.fromhex(v) for k, v in V14['Player'].items()}
v14A = {int(k): bytes.fromhex(v) for k, v in V14['Appearance'].items()}
v14V = {int(k): bytes.fromhex(v) for k, v in V14['VariationDetail'].items()}
v14SK = {int(k): bytes.fromhex(v) for k, v in V14['VariationPrSkill'].items()}
v14BT = {int(k): bytes.fromhex(v) for k, v in V14['Boots'].items()}

# Set Stamina 99 for the 11 DIY Big Time cards from v14
DIY_11 = {89064468641700, 89138019701162, 89138019736642, 89138019956641, 89138019956642,
          89138019956741, 89138019956841, 89138019957041, 89327535389177, 89327803698671, 90133915245911}
for k in DIY_11:
    if k in v14P:
        v14P[k] = player_codec.set_stat(v14P[k], 40, STAMINA)

allP = dict(newP); allP.update(v14P)
allA = dict(newA); allA.update(v14A)
allV = dict(newV); allV.update(v14V)

# Keep the shared native table consistent with the runtime card definitions.
from v14_boosters import initial_for
for k in v14P:
    initial = initial_for(k, player_codec.decode(allP[k])[0])
    for slot in (0, 1):
        allP[k] = player_codec.set_stat(allP[k], 144 + slot, initial[slot])
    assert player_codec.decode(allP[k])[144:147] == initial

newPlayer = insert_sorted(bp, 400, 8, allP)
newApp = insert_sorted(ba, 64, 0, allA)
newVD = insert_sorted(bv, 168, 0, allV)

bsk = tb(FILES, 'PlayerVariationPrSkill.bin')
newSK = insert_sorted(bsk, 16, 0, v14SK)

bbt = tb(FILES, 'BootsList.bin')
newBT = insert_sorted(bbt, 16, 0, v14BT)

bwk = tb(FILES, 'PlayerWeekly.bin')
newWK = bwk + bytes.fromhex(V14['Weekly'])

bpb = tb(FILES, 'PlayerBooster.bin')
newPB = bpb + b''.join(bytes.fromhex(r) for r in V14['Booster'])

def _xor(payload, compressed, size):
    payload = bytearray(payload); x, y, z = 0xed5b2960, 0x4a523b4e, 0xf3a31bad; w = (compressed | size << 16) & 0xffffffff
    for p in range(0, compressed // 4 * 4, 4):
        t = (x ^ x << 11) & 0xffffffff; x, y, z = y, z, w; w = (w ^ w >> 19 ^ t ^ t >> 8) & 0xffffffff
        struct.pack_into('<I', payload, p, struct.unpack_from('<I', payload, p)[0] ^ w)
    return bytes(payload)

def wes(raw):
    c = zlib.compress(raw, 9); out = b'\xff\x22\x83WESYS' + struct.pack('<II', len(c), len(raw)) + _xor(c, len(c), len(raw))
    assert unpack_wesys(out) == raw
    return out

conv = tb(FILES, 'filenameConvTable.csv')
cr, pg, crs, ms = str(CR), str(PG), '89138556572074', '89136409091415'
alias = ([] if codex_ready(cr) else [(cr + '_', crs + '_'), (cr + '_l', crs + '_l')]) + [(f'0501_{t}_{cr}_', f'0501_{t}_{crs}_') for t in ('f01', 'f09', 'm01')]
alias += ([] if codex_ready(pg) else [(pg + '_', '105799003189215_'), (pg + '_l', '105799003189215_l')]) + [(f'0501_{t}_{pg}_', f'0501_{t}_{ms}_') for t in ('f01', 'f09', 'm01')]
before = {l.split(b',')[0] for l in conv.split(b'\r\n')}
assert not any(a.encode() in before for a, _ in alias)

_lc = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sources', 'legend_conv.json')
for _l in (json.load(open(_lc)) if os.path.exists(_lc) else []):
    _a, _b = _l.split(',')
    if _a.encode() not in before and all(_a != x for x, _ in alias):
        alias.append((_a, _b))

for l in V14['filenameConvTable']:
    a, b = l.split(',')
    if a.encode() not in before and all(a != x for x, _ in alias):
        alias.append((a, b))

newConv = conv + b''.join(f'{a},{b}\r\n'.encode() for a, b in alias)

rep = {
    'filenameConvTable.csv': newConv,
    'Player.bin': newPlayer,
    'PlayerAppearance.bin': newApp,
    'PlayerVariationDetail.bin': newVD,
    'PlayerVariationPrSkill.bin': newSK,
    'BootsList.bin': newBT,
    'PlayerWeekly.bin': newWK,
    'PlayerBooster.bin': newPB
}

import cpk_like_base
replace = {key: wes(rep[key[1]]) for key in FILES if key[1] in rep}
assert len(replace) == len(rep)

fixed = cpk_like_base.rebuild(base_bytes, replace)
repairs = []
_, _, _, V = read_cpk(fixed)
assert set(V) == set(FILES)
_H = read_cpk(fixed)[0]; _n = struct.unpack_from('<Q', fixed, _H['TocOffset'] + 8)[0]
from cpk_toc import utf_table
_full = [((r['DirName'] or '') + '/' + r['FileName']).lstrip('/') for r in utf_table(fixed[_H['TocOffset'] + 16:_H['TocOffset'] + 16 + _n])]
assert _full == sorted(_full), 'TOC not sorted by full path'
_b = read_cpk(base_bytes)[0]; _bn = struct.unpack_from('<Q', base_bytes, _b['TocOffset'] + 8)[0]
_bfull = [((r['DirName'] or '') + '/' + r['FileName']).lstrip('/') for r in utf_table(base_bytes[_b['TocOffset'] + 16:_b['TocOffset'] + 16 + _bn])]
assert _full == _bfull, 'TOC order differs from base'

for key in FILES:
    want = rep.get(key[1])
    got = V[key][1]; got = unpack_wesys(got) if got[3:8] == b'WESYS' else got
    if want is not None: assert got == want, key
    elif key[1] not in {r['table'] for r in repairs}:
        o = FILES[key][1]; assert V[key][1] == o, key

open(OUT, 'wb').write(fixed)
print(json.dumps(dict(out=OUT, size=len(fixed), sha256=hashlib.sha256(fixed).hexdigest(),
  players=len(newPlayer) // 400, app=len(newApp) // 64, vd=len(newVD) // 168), indent=1))
