"""pc9300_mobile_ios: card backgrounds (and optional card art) for cards that still show black on iOS.
Input : review\\v17-port\\the-den-con-lai.json            {'backgrounds': {'<code>_<var>': [layers]}, 'art_missing': [card ids]}
        review\\v17-port\\nen-thieu\\png\\<code>_<var>_<layer>.png   layers b02 f01 f04 m01 (184x256, m01 128x128 or any size)
        review\\v17-port\\nen-thieu\\art\\<card_id>_head.png / _full.png   (optional, cards in art_missing)
Templates: livedata-extra pc9287 0600_1278_<layer> (BGRA8, generic names) and Gemini pc9294 card art (as build_pc9299).
A background/card only gets packages for the files that exist; nothing a container already has is written.
Output: livedata-extra\\pc9300_mobile_ios.* + native-manifest.json entries.  Usage: python build_pc9300.py"""
import glob, os, shutil, subprocess, sys, json, hashlib, struct as _st
from paths import *
from make_extra_pak import Toc
sys.path.insert(0, str(EF / 'modkit'))
import texture_port
from PIL import Image
from zenpkg import info, hname, objhash

BASE = Path(os.environ.get('EFX_NEN', EF / 'review' / 'v17-port' / 'nen-thieu'))
SPEC = json.loads((EF / 'review' / 'v17-port' / 'the-den-con-lai.json').read_text(encoding='utf-8'))
def full(t, rel): return os.path.normpath((t.mount + rel).replace('../../../', '')).replace('\\', '/').lower()
have = set()
for o in glob.glob(str(EF / 'review' / 'utoc-goc' / '*.utoc')) + glob.glob(str(LX / '*.utoc')) + \
         glob.glob(str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata' / '*.utoc')):
    if 'pc9300' in o: continue
    try: t = Toc(o)
    except Exception: continue
    have |= {full(t, r) for r in t.files}
V22 = 'ui/Data/Thumbnail/Player/Variation2022/'
BG = Toc(str(EF / 'livedata-extra' / 'pc9287_mobile_ios.utoc')); GEM = Toc(str(GEM9294)); T = '89136409121480'
def _read(toc, rel): return toc.read(toc.files[[r for r in toc.files if r.endswith(rel + '.uasset')][0]])
def _rename(b, old, new):
    s, names, hs, ex = info(b); b = bytearray(b); ob = old.encode()
    seg = bytes(b[s['NamesOff']:s['NamesOff'] + s['NamesSize']]); assert seg.count(ob) == 2, (old, seg.count(ob))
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
src = EF / 'review' / 'pc9300-src'; shutil.rmtree(src, ignore_errors=True)
done = {'backgrounds': 0, 'art': 0}; skipped = []
def put(rel, d):
    if ('pesmobile/content/assets/' + rel + '.uasset').lower() in have:
        skipped.append(rel); return
    p = src / (rel + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)
for cv, layers in SPEC['backgrounds'].items():
    for L in layers:
        png = BASE / 'png' / ('%s_%s.png' % (cv, L))
        if not png.is_file(): skipped.append(str(png.name)); continue
        tpl = '0600_1278_' + L
        put(V22 + cv + '_' + L, _repixel(_rename(_read(BG, tpl), tpl, cv + '_' + L), Image.open(png))); done['backgrounds'] += 1
for cid in SPEC.get('art_missing', []):
    h, f = BASE / 'art' / (cid + '_head.png'), BASE / 'art' / (cid + '_full.png')
    if not (h.is_file() and f.is_file()): skipped.append(cid + ' (chua co anh)'); continue
    put(V22 + cid + '_', _repixel(_rename(_read(GEM, V22 + T + '_'), T + '_', cid + '_'), Image.open(h)))
    put(V22 + cid + '_l', _repixel(_rename(_read(GEM, V22 + T + '_l'), T + '_l', cid + '_l'), Image.open(f))); done['art'] += 2
if not src.is_dir(): sys.exit('khong co file nao de dong goi')
subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9300'], check=True)
def rec(p): b = open(p, 'rb').read(); return len(b), hashlib.sha256(b).hexdigest()
man = LX / 'native-manifest.json'; m = json.loads(man.read_text()); names = {r['name'] for r in m}
for e in ('pak', 'ucas', 'utoc'):
    n = 'pc9300_mobile_ios.' + e
    if n not in names: m.append({'name': n, 'size': 0, 'sha256': '', 'source': 'efootxi-ios: backgrounds for cards still black (0400/0500/0600/0100/0301 variants) + optional card art (BGRA8)'})
for r in m:
    if r['name'].startswith('pc9300'): r['size'], r['sha256'] = rec(LX / r['name'])
man.write_text(json.dumps(m, indent=1))
print(json.dumps({**done, 'skipped': skipped}))
