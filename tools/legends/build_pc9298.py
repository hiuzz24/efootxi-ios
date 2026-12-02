"""Build pc9298_mobile_ios: card art + Big Time card backgrounds for the 6 73efootball V17 legends-v10 cards
(sources/v17_cards.json). Same method as build_pc9297.py: Gemini pc9294 BGRA8 templates renamed to the card id and
repixeled with V17's own art (ui/Data/Thumbnail/Player/95000xx '_' head -> <id>_, 'f' full -> <id>_l).
No face packages are needed (see add_v17_legends.py). Only packages no container of the game/build has are written.
Usage: python build_pc9298.py <path to V17 legends-v10 pc3700_mobile_and.utoc>"""
import glob, os, re, shutil, subprocess, sys, json, struct as _st
from paths import *
from make_extra_pak import Toc
sys.path.insert(0, str(EF / 'modkit'))
import efootxi_modkit as mk, texture_port
from PIL import Image
from zenpkg import info, hname, objhash

V = Toc(sys.argv[1] if len(sys.argv) > 1 else str(TG / 'v17-pack' / 'pc3700_mobile_and.utoc'))
CARDS = json.loads((SOURCES / 'v17_cards.json').read_text())
def full(t, rel): return os.path.normpath((t.mount + rel).replace('../../../', '')).replace('\\', '/').lower()
have = set()
for o in glob.glob(str(EF / 'review' / 'utoc-goc' / '*.utoc')) + glob.glob(str(LX / '*.utoc')) + \
         glob.glob(str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata' / '*.utoc')):
    if 'pc9298' in o: continue
    try: t = Toc(o)
    except Exception: continue
    have |= {full(t, r) for r in t.files}
GEM = Toc(str(GEM9294)); V22 = 'ui/Data/Thumbnail/Player/Variation2022/'; T = '89136409121480'
def _gem(n): return GEM.read(GEM.files[V22 + n + '.uasset'])
def _rename(b, old, new):
    s, names, hs, ex = info(b); b = bytearray(b); ob = old.encode()
    seg = bytes(b[s['NamesOff']:s['NamesOff'] + s['NamesSize']]); assert seg.count(ob) == 2
    names2 = [x.replace(old, new) for x in names]
    seg2 = b''.join(_st.pack('>H', len(x)) + x.encode('latin1') for x in names2)
    room = s['HashesOff'] - s['NamesOff']
    shift = 0 if len(seg2) <= room else -(-(len(seg2) - room) // 8) * 8
    b[s['NamesOff']:s['HashesOff']] = seg2 + bytes(room + shift - len(seg2))
    _st.pack_into('<i', b, 28, len(seg2))
    if shift:
        for at in (32, 40, 44, 48, 52):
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
vrel = {r.split('Content/Assets/', 1)[-1][:-7]: r for r in V.files}
def _image(rel):
    t = mk.tex_parse(V.read(V.files[vrel[rel]])); m = t['mips'][0]; assert t['fmt'] == 'PF_B8G8R8A8'
    return Image.frombytes('RGBA', (m['x'], m['y']), bytes(m['data']), 'raw', 'BGRA')
def _bg_names(cid):
    x = int(cid); cls = (x >> 40) & 0xff; var = (x >> 28) & 0xfff
    code = '%02d%02d' % (cls >> 4, cls & 15)
    out = [code]
    if cls == 0x10: out.insert(0, code + '_%d' % var)
    return out
src = EF / 'review' / 'pc9298-src'; shutil.rmtree(src, ignore_errors=True)
def put(rel, d):
    assert full(V, rel + '.uasset') not in have, rel + ' da co'
    p = src / (rel + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
ART = BG = 0
for cid, c in CARDS.items():
    base = 'ui/Data/Thumbnail/Player/' + c['art']
    for suf, img in (('_', _image(base + '_')), ('_l', _image(base + 'f'))):
        put(V22 + cid + suf, _repixel(_rename(_gem(T + suf), T + suf, cid + suf), img)); ART += 1
    for code in _bg_names(cid):
        for layer, tl in (('m01', 'm01'), ('m03', 'm01'), ('f01', 'f01'), ('f09', 'f09')):
            if layer == 'm03' and not code.startswith('0100'): continue
            name = '%s_%s_%s_' % (code, layer, cid); told = '0501_%s_%s_' % (tl, T)
            d = _rename(_gem(told), told, name)
            if layer == 'f09':
                t = texture_port.parse(d); d = _repixel(d, Image.new('RGBA', (t['mips'][0]['x'], t['mips'][0]['y']), (0, 0, 0, 0)))
            put(V22 + name, d); BG += 1
subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9298'], check=True)
print(json.dumps({'card_art': ART, 'card_backgrounds': BG}))
