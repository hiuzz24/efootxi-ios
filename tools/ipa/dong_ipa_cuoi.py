"""Dong 2 IPA cuoi (offline + online) - 24/10/2026. IPA nguon KHONG bi sua.

Thay/them trong moi IPA (moi file khac giu nguyen tung byte):
  efootxi/livedata/*            -> moi file trong native-manifest.json khac voi D:\\Efootxi2027-iOS\\livedata-extra
                                   (nen the 0601, anh the lam mem cho cat, ...) + native-manifest.json
  efootxi/efootxi_livedata.py, bridge/efootxi_livedata.py   -> REVISION 2026102501 (game nap lai Live Update/booster)
  efootxi/efootxi_catalogue.py, bridge/efootxi_catalogue.py -> catalogue co cong tac buff
  efootxi/legend_cards.json     -> logo CLB goc cho 49 the
  efootxi/legend_cards_buffed.json (THEM MOI) -> co file nay = buff; xoa file nay = chi so goc
  efootxi/gateway-release/work/tools/player_operations.py  -> sua loi nang chi so >99 va buff vi tri trung o
  efootxi/gateway-release/work/tools/player_parameters.py, club_store.py -> sua style dat nham o (190 the)

  python tools\\dong_ipa_cuoi.py               dong 2 IPA, bat buff
  python tools\\dong_ipa_cuoi.py --khong-buff  dong 2 IPA, khong co file buff (chi so goc)
  python tools\\dong_ipa_cuoi.py --kiem-tra    chi kiem tra dau vao
"""
import hashlib, json, os, shutil, sys, time, zipfile
from pathlib import Path

if os.name == 'nt':
    EF, ON, MOD = Path(r'D:\Efootxi2027-iOS'), Path(r'D:\Efootxi2027-Online'), Path(r'D:\PES2027\pes2027-mod')
else:
    M = Path.home() / 'mnt'
    EF, ON, MOD = M / 'Efootxi2027-iOS', M / 'Efootxi2027-Online', M / 'PES2027' / 'pes2027-mod'
LX = EF / 'livedata-extra'
SRC = MOD / 'ios' / 'efootxi'
TOOLS = EF / 'source' / 'gateway-release' / 'work' / 'tools'
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
APP = 'Payload/PESmobile.app/efootxi/'
BUFF = '--khong-buff' not in sys.argv
TAG = 'Final' if BUFF else 'Final-KhongBuff'
JOBS = [('Offline', EF / 'out' / 'Efootxi-China-Buffed-LiveUpdate-Fix.ipa', EF / 'out' / ('Efootxi-China-%s.ipa' % TAG)),
        ('Online', ON / 'out' / 'Efootxi-Online-PRIVATE-LiveUpdate-Fix.ipa', ON / 'out' / ('Efootxi-Online-PRIVATE-%s.ipa' % TAG))]
