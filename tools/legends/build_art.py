"""Build pc9295_mobile_ios (R9 Epic art, Henry Epic art + face, CR7/Pogba BT art from Codex PNGs if present).
Template packages: Gemini pc9294 (BGRA8 card art, same 14-digit name length). Renaming updates the name map,
name hashes, export GlobalImportIndex and package id; pixels are replaced per mip. Never edits its inputs."""
import struct, hashlib, zlib, shutil, json, os
from paths import *
from make_extra_pak import Toc, parse_header, dir_index, build_store
from zen import store_from_pkg
from zenpkg import info, hname, pkgid, objhash
import texture_port, texture2ddecoder
from PIL import Image
GEM = Toc(str(GEM9294))
MOUNT = '../../../PesMobile/Content/Assets/'
V22 = 'ui/Data/Thumbnail/Player/Variation2022/'
def gem(name): return GEM.read(GEM.files[V22 + name + '.uasset'])
def andr(name): return (HENRY / (name + '.uasset')).read_bytes()
def pkgname(s, names): return names[s['Name'] & 0xffffffff]
def check_gii(b):
    s, names, hs, ex = info(b); pkg = pkgname(s, names)
    for e in ex: assert e['gii'] == objhash(pkg + '.' + names[e['name']]) | (e['gii'] & (3 << 62)), pkg
    for i, x in enumerate(names): assert hs[1 + i] == hname(x), x
def rename(b, old, new):
    assert len(old) == len(new)
    s, names, hs, ex = info(b); b = bytearray(b); ob, nb = old.encode(), new.encode()
    seg = bytes(b[s['NamesOff']:s['NamesOff'] + s['NamesSize']]); assert seg.count(ob) == 2
    b[s['NamesOff']:s['NamesOff'] + s['NamesSize']] = seg.replace(ob, nb)
    names2 = [x.replace(old, new) for x in names]
    for i, x in enumerate(names2): struct.pack_into('<Q', b, s['HashesOff'] + 8 + 8 * i, hname(x))
    pkg = pkgname(s, names2); assert pkg.endswith(new)
    for e in ex:
        if e['gii'] != 0xffffffffffffffff:
            struct.pack_into('<Q', b, e['pos'] + 56, objhash(pkg + '.' + names2[e['name']]) | (e['gii'] & (3 << 62)))
    assert ob not in b
    return bytes(b)
def repixel(b, img):
    t = texture_port.parse(b); assert t['format'] == 'PF_B8G8R8A8'; out = bytearray(b)
    for m in t['mips']:
        raw = img.convert('RGBA').resize((m['x'], m['y']), Image.LANCZOS).tobytes('raw', 'BGRA')
        p = m['start'] + 24; assert len(raw) == len(m['data']) and bytes(out[p:p + len(raw)]) == m['data']
        out[p:p + len(raw)] = raw
    return bytes(out)
def tex_image(b):
    t = texture_port.parse(b); m = t['mips'][0]
    raw = m['data'] if t['format'] == 'PF_B8G8R8A8' else texture2ddecoder.decode_etc2(m['data'], m['x'], m['y'])
    return Image.frombytes('RGBA', (m['x'], m['y']), raw, 'raw', 'BGRA')
