"""DIY tren PC (25/10; 29/10: nhan id so cho chi so/skill/style tu Trinh lam the): tao the tu khai bao trong tools\\diy\\diy_cards.json + anh PNG, roi dua vao du lieu build.

Moi the: cau thu goc (lay dong Player/mat/ngoai hinh), kieu the (Big Time / Epic / Legendary = nen + class),
mat 3D (cua chinh cau thu, hoac bien the mat co san), ngoai hinh muon cua cau thu khac, chi so, vi tri, style,
skill, level toi da, CLB/doi tuyen hien tren the, dong chu phu (label), anh the (head + full), nen rieng (tuy chon).

Ket qua (them vao bo legends, nen dung chung moi buoc build sau):
  tools\\legends\\sources\\legend_rows.json   + dong Player/Appearance/VariationDetail
  tools\\legends\\sources\\diy_built.json     key -> id (giu id on dinh giua cac lan chay)
  pes2027-mod\\ios\\efootxi\\legend_cards.json  + dinh nghia the (vao goi Huyen thoai)
  livedata-extra\\pc9320_mobile_ios.*         anh the + nen
  livedata-extra\\dt870_mobile_ios.cpk, legend_cards_buffed.json, native-manifest.json (chay lai pipeline)

  python tools\\diy\\build_diy.py             tao/cap nhat moi the trong diy_cards.json
  python tools\\diy\\build_diy.py --kiem-tra  chi kiem tra file khai bao + anh, in id se dung
"""
import glob, gzip, hashlib, json, os, re, shutil, struct, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'legends'))
from paths import *                       # EF, MOD, LX, SOURCES, BASE_DT870, GEM9294
from merge_cpk import read_cpk
from wes import unpack_wesys
from make_extra_pak import Toc
import player_codec as pc
GW = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools'
sys.path.insert(0, str(GW))
import player_skills, native_overall

CHECK = '--kiem-tra' in sys.argv
SPEC_FILE = Path(os.environ.get('EFX_DIY_SPEC', HERE / 'diy_cards.json'))
SPEC = json.loads(SPEC_FILE.read_text(encoding='utf-8'))
ART = Path(os.environ.get('EFX_DIY_ART', HERE / 'anh'))
CARDS_JSON = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
ROWS_JSON = SOURCES / 'legend_rows.json'
BUILT_JSON = SOURCES / 'diy_built.json'
POSITIONS = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
STATS = {'offensive awareness': 14, 'ball control': 18, 'dribbling': 17, 'tight possession': 19, 'low pass': 21,
         'lofted pass': 22, 'finishing': 20, 'heading': 23, 'place kicking': 27, 'curl': 28, 'speed': 34,
         'acceleration': 38, 'kicking power': 37, 'jump': 39, 'physical contact': 35, 'balance': 36, 'stamina': 40,
         'defensive awareness': 15, 'ball winning': 24, 'aggression': 25, 'defensive engagement': 26,
         'gk awareness': 16, 'gk catching': 29, 'gk parrying': 30, 'gk reflexes': 31, 'gk reach': 32}
OUTFIELD = [i for i in STATS.values() if i not in (16, 29, 30, 31, 32)]
STYLES = {'goal poacher': 1, 'dummy runner': 2, 'fox in the box': 3, 'prolific winger': 4, 'classic no. 10': 5,
          'classic no 10': 5, 'hole player': 6, 'box-to-box': 7, 'anchor man': 8, 'the destroyer': 9, 'destroyer': 9,
          'extra frontman': 10, 'offensive full-back': 11, 'defensive full-back': 12, 'target man': 13,
          'creative playmaker': 14, 'build up': 15, 'offensive goalkeeper': 16, 'defensive goalkeeper': 17,
          'roaming flank': 18, 'cross specialist': 19, 'orchestrator': 20, 'full-back finisher': 21,
          'deep-lying forward': 22}
KINDS = {'bigtime': ('Epic', 0x51, 0x11b, '89136409121480'), 'epic': ('Epic', 0x51, 0x11b, '89136409121480'),
         'legendary': ('Legendary', 0x50, 0x13e, '88046292753409')}
