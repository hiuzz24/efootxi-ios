"""pc9299_mobile_ios: card art + card backgrounds for the V17 cards that have no art on iOS (Codex PNGs).
Input : review\\v17-port\\codex-11\\<card_id>_head.png  (portrait, transparent, any size; shown small on lists)
        review\\v17-port\\codex-11\\<card_id>_full.png  (full card art, transparent, any size; shown on the card)
        sources\\v17_pending_art_cards.json            (the 11 card definitions from V17)
Output: livedata-extra\\pc9299_mobile_ios.*, livedata-extra\\native-manifest.json (pc9299 entries),
        D:\\PES2027\\pes2027-mod\\ios\\efootxi\\extra_cards_v17.json (+ every card whose two PNGs exist).
Method: same as build_pc9298.py (Gemini pc9294 BGRA8 templates renamed to the card id and repixeled), backgrounds by
the card's class byte (0x50 -> 0500_*, 0x51 -> 0501_*). Cards without both PNGs are skipped (they stay out of the game).
Usage: python build_pc9299.py"""
import glob, os, shutil, subprocess, sys, json, hashlib, struct as _st
from paths import *
from make_extra_pak import Toc
sys.path.insert(0, str(EF / 'modkit'))
import texture_port
from PIL import Image
from zenpkg import info, hname, objhash

ART = Path(os.environ.get('EFX_CODEX11', EF / 'review' / 'v17-port' / 'codex-11'))
PENDING = json.loads((SOURCES / 'v17_pending_art_cards.json').read_text(encoding='utf-8'))['cards']
ready = [c for c in PENDING if (ART / (c['card_id'] + '_head.png')).is_file() and (ART / (c['card_id'] + '_full.png')).is_file()]
print('cards with art:', len(ready), '/', len(PENDING), [c['card_id'] for c in PENDING if c not in ready])
if not ready: sys.exit('chua co PNG nao trong ' + str(ART))
def full(t, rel): return os.path.normpath((t.mount + rel).replace('../../../', '')).replace('\\', '/').lower()
have = set()
for o in glob.glob(str(EF / 'review' / 'utoc-goc' / '*.utoc')) + glob.glob(str(LX / '*.utoc')) + \
         glob.glob(str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata' / '*.utoc')):
    if 'pc9299' in o: continue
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
src = EF / 'review' / 'pc9299-src'; shutil.rmtree(src, ignore_errors=True)
def put(rel, d):
    if ('pesmobile/content/assets/' + rel + '.uasset').lower() in have:
        print('  da co trong game, bo qua:', rel); return 0
    p = src / (rel + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d); return 1
n_art = n_bg = 0
for c in ready:
    cid = c['card_id']; x = int(cid); cls = (x >> 40) & 0xff; code = '%02d%02d' % (cls >> 4, cls & 15)
    n_art += put(V22 + cid + '_', _repixel(_rename(_gem(T + '_'), T + '_', cid + '_'), Image.open(ART / (cid + '_head.png'))))
    n_art += put(V22 + cid + '_l', _repixel(_rename(_gem(T + '_l'), T + '_l', cid + '_l'), Image.open(ART / (cid + '_full.png'))))
    for layer in ('m01', 'f01', 'f09'):
        name = '%s_%s_%s_' % (code, layer, cid); told = '0501_%s_%s_' % (layer, T)
        d = _rename(_gem(told), told, name)
        if layer == 'f09':
            t = texture_port.parse(d); d = _repixel(d, Image.new('RGBA', (t['mips'][0]['x'], t['mips'][0]['y']), (0, 0, 0, 0)))
        n_bg += put(V22 + name, d)
subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9299'], check=True)
def rec(p): b = open(p, 'rb').read(); return len(b), hashlib.sha256(b).hexdigest()
man = LX / 'native-manifest.json'; m = json.loads(man.read_text()); names = {r['name'] for r in m}
for e in ('pak', 'ucas', 'utoc'):
    n = 'pc9299_mobile_ios.' + e
    if n not in names: m.append({'name': n, 'size': 0, 'sha256': '', 'source': 'efootxi-ios V17 cards without iOS art: Codex card art + backgrounds (BGRA8)'})
for r in m:
    if r['name'].startswith('pc9299'): r['size'], r['sha256'] = rec(LX / r['name'])
man.write_text(json.dumps(m, indent=1))
extra_path = Path(os.environ.get('EFX_EXTRA', MOD / 'ios' / 'efootxi' / 'extra_cards_v17.json'))
extra = json.loads(extra_path.read_text(encoding='utf-8')); have_ids = {c['card_id'] for c in extra['cards']}
added = [c for c in ready if c['card_id'] not in have_ids]
extra['cards'] += added
extra_path.write_text(json.dumps(extra, ensure_ascii=False), encoding='utf-8')
print(json.dumps({'card_art': n_art, 'backgrounds': n_bg, 'extra_cards_total': len(extra['cards']), 'added_to_extra': len(added)}))