# Older inputs may have been removed after accepting Final. Updating an existing
# Final is safe: build writes and verifies a separate .building before replacing it.
JOBS = [(name, src if src.is_file() else out, out) for name, src, out in JOBS]
GATEWAY = ('player_operations.py', 'player_parameters.py', 'club_store.py')
REV = b'REVISION = 2026102501'
MACHO = (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe',
         b'\xbe\xba\xfe\xca', b'\xfe\xed\xfa\xcf', b'\xfe\xed\xfa\xce',
         b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def macho_entries(z):
    for entry in z.infolist():
        if entry.filename.startswith('Payload/PESmobile.app/') and not entry.is_dir():
            with z.open(entry) as stream:
                magic = stream.read(4)
            if magic in MACHO:
                yield entry


def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sources():
    manifest = json.loads((LX / 'native-manifest.json').read_bytes())
    files = {}
    for r in manifest:
        b = (LX / r['name']).read_bytes()
        assert len(b) == r['size'] and sha(b) == r['sha256'], 'livedata-extra lech manifest: ' + r['name']
        files[APP + 'livedata/' + r['name']] = b
    files[APP + 'livedata/native-manifest.json'] = (LX / 'native-manifest.json').read_bytes()
    live = (STAGE / 'efootxi_livedata.py').read_bytes(); assert REV in live, 'efootxi_livedata.py chua co REVISION moi'
    cat = (SRC / 'efootxi_catalogue_toggle.py').read_bytes(); assert b"legend_cards_buffed.json' if buffed" in cat
    for sub in ('', 'bridge/'):
        files[APP + sub + 'efootxi_livedata.py'] = live
        files[APP + sub + 'efootxi_catalogue.py'] = cat
    base, buff = (SRC / 'legend_cards.json').read_bytes(), (SRC / 'legend_cards_buffed.json').read_bytes()
    jb, jf = json.loads(base), json.loads(buff)
    assert list(jb) == list(jf) and len(jb) == 91, 'legend_cards: so the sai'
    assert all(jb[k]['payload'].get('initial_base_team_id') == jf[k]['payload'].get('initial_base_team_id') for k in jb)
    files[APP + 'legend_cards.json'] = base
    if BUFF:
        files[APP + 'legend_cards_buffed.json'] = buff
    for f in GATEWAY:
        files[APP + 'gateway-release/work/tools/' + f] = (TOOLS / f).read_bytes()
    assert b'def style_pair' in files[APP + 'gateway-release/work/tools/player_parameters.py']
    assert b'base[i] > 99 and value == 99' in files[APP + 'gateway-release/work/tools/player_operations.py']
    return manifest, files


def check(manifest, files):
    for name, src, out in JOBS:
        assert src.is_file(), 'thieu IPA nguon: %s' % src
        with zipfile.ZipFile(src) as z:
            have = set(z.NameToInfo)
            missing = [a for a in files if a not in have and not a.endswith('legend_cards_buffed.json')]
            assert not missing, name + ' thieu: ' + ', '.join(missing[:5])
            assert z.read(APP + 'legend_cards.json'), name
            changed = [a for a, b in files.items() if a in have and z.getinfo(a).file_size != len(b) or (a in have and z.read(a) != b)]
        print('OK  %-8s %s (%.0f MB) - se thay %d file%s' % (name, src.name, src.stat().st_size / 1e6, len(changed),
              ', them legend_cards_buffed.json' if BUFF else ''))


def build(name, src, out, manifest, files):
    with zipfile.ZipFile(src) as z:
        before = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}
        new = {a: b for a, b in files.items() if a not in before or z.read(a) != b}
        drop = [] if BUFF else [a for a in before if a.endswith('efootxi/legend_cards_buffed.json')]
    tmp = out.with_suffix('.ipa.building')
    print('[%s] chep %s ...' % (name, src.name), flush=True)
    shutil.copyfile(src, tmp)
    z = zipfile.ZipFile(tmp, 'a')
    ref = z.getinfo(APP + 'legend_cards.json')
    for arc in drop:
        z.filelist.remove(z.getinfo(arc)); del z.NameToInfo[arc]
    for arc, data in new.items():
        old = z.NameToInfo.get(arc)
        if old:
            z.filelist.remove(old); del z.NameToInfo[arc]
        base = old or ref
        zi = zipfile.ZipInfo(arc, time.localtime()[:6])
        zi.external_attr, zi.create_system, zi.compress_type = base.external_attr, base.create_system, base.compress_type
        z.writestr(zi, data)
        print('   %s %s' % ('thay' if old else 'them', arc[len(APP):]), flush=True)
    # The offline source already has missing executable modes. Repair ZIP
    # central-directory attributes only; Mach-O bytes and signatures stay intact.
    repaired = []
    for entry in macho_entries(z):
        if entry.create_system != 3 or not (entry.external_attr >> 16 & 0o111):
            repaired.append(entry.filename)
            entry.external_attr, entry.create_system = 0o100755 << 16, 3
    if repaired:
        z._didModify = True
    print('[%s] sua quyen chay Mach-O: %d file' % (name, len(repaired)), flush=True)
    z.close()
    print('[%s] kiem tra ...' % name, flush=True)
    z = zipfile.ZipFile(tmp)
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)), 'trung ten file trong IPA'
    expect = (set(before) - set(drop)) | set(new)
    assert set(names) == expect, 'danh sach file sai'
    for i in z.infolist():
        if i.filename not in new:
            assert (i.CRC, i.file_size) == before[i.filename], 'file khac bi doi: ' + i.filename
    for arc, data in files.items():
        assert sha(z.read(arc)) == sha(data), 'SHA lech: ' + arc
    for r in manifest:
        b = z.read(APP + 'livedata/' + r['name'])
        assert len(b) == r['size'] and sha(b) == r['sha256'], 'Live Update lech: ' + r['name']
    assert (APP + 'legend_cards_buffed.json' in z.NameToInfo) == BUFF
    pm = z.getinfo('Payload/PESmobile.app/PESmobile')
    assert pm.external_attr >> 16 & 0o111, 'PESmobile mat quyen chay'
    binaries = list(macho_entries(z))
    assert all(i.create_system == 3 and i.external_attr >> 16 & 0o111 for i in binaries), 'Mach-O mat quyen chay'
    assert z.testzip() is None, 'IPA co file loi CRC'
    z.close()
    tmp.replace(out)
    digest = file_sha(out)
    out.with_suffix('.ipa.sha256').write_text(digest + '  ' + out.name + '\n', encoding='utf-8')
    report = dict(source=str(src), output=str(out), sha256=digest, bytes=out.stat().st_size,
                  entries=len(names), buff=BUFF, live_revision=int(REV.split(b'=')[1]),
                  livedata_verified=len(manifest), macho_verified=len(binaries),
                  executable_modes_repaired=repaired, changed_entries=sorted(new),
                  removed_entries=drop, crc_ok=True, unchanged_entries_crc_and_size_ok=True)
    out.with_suffix('.ipa.verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('XONG [%s] %s (%.0f MB, %d file, thay %d, buff %s)' % (name, out, out.stat().st_size / 1e6, len(names),
          len(new), 'BAT' if BUFF else 'TAT'), flush=True)


if __name__ == '__main__':
    m, f = sources()
    check(m, f)
    if '--kiem-tra' in sys.argv:
        print('Kiem tra dau vao: dat. Chua ghi file nao.'); sys.exit(0)
    for job in JOBS:
        build(*job, m, f)
    print('HOAN TAT 2 IPA (%s).' % ('BUFF' if BUFF else 'KHONG BUFF'))