TAG_CLASS = {'ep01': 0x51, 'ep00': 0x50, 'lg00': 0x10}
SKILL_ID = {n.replace('_', ' ').lower(): i for i, n in enumerate(player_skills.SKILL_NAMES)}


def die(msg):
    sys.exit('LOI: ' + msg)


# ------------------------------------------------------------------ data
def tables(path):
    F = read_cpk(Path(path).read_bytes())[3]; T = {}
    for (d, f), (row, p) in F.items():
        T[f] = unpack_wesys(p) if p[3:8] == b'WESYS' else p
    return T


def rows(raw, n, ko):
    return {struct.unpack_from('<Q', raw, i + ko)[0]: raw[i:i + n] for i in range(0, len(raw), n)}


B = tables(BASE_DT870)
P, A, VD = rows(B['Player.bin'], 400, 8), rows(B['PlayerAppearance.bin'], 64, 0), rows(B['PlayerVariationDetail.bin'], 168, 0)
R = json.loads(ROWS_JSON.read_text())
for t, d in (('Player', P), ('Appearance', A), ('VariationDetail', VD)):
    for k, v in R[t].items():
        d.setdefault(int(k), bytes.fromhex(v))
BY_PID = {}
for _k in P:
    BY_PID.setdefault(_k & 0xFFFFFFF, []).append(_k)
NAMES = json.loads(gzip.decompress((MOD / 'ios' / 'efootxi' / 'player_names_latin.json.gz').read_bytes()))
CARDS = json.loads(CARDS_JSON.read_text(encoding='utf-8'))
BUILT = json.loads(BUILT_JSON.read_text(encoding='utf-8')) if BUILT_JSON.exists() else {'cards': {}}


def full(t, rel):
    return os.path.normpath((t.mount + rel).replace('../../../', '')).replace('\\', '/').lower()


