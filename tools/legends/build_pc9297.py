"""Build pc9297_mobile_ios from 73efootball V16 legends-v10 (pc3700_mobile_and), adding ONLY packages that no
container of the game or of this build already has (base pc3700 and the other base/extra containers are
compared by full path). Textures -> BGRA8 (iOS), face maps capped at 1024 to keep memory low.
Inputs: D:\\Telegram\\v16-pack\\pc3700_mobile_and.utoc/.ucas, D:\\Efootxi2027-iOS\\review\\utoc-goc\\*.utoc (lay_utoc_goc.bat),
        livedata-extra\\*.utoc, stage\\...\\efootxi\\livedata\\*.utoc.  Output: livedata-extra\\pc9297_mobile_ios.*"""
import glob, os, re, shutil, subprocess, sys, json
from paths import *
from make_extra_pak import Toc
sys.path.insert(0, str(EF / 'modkit'))
import efootxi_modkit as mk, mip_trim

V = Toc(str(TG / 'v16-pack' / 'pc3700_mobile_and.utoc'))
def full(t, rel): return os.path.normpath((t.mount + rel).replace('../../../', '')).replace('\\', '/').lower()
have = set()
others = glob.glob(str(EF / 'review' / 'utoc-goc' / '*.utoc')) + glob.glob(str(LX / '*.utoc')) + \
         glob.glob(str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata' / '*.utoc'))
assert any('pc3700' in o for o in others), 'chay lay_utoc_goc.bat truoc'
for o in others:
    if 'pc9297' in o: continue
    try: t = Toc(o)
    except Exception: continue
    have |= {full(t, r) for r in t.files}
new = [r for r in V.files if full(V, r) not in have]
src = EF / 'review' / 'pc9297-src'; shutil.rmtree(src, ignore_errors=True)
for rel in new:
    d = V.read(V.files[rel]); pkg = mk.package_name(d)
    if re.search(rb'PF_[A-Z0-9_]+\x00', d):
        d, _ = mk.to_bgra8(d); d, _ = mip_trim.trim(d, 1024)
    p = src / (pkg[len('/Game/Assets/'):] + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
# Card art (Variation2022 _ / _l) for the 9 cards: the game shows real per-card files, a filenameConv alias to a
# player thumbnail stays blank on iOS. Same method as build_art.py (Gemini pc9294 BGRA8 template, renamed + repixeled).
import struct as _st, texture_port, texture2ddecoder
from PIL import Image
from zenpkg import info, hname, objhash
GEM = Toc(str(GEM9294)); V22 = 'ui/Data/Thumbnail/Player/Variation2022/'; T = '89136409121480'
def _gem(n): return GEM.read(GEM.files[V22 + n + '.uasset'])
def _rename(b, old, new):
    # A longer id (15 digits) grows the name map; the padding before the name hashes absorbs it
    # (export data offsets are relative to the cooked header and do not move).
    s, names, hs, ex = info(b); b = bytearray(b); ob, nb = old.encode(), new.encode()
    seg = bytes(b[s['NamesOff']:s['NamesOff'] + s['NamesSize']]); assert seg.count(ob) == 2
    names2 = [x.replace(old, new) for x in names]
    seg2 = b''.join(_st.pack('>H', len(x)) + x.encode('latin1') for x in names2)
    assert all(len(x) < 0x8000 and x.isascii() for x in names2)
    room = s['HashesOff'] - s['NamesOff']
    shift = 0 if len(seg2) <= room else -(-(len(seg2) - room) // 8) * 8   # keep the hashes 8-aligned
    b[s['NamesOff']:s['HashesOff']] = seg2 + bytes(room + shift - len(seg2))
    _st.pack_into('<i', b, 28, len(seg2))   # NamesSize
    if shift:   # header sections after the name map move; export data offsets are cooked-header relative
        for at in (32, 40, 44, 48, 52):     # HashesOff, ImportOff, ExportOff, BundlesOff, GraphOff
            _st.pack_into('<i', b, at, _st.unpack_from('<i', b, at)[0] + shift)
    s, names3, _, ex = info(bytes(b)); assert names3 == names2
    for i, x in enumerate(names2): _st.pack_into('<Q', b, s['HashesOff'] + 8 + 8 * i, hname(x))
    pkg = names2[s['Name'] & 0xffffffff]; assert pkg.endswith(new)
    for e in ex:
        if e['gii'] != 0xffffffffffffffff:
            _st.pack_into('<Q', b, e['pos'] + 56, objhash(pkg + '.' + names2[e['name']]) | (e['gii'] & (3 << 62)))
    assert ob not in b
    return bytes(b)
def _repixel(b, img):
    t = texture_port.parse(b); assert t['format'] == 'PF_B8G8R8A8'; out = bytearray(b)
    for m in t['mips']:
        raw = img.convert('RGBA').resize((m['x'], m['y']), Image.LANCZOS).tobytes('raw', 'BGRA')
        p = m['start'] + 24; assert len(raw) == len(m['data']); out[p:p + len(raw)] = raw
    return bytes(out)
def _image(rel):
    t = mk.tex_parse(V.read(V.files[rel])); m = t['mips'][0]; assert t['fmt'] == 'PF_B8G8R8A8'
    return Image.frombytes('RGBA', (m['x'], m['y']), m['data'], 'raw', 'BGRA')
ART = {'89136409140225': 'character/RealFace/56321', '89136409140226': 'character/RealFace/56322',
       '89136409140227': 'character/RealFace/56323', '89136409140229': 'character/RealFace/56325',
       '89136409140230': 'character/RealFace/56326', '89136409123906': 'ui/Data/Thumbnail/Player/9500010',
       '89136409091233': 'ui/Data/Thumbnail/Player/9500012',
       '89136418985309': 'ui/Data/Thumbnail/Player/9500013'}
vrel = {r.split('Content/Assets/', 1)[-1][:-7]: r for r in V.files}
for cid, base in ART.items():
    assert full(V, V22 + cid + '_.uasset') not in have, cid + ' da co anh the'
    for suf, img in (('_', _image(vrel[base + '_'])), ('_l', _image(vrel[base + 'f']))):
        d = _repixel(_rename(_gem(T + suf), T + suf, cid + suf), img)
        p = src / (V22 + cid + suf + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
# Card background layers (<class>[_<variation>]_<layer>_<id>_): the 9 cards have none, so the card shows no
# background. Each gets the Big Time set R9 uses in pc9294 (m01 background, f01 base); the f09 date line is
# left transparent. The class code follows the id: 0x51 -> 0501; Neymar 0x10 var 2 -> 0100_2 (as base PSG 19-20)
# plus the plain 0100 names.
def _bg_names(cid):
    x = int(cid); cls = (x >> 40) & 0xff; var = (x >> 28) & 0xfff
    code = '%02d%02d' % (cls >> 4, cls & 15)
    out = [code]
    if cls == 0x10: out.insert(0, code + '_%d' % var)
    return out
BG = 0
for cid in ART:
    for code in _bg_names(cid):
        for layer, tl in (('m01', 'm01'), ('m03', 'm01'), ('f01', 'f01'), ('f09', 'f09')):
            if layer == 'm03' and not code.startswith('0100'):
                continue
            name = '%s_%s_%s_' % (code, layer, cid)
            assert full(V, V22 + name + '.uasset') not in have, name
            told = '0501_%s_%s_' % (tl, T)
            d = _rename(_gem(told), told, name)
            if layer == 'f09':
                t = texture_port.parse(d); d = _repixel(d, Image.new('RGBA', (t['mips'][0]['x'], t['mips'][0]['y']), (0, 0, 0, 0)))
            p = src / (V22 + name + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d); BG += 1
# Neymar Jr (580542676376992 = 0x210002_0009da0, white hair PSG 19-20): icon, card art and background are the base
# game's own PSG 19-20 Legendary set (299067699666336, pc1001; same id length), renamed to this id, BGRA8.
NEY, NEYB = '580542676376992', '299067699666336'
for f in sorted((SOURCES / 'neymar_psg').glob('*.uasset')):
    d = f.read_bytes()
    if re.search(rb'PF_[A-Z0-9_]+\x00', d):
        d, _ = mk.to_bgra8(d)
    old = f.stem; newn = old.replace(NEYB, NEY)
    d = _rename(d, old, newn)
    p = src / (V22 + newn + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
# Pogba Big Time (89136409128927, Juventus art with a bleached top): the id makes the game load
# SK_45023ep01v0283_Face first (class 0x51, variation 0x11b), so that face is a copy of the base Pogba head
# (pc3700 / pc3611, sources/pogba45023) whose hair material points at a blond-tinted copy of his hair texture.
# Base Pogba (45023) and every other Pogba card keep the black hair.
from zenclone import clone
POG = SOURCES / 'pogba45023'; PV = 'SK_45023ep01v0283_Face'
PREN = {'SK_45023_Face': PV, 'MI_45023_Head_Hair_HQ': 'MI_45023ep01v0283_Head_Hair_HQ',
        'MI_45023_Head_Hair_MQ': 'MI_45023ep01v0283_Head_Hair_MQ', 'T_45023_Hair_D': 'T_45023ep01v0283_Hair_D'}
def _blond(img):
    px = img.load()
    for y in range(img.height):
        for x in range(img.width):
            r, g, b_, a = px[x, y]
            l = min(1.0, (0.3 * r + 0.59 * g + 0.11 * b_) / 255 * 2.2)
            px[x, y] = (int(185 + 65 * l), int(148 + 77 * l), int(62 + 78 * l), a)
    return img
RF = 'character/RealFace/'
for f in ('SK_45023_Face', 'MI_45023_Head_Hair_HQ', 'MI_45023_Head_Hair_MQ'):
    d, pkg, hit = clone((POG / (f + '.uasset')).read_bytes(), PREN)
    assert hit['imports'] == hit['graph'] == (2 if f.startswith('SK') else 1), (f, hit)
    p = src / (RF + PREN[f] + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
th, _ = mk.to_bgra8((POG / 'T_45023_Hair_D.uasset').read_bytes(), (POG / 'T_45023_Hair_D.ubulk').read_bytes())
th, _, _ = clone(th, PREN)
t0 = texture_port.parse(th); m0 = t0['mips'][0]
top = _blond(Image.frombytes('RGBA', (m0['x'], m0['y']), bytes(m0['data']), 'raw', 'BGRA'))
th = _repixel(th, top)
(src / (RF + 'T_45023ep01v0283_Hair_D.uasset')).write_bytes(th)
# Zidane (9901397): the head in pc9291 is not his; V16's own Zidane head (SK + 2 MI + 3 textures) replaces it.
ZID = [r for r in V.files if re.search(r'RealFace/(SK|MI|T)_9901397_', r)]
assert len(ZID) == 6, ZID
for rel in ZID:
    d = V.read(V.files[rel]); pkg = mk.package_name(d)
    if re.search(rb'PF_[A-Z0-9_]+\x00', d):
        d, _ = mk.to_bgra8(d); d, _ = mip_trim.trim(d, 1024)
    p = src / (pkg[len('/Game/Assets/'):] + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9297'], check=True)
print(json.dumps({'new_packages': len(new), 'card_art': 2 * len(ART), 'card_backgrounds': BG, 'neymar_psg_set': 6, 'pogba_blond': 4, 'zidane_head': len(ZID),
                  'skipped_existing': len(V.files) - len(new)}))