def fit(img, w, h, top=0.05, cover=False):
    """Place the subject in a transparent w x h canvas, head near the top.
    cover=True fills the full height (the sides may be cropped, centred on the subject)."""
    img = img.convert('RGBA'); bb = img.getbbox() or (0, 0, *img.size); img = img.crop(bb)
    k = h * (1 - top) / img.height if cover else min(w / img.width, h * (1 - top) / img.height)
    img = img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)
    c = Image.new('RGBA', (w, h), (0, 0, 0, 0)); c.paste(img, ((w - img.width) // 2, int(h * top)), img); return c
# The card shows the 512x512 "_l" art stretched to a 512x720 frame, so the large art is composed
# at 512x720 and squashed to 512x512 (as in Gemini's R9/Zidane art); "_" stays square.
LARGE_FRAME = (512, 720)
T = '89136409121480'   # Gemini R9 BT art used as package template
items = {}
for suf in ('_', '_l'):
    items[V22 + '88046292734664' + suf + '.uasset'] = rename(gem(T + suf), T + suf, '88046292734664' + suf)   # R9 Epic
for suf, img in (('_', tex_image(andr('56321_'))), ('_l', tex_image(andr('56321f')))):
    items[V22 + '88046292753409' + suf + '.uasset'] = repixel(rename(gem(T + suf), T + suf, '88046292753409' + suf), img)  # Henry
codex = []
for cid, (head, full) in CODEX_CARDS.items():
    if not codex_ready(cid): continue
    for suf, png in (('_', head), ('_l', full)):
        img = fit(Image.open(CODEX / png), 128, 128) if suf == '_' else fit(Image.open(CODEX / png), *LARGE_FRAME, top=0.03, cover=True)
        items[V22 + cid + suf + '.uasset'] = repixel(rename(gem(T + suf), T + suf, cid + suf), img)
    codex.append(cid)
for base in ('SK_56321_Face', 'MI_56321_Head_FaceLegacy_HQ', 'MI_56321_Head_FaceLegacy_MQ',
             'T_56321_Face_D', 'T_56321_Face_N', 'T_56321_Face_SRO'):
    b = andr(base)
    if base.startswith('T_'): b, _ = texture_port.convert(b)
    items['character/RealFace/' + base + '.uasset'] = b
assert len(items) == 10 + 2 * len(codex)
for rel, d in items.items():
    if rel.startswith(V22): check_gii(d)
pids, entries, chunks = [], [], []
for rel, d in sorted(items.items()):
    s, names, hs, ex = info(d); pid = pkgid(pkgname(s, names)); assert pid == pkgid('/Game/Assets/' + rel[:-7]), rel
    ec, bc, imps = store_from_pkg(d); pids.append(pid); entries.append((struct.pack('<ii', ec, bc), imps))
    chunks.append((struct.pack('<Q', pid) + b'\0\0\0\x02', d, rel))
CID = 0x9295e0f07c1a2b3d
hb = bytearray(struct.pack('<QI', CID, len(pids))) + struct.pack('<i', 0) + struct.pack('<i', 8) + struct.pack('<Q', 0xC1640000)
hb += struct.pack('<i', len(pids)) + struct.pack('<%dQ' % len(pids), *pids)
st = build_store(entries); hb += struct.pack('<i', len(st)) + st + struct.pack('<i', 0) + struct.pack('<i', 0)
chunks.append((struct.pack('<Q', CID) + b'\0\0\0\x0a', bytes(hb), None))
LX.mkdir(parents=True, exist_ok=True); out = str(LX / 'pc9295_mobile_ios')
BLOCK = 65536; blocks = []; offs = []; metas = []; v = 0
with open(out + '.ucas', 'wb') as f:
    for cid, d, rel in chunks:
        offs.append((v, len(d))); metas.append(hashlib.sha1(d).digest() + b'\0' * 13)
        for p in range(0, len(d), BLOCK):
            raw = d[p:p + BLOCK]; c = zlib.compress(raw, 9); data, m = (c, 1) if len(c) < len(raw) else (raw, 0)
            blocks.append((f.tell(), len(data), len(raw), m)); f.write(data)
        v += (len(d) + BLOCK - 1) // BLOCK * BLOCK
paths = {rel: i for i, (cid, d, rel) in enumerate(chunks) if rel}
index = dir_index(MOUNT, paths)
head = bytearray(GEM.raw[:GEM.hs])
struct.pack_into('<IIIIIIIII', head, 20, GEM.hs, len(chunks), len(blocks), 12, 1, 32, BLOCK, len(index), 0)
struct.pack_into('<Q', head, 56, CID); head[64:80] = b'\0' * 16; head[80] = 9
raw = head + b''.join(c for c, _, _ in chunks)
raw += b''.join(o.to_bytes(5, 'big') + n.to_bytes(5, 'big') for o, n in offs)
raw += b''.join(o.to_bytes(5, 'little') + c.to_bytes(3, 'little') + n.to_bytes(3, 'little') + bytes([m]) for o, c, n, m in blocks)
raw += b'Zlib'.ljust(32, b'\0') + index + b''.join(metas)
open(out + '.utoc', 'wb').write(raw)
shutil.copy2(str(GEM9294)[:-5] + '.pak', out + '.pak')
V = Toc(out + '.utoc'); assert V.mount == MOUNT and V.files == paths
for i, (cid, d, rel) in enumerate(chunks): assert V.read(i) == d and V.ids[i] == cid
assert parse_header(V.read(len(chunks) - 1))['pids'] == pids
prev = EF / 'review' / 'pc9295-preview'; prev.mkdir(parents=True, exist_ok=True)
for rel, d in items.items():
    if rel.startswith(V22) or '/T_' in rel: tex_image(d).save(prev / (rel.split('/')[-1] + '.png'))
print(json.dumps({'packages': len(items), 'codex_cards': codex, 'preview': str(prev)}))