HAVE = set()
for o in glob.glob(str(EF / 'review' / 'utoc-goc' / '*.utoc')) + glob.glob(str(LX / '*.utoc')) + \
        glob.glob(str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata' / '*.utoc')):
    if 'pc9320' in o:
        continue
    try:
        t = Toc(o)
    except Exception:
        continue
    HAVE |= {full(t, r) for r in t.files}
FACES = {}
for k in HAVE:
    m = re.search(r'/realface/sk_(\d+)([a-z]{2}\d\d)?(?:v(\d{4}))?_face\.uasset$', k)
    if m:
        FACES.setdefault(int(m.group(1)), set()).add((m.group(2), int(m.group(3)) if m.group(3) else None))


def find_player(c):
    if c.get('pid'):
        return int(c['pid'])
    if c.get('donor_card'):
        return int(c['donor_card']) & 0xFFFFFFF
    name = str(c.get('player') or '').strip().lower()
    if not name:
        die('%s: thieu "player" (ten cau thu) hoac "pid"' % c['key'])
    hits = sorted({int(k) & 0xFFFFFFF for k, v in NAMES.items() if v.lower() == name and (int(k) & 0xFFFFFFF) in BY_PID})
    if not hits:
        near = sorted({v for k, v in NAMES.items() if name in v.lower()})[:10]
        die('%s: khong thay cau thu "%s". Gan dung: %s' % (c['key'], c.get('player'), near))
    if len(hits) > 1:
        die('%s: "%s" trung %d cau thu %s - ghi them "pid"' % (c['key'], c['player'], len(hits), hits))
    return hits[0]


def pick_face(c, pid, cls, var):
    faces = FACES.get(pid, set())
    want = c.get('face_variant')          # vd "ep01v0996" | "lg00v0000"
    if want:
        m = re.fullmatch(r'([a-z]{2}\d\d)v(\d{4})', want)
        if not m or (m.group(1), int(m.group(2))) not in faces:
            die('%s: khong co mat %s cho %d. Co: %s' % (c['key'], want, pid, sorted(faces, key=str)))
        return TAG_CLASS[m.group(1)], int(m.group(2))
    if (None, None) in faces:
        return cls, var                   # mat goc SK_<pid>_Face: giu kieu the da chon
    for tag, v in sorted(faces, key=lambda x: (x[0] != 'ep01', x[0] or '', x[1] or 0)):
        if tag in TAG_CLASS:
            return TAG_CLASS[tag], v
    print('  !! %s: cau thu %d khong co mat 3D trong game (se dung mat mac dinh)' % (c['key'], pid))
    return cls, var


def new_id(key, low):
    old = BUILT['cards'].get(key)
    if old and (int(old['id']) & ((1 << 48) - 1)) == low:
        return int(old['id'])
    used = set(P) | {int(k) for k in CARDS} | {int(v['id']) for v in BUILT['cards'].values()}
    for hi in range(3, 255):
        cid = (hi << 48) | low
        if cid not in used:
            return cid
    die('het id')


# ------------------------------------------------------------------ cards
made = {}
for c in SPEC['cards']:
    key = c['key']
    if not re.fullmatch(r'[a-z0-9_-]{1,40}', key):
        die('key "%s": chi dung chu thuong, so, - va _' % key)
    kind_key = str(c.get('kind', 'bigtime')).lower().replace(' ', '')
    if kind_key not in KINDS:
        die('%s: kind phai la bigtime / epic / legendary' % key)
    kind, cls, var, template = KINDS[kind_key]
    pid = find_player(c)
    donor = int(c.get('donor_card') or 0) or (pid if pid in P else sorted(BY_PID.get(pid, []), key=lambda k: ((k >> 40) & 0xff != 0x10, k))[0] if BY_PID.get(pid) else pid)
    if donor not in P:
        die('%s: khong co dong Player cho %d' % (key, donor))
    cls, var = pick_face(c, pid, cls, var)
    cid = new_id(key, (cls << 40) | (var << 28) | pid)
    row = P[donor][:8] + struct.pack('<Q', cid) + P[donor][16:]
    a = pc.decode(row)
    st = c.get('stats') or {}
    if 'all' in st:
        for i in (OUTFIELD if a[0] != 0 else list(STATS.values())):
            row = pc.set_stat(row, i, max(40, min(103, pc.decode(row)[i] + int(st['all']))))
    for name, v in st.items():
        if name == 'all':
            continue
        i = int(name) if str(name).isdigit() and int(name) in STATS.values() else STATS.get(str(name).lower())
        if i is None:
            die('%s: chi so "%s" khong co. Dung: %s' % (key, name, ', '.join(sorted(STATS))))
        row = pc.set_stat(row, i, max(40, min(103, int(v))))
    if c.get('position'):
        if c['position'] not in POSITIONS:
            die('%s: vi tri %s khong hop le (%s)' % (key, c['position'], ' '.join(POSITIONS)))
        row = pc.set_stat(row, 0, POSITIONS.index(c['position']))
    if c.get('style'):
        s = int(c['style']) if str(c['style']).isdigit() else STYLES.get(str(c['style']).lower())
        if s is None:
            die('%s: style "%s" khong co. Dung: %s' % (key, c['style'], ', '.join(sorted(STYLES))))
        row = pc.set_stat(row, 61, s)
    for sk in c.get('skills') or []:
        sid = int(sk) if str(sk).isdigit() else SKILL_ID.get(str(sk).lower())  # nhan ca id skill (tu trinh lam the)
        idx = player_skills.PARAMETER_BY_SKILL.get(sid) if sid is not None else None
        if idx is None or pc.DEC.get(idx, ['c'])[0] == 'c':
            die('%s: skill "%s" khong gan duoc. Ten skill dung: %s' % (key, sk, ', '.join(sorted(SKILL_ID))))
        row = pc.set_stat(row, idx, 1)
    if c.get('age'):
        v = int.from_bytes(row, 'little')
        v = (v & ~(63 << 536)) | ((int(c['age']) - 10) << 536)
        row = v.to_bytes(400, 'little')
    app_from = int(c.get('appearance_from') or donor)
    app_src = A.get(app_from) or A.get(app_from & 0xFFFFFFF)
    if app_src is None:
        die('%s: khong co ngoai hinh cua %d' % (key, app_from))
    vd_src = VD.get(donor) or VD[0x5111b00092c8]
    vd = bytearray(struct.pack('<Q', cid) + vd_src[8:])
    label = str(c.get('label') or '')[:99].encode('utf-8')
    if label:
        vd[12:168] = label + bytes(156 - len(label))
    head, fullp = ART / (key + '_head.png'), ART / (key + '_full.png')
    if not (head.is_file() and fullp.is_file()):
        die('%s: thieu anh %s / %s trong %s' % (key, head.name, fullp.name, ART))
    made[key] = dict(id=cid, pid=pid, donor=donor, kind=kind, template=template, label=c.get('label') or key,
                     team=int(c.get('team', 0)), national=int(c.get('national', 0)),
                     level_cap=int(c['level_cap']) if c.get('level_cap') else None,
                     rows=dict(Player=row.hex(), Appearance=(struct.pack('<Q', cid) + app_src[8:]).hex(),
                               VariationDetail=bytes(vd).hex()))
    print('%-18s id %d  cau thu %d  %-9s class %02x var %-4d rating goc %d' % (
        key, cid, pid, kind, cls, var, native_overall.rating(pc.decode(row))))
if CHECK:
    sys.exit(0)

# cards dropped from the spec: rows and definitions go (owned copies of them would lose their card)
for key, old in list(BUILT['cards'].items()):
    if key not in made:
        oid = str(old['id'])
        for t in ('Player', 'Appearance', 'VariationDetail'):
            R[t].pop(oid, None)
        CARDS.pop(oid, None)
        del BUILT['cards'][key]
        print('  !! bo the %s (%s): ban sao nguoi choi da co se mat the' % (key, oid))
for key, m in made.items():
    old = BUILT['cards'].get(key)
    if old and int(old['id']) != m['id']:
        for t in ('Player', 'Appearance', 'VariationDetail'):
            R[t].pop(str(old['id']), None)
        CARDS.pop(str(old['id']), None)
    for t in ('Player', 'Appearance', 'VariationDetail'):
        R[t][str(m['id'])] = m['rows'][t]
    tpl = json.loads(json.dumps(CARDS[m['template']]))
    p = tpl['payload']; tpl['kind'] = m['kind']; tpl['label'] = m['label']
    p['gameplayer_id'] = {'id': m['id'], 'serial': 0}
    p['initial_base_team_id'] = m['team']; p['initial_base_national_team_id'] = m['national']
    p['_nation_id'] = (int.from_bytes(bytes.fromhex(m['rows']['Player']), 'little') >> 329) & 511
    if m['level_cap']:
        p['level_info']['level_limit'] = m['level_cap']
    CARDS[str(m['id'])] = tpl
    BUILT['cards'][key] = {k: v for k, v in m.items() if k != 'rows'}
ROWS_JSON.write_text(json.dumps(R, indent=1))
CARDS_JSON.write_text(json.dumps(CARDS, ensure_ascii=False, indent=1), encoding='utf-8')
BUILT_JSON.write_text(json.dumps(BUILT, ensure_ascii=False, indent=1), encoding='utf-8')

# ------------------------------------------------------------------ art pack pc9320 (all DIY cards)
sys.path.insert(0, str(EF / 'modkit'))
import texture_port
from PIL import Image
from zenpkg import info, hname, objhash
GEM = Toc(str(GEM9294)); V22 = 'ui/Data/Thumbnail/Player/Variation2022/'; T = '89136409121480'


def _gem(n):
    return GEM.read(GEM.files[V22 + n + '.uasset'])


def _rename(b, old, new):
    s, names, hs, ex = info(b); b = bytearray(b); ob = old.encode()
    seg = bytes(b[s['NamesOff']:s['NamesOff'] + s['NamesSize']]); assert seg.count(ob) == 2
    names2 = [x.replace(old, new) for x in names]
    seg2 = b''.join(struct.pack('>H', len(x)) + x.encode('latin1') for x in names2)
    room = s['HashesOff'] - s['NamesOff']
    shift = 0 if len(seg2) <= room else -(-(len(seg2) - room) // 8) * 8
    b[s['NamesOff']:s['HashesOff']] = seg2 + bytes(room + shift - len(seg2))
    struct.pack_into('<i', b, 28, len(seg2))
    if shift:
        for at in (32, 40, 44, 48, 52):
            struct.pack_into('<i', b, at, struct.unpack_from('<i', b, at)[0] + shift)
    s, names3, _, ex = info(bytes(b)); assert names3 == names2
    for i, x in enumerate(names2):
        struct.pack_into('<Q', b, s['HashesOff'] + 8 + 8 * i, hname(x))
    pkg = names2[s['Name'] & 0xffffffff]; assert pkg.endswith(new)
    for e in ex:
        if e['gii'] != 0xffffffffffffffff:
            struct.pack_into('<Q', b, e['pos'] + 56, objhash(pkg + '.' + names2[e['name']]) | (e['gii'] & (3 << 62)))
    assert ob not in b
    return bytes(b)


def _repixel(b, img):
    t = texture_port.parse(b); assert t['format'] == 'PF_B8G8R8A8'; out = bytearray(b)
    for mm in t['mips']:
        raw = img.convert('RGBA').resize((mm['x'], mm['y']), Image.LANCZOS).tobytes('raw', 'BGRA')
        p = mm['start'] + 24; assert len(raw) == len(mm['data']); out[p:p + len(raw)] = raw
    return bytes(out)


src = EF / 'review' / 'pc9320-src'; shutil.rmtree(src, ignore_errors=True)


def put(rel, d):
    if ('pesmobile/content/assets/' + rel + '.uasset').lower() in HAVE:
        return
    p = src / (rel + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d)


for key, m in BUILT['cards'].items():
    cid = str(m['id']); x = int(cid); cls = (x >> 40) & 0xff; code = '%02d%02d' % (cls >> 4, cls & 15)
    put(V22 + cid + '_', _repixel(_rename(_gem(T + '_'), T + '_', cid + '_'), Image.open(ART / (key + '_head.png'))))
    put(V22 + cid + '_l', _repixel(_rename(_gem(T + '_l'), T + '_l', cid + '_l'), Image.open(ART / (key + '_full.png'))))
    for layer in ('m01', 'f01', 'f09'):
        name = '%s_%s_%s_' % (code, layer, cid); told = '0501_%s_%s_' % (layer, T)
        d = _rename(_gem(told), told, name)
        if layer == 'f09':
            t = texture_port.parse(d)
            d = _repixel(d, Image.new('RGBA', (t['mips'][0]['x'], t['mips'][0]['y']), (0, 0, 0, 0)))
        bg = ART / (key + '_nen.png')                      # nen rieng (tuy chon)
        if layer == 'm01' and bg.is_file():
            d = _repixel(d, Image.open(bg))
        put(V22 + name, d)
if src.is_dir():
    subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9320'], check=True)

# ------------------------------------------------------------------ dt870 + definitions + buffed, manifest, stage
for script in ('build_dt870.py', 'build_payloads.py', 'build_buffed.py'):
    subprocess.run([sys.executable, str(HERE.parent / 'legends' / script)], check=True)


def rec(p):
    b = open(p, 'rb').read(); return len(b), hashlib.sha256(b).hexdigest()


man = LX / 'native-manifest.json'; mf = json.loads(man.read_text()); names = {r['name'] for r in mf}
for e in ('pak', 'ucas', 'utoc'):
    n = 'pc9320_mobile_ios.' + e
    if n not in names and (LX / n).is_file():
        mf.append({'name': n, 'size': 0, 'sha256': '', 'source': 'efootxi-ios DIY cards (tools/diy): card art + backgrounds (BGRA8); pc9301 la bang LED'})
for r in mf:
    if r['name'].startswith(('dt870', 'pc9320')):
        r['size'], r['sha256'] = rec(LX / r['name'])
man.write_text(json.dumps(mf, indent=1))
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
for n in ['dt870_mobile_ios.cpk', 'native-manifest.json'] + ['pc9320_mobile_ios.' + e for e in ('pak', 'ucas', 'utoc')]:
    if (LX / n).is_file():
        shutil.copyfile(LX / n, STAGE / 'livedata' / n)
for n in ('legend_cards.json', 'legend_cards_buffed.json'):
    shutil.copyfile(MOD / 'ios' / 'efootxi' / n, STAGE / n)
print('XONG: %d the DIY. Dong IPA lai bang dong_ipa_v17.bat (hoac dong_ipa_v17_giu_dylib.bat).' % len(BUILT['cards']))
