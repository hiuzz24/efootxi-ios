"""Va thang out/Efootxi-China.ipa (ban lay tu iPhone) bang cac file moi nhat, giong buoc va IPA cua legends/build_all.py:
- livedata-extra/*  -> Payload/PESmobile.app/efootxi/livedata/
- legend_cards.json, efootxi_ios.py, efootxi_catalogue.py (ca efootxi/ va efootxi/bridge/) tu pes2027-mod
File nao trong IPA da giong het (cung CRC + dung luong) thi bo qua. Khong dung lai ca IPA, khong dong vao PESmobile."""
import hashlib, os, time, zipfile, zlib
from pathlib import Path
EF = Path(__file__).resolve().parents[1]
MOD = Path(r'D:\PES2027\pes2027-mod') if os.name == 'nt' else Path.home() / 'mnt' / 'pes2027-mod'
IPA = EF / 'out' / 'Efootxi-China.ipa'
APP = 'Payload/PESmobile.app/efootxi/'
SRC = MOD / 'ios' / 'efootxi'
files = {APP + 'livedata/' + p.name: p for p in sorted((EF / 'livedata-extra').iterdir()) if p.is_file()}
files[APP + 'legend_cards.json'] = SRC / 'legend_cards.json'
for n in ('efootxi_ios.py', 'efootxi_livedata.py', 'efootxi_catalogue.py'):
    for sub in ('', 'bridge/'):
        files[APP + sub + n] = SRC / n
for p in files.values():
    assert p.is_file(), 'thieu file nguon: %s' % p
def crc(p):
    c = 0
    with open(p, 'rb') as f:
        while b := f.read(8 << 20): c = zlib.crc32(b, c)
    return c
z = zipfile.ZipFile(IPA, 'a', compression=zipfile.ZIP_DEFLATED)
for must in ('PESmobile', 'Info.plist'):
    assert 'Payload/PESmobile.app/' + must in z.NameToInfo, 'IPA khong co ' + must
ref = z.getinfo(APP + 'efootxi_ios.py')
changed = 0
for arc, src in files.items():
    old = z.NameToInfo.get(arc)
    if old and old.file_size == src.stat().st_size and old.CRC == crc(src):
        print('giu ', arc); continue
    if old:
        z.filelist.remove(old); del z.NameToInfo[arc]
    zi = zipfile.ZipInfo(arc, time.localtime()[:6])
    zi.external_attr = (old or ref).external_attr; zi.create_system = (old or ref).create_system
    zi.compress_type = zipfile.ZIP_STORED if src.suffix in ('.ucas', '.cpk', '.pak') else zipfile.ZIP_DEFLATED
    with z.open(zi, 'w', force_zip64=True) as w, open(src, 'rb') as r:
        while b := r.read(8 << 20): w.write(b)
    changed += 1
    print('va  ', arc, '(thay)' if old else '(moi)', flush=True)
z.close()
z = zipfile.ZipFile(IPA)
names = [i.filename for i in z.infolist()]
assert len(names) == len(set(names)), 'trung ten file trong IPA'
for arc, src in files.items():
    h = hashlib.sha256()
    with z.open(arc) as f:
        while b := f.read(8 << 20): h.update(b)
    assert h.digest() == hashlib.sha256(src.read_bytes()).digest(), 'SHA lech: ' + arc
pm = z.getinfo('Payload/PESmobile.app/PESmobile')
assert b'2026102402' in z.read(APP + 'bridge/efootxi_livedata.py'), 'thieu ban Live Update 2026102402 (nen the 0601)'
print('PESmobile: %d byte, quyen %o' % (pm.file_size, pm.external_attr >> 16 & 0o777))
print('XONG: va %d file, %d file giu nguyen, SHA-256 dat. IPA %.0f MB, %d file.' % (changed, len(files) - changed, IPA.stat().st_size / 1e6, len(names)))
