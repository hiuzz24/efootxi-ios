"""Va nen the 0601 (Raphinha, Doku, Doue, Nmecha, Chukwuemeka) vao 3 IPA - 24/10/2026.

Chi thay dung 9 file trong moi IPA, moi file khac giu nguyen tung byte:
  efootxi/livedata/pc9287_mobile_ios.{pak,ucas,utoc}, pc9288_mobile_ios.{pak,ucas,utoc}, native-manifest.json
      -> lay tu D:\\Efootxi2027-iOS\\livedata-extra
  efootxi/efootxi_livedata.py, efootxi/bridge/efootxi_livedata.py
      -> chi doi dong REVISION = 2026102401 thanh 2026102402 (de game nap lai Live Update)
IPA nguon KHONG bi sua; ket qua ghi ra file moi *-NenThe.ipa.

  python tools\\va_nen_the_0601.py            dong goi ca 3 ban
  python tools\\va_nen_the_0601.py --kiem-tra chi kiem tra dau vao, khong ghi gi
"""
import hashlib, json, os, shutil, sys, time, zipfile
from pathlib import Path

if os.name == 'nt':
    EF, ON = Path(r'D:\Efootxi2027-iOS'), Path(r'D:\Efootxi2027-Online')
else:
    EF, ON = Path.home() / 'mnt' / 'Efootxi2027-iOS', Path.home() / 'mnt' / 'Efootxi2027-Online'
LX = EF / 'livedata-extra'
APP = 'Payload/PESmobile.app/efootxi/'
JOBS = [  # (ten, IPA nguon, IPA ket qua)
    ('Offline khong buff', EF / 'out' / 'Efootxi-China-LiveUpdate-Fix.ipa', EF / 'out' / 'Efootxi-China-NoBuff-NenThe.ipa'),
    ('Offline buff', EF / 'out' / 'Efootxi-China-Buffed-LiveUpdate-Fix.ipa', EF / 'out' / 'Efootxi-China-Buffed-NenThe.ipa'),
    ('Online buff', ON / 'out' / 'Efootxi-Online-PRIVATE-LiveUpdate-Fix.ipa', ON / 'out' / 'Efootxi-Online-PRIVATE-NenThe.ipa'),
]
LIVE = ['pc9287_mobile_ios.pak', 'pc9287_mobile_ios.ucas', 'pc9287_mobile_ios.utoc',
        'pc9288_mobile_ios.pak', 'pc9288_mobile_ios.ucas', 'pc9288_mobile_ios.utoc', 'native-manifest.json']
OLD_REV, NEW_REV = b'REVISION = 2026102401\n', b'REVISION = 2026102402\n'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check_inputs():
    manifest = json.loads((LX / 'native-manifest.json').read_bytes())
    rec = {r['name']: r for r in manifest}
    for n in LIVE[:-1]:
        b = (LX / n).read_bytes()
        assert len(b) == rec[n]['size'] and sha(b) == rec[n]['sha256'], 'livedata-extra lech manifest: ' + n
    for name, src, out in JOBS:
        assert src.is_file(), 'thieu IPA nguon: %s' % src
        with zipfile.ZipFile(src) as z:
            for sub in ('', 'bridge/'):
                t = z.read(APP + sub + 'efootxi_livedata.py')
                assert t.count(OLD_REV) == 1 or t.count(NEW_REV) == 1, 'khong thay dong REVISION trong ' + name
            for n in LIVE:
                z.getinfo(APP + 'livedata/' + n)
            assert APP + 'livedata/pc9286_mobile_ios.ucas' in z.NameToInfo
        print('OK  %-20s %s (%.0f MB)' % (name, src.name, src.stat().st_size / 1e6))
    return manifest


def build(name, src, out, manifest):
    with zipfile.ZipFile(src) as z:
        before = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}
        new = {APP + 'livedata/' + n: (LX / n).read_bytes() for n in LIVE}
        for sub in ('', 'bridge/'):
            arc = APP + sub + 'efootxi_livedata.py'
            new[arc] = z.read(arc).replace(OLD_REV, NEW_REV)
    tmp = out.with_suffix('.ipa.building')
    print('[%s] chep %s ...' % (name, src.name), flush=True)
    shutil.copyfile(src, tmp)
    z = zipfile.ZipFile(tmp, 'a')
    for arc, data in new.items():
        old = z.getinfo(arc)
        z.filelist.remove(old); del z.NameToInfo[arc]
        zi = zipfile.ZipInfo(arc, time.localtime()[:6])
        zi.external_attr, zi.create_system, zi.compress_type = old.external_attr, old.create_system, old.compress_type
        z.writestr(zi, data)
        print('   thay', arc[len(APP):], flush=True)
    z.close()
    print('[%s] kiem tra ...' % name, flush=True)
    z = zipfile.ZipFile(tmp)
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)), 'trung ten file trong IPA'
    assert set(names) == set(before), 'so file trong IPA bi doi'
    for i in z.infolist():
        if i.filename not in new:
            assert (i.CRC, i.file_size) == before[i.filename], 'file khac bi doi: ' + i.filename
    for arc, data in new.items():
        assert sha(z.read(arc)) == sha(data), 'SHA lech: ' + arc
    for r in manifest:
        b = z.read(APP + 'livedata/' + r['name'])
        assert len(b) == r['size'] and sha(b) == r['sha256'], 'Live Update lech: ' + r['name']
    for sub in ('', 'bridge/'):
        assert NEW_REV in z.read(APP + sub + 'efootxi_livedata.py')
    pm = z.getinfo('Payload/PESmobile.app/PESmobile')
    assert z.testzip() is None, 'IPA co file loi CRC'
    z.close()
    tmp.replace(out)
    print('XONG [%s] %s  (%.0f MB, %d file, 115 file Live Update dung SHA, PESmobile quyen %o)'
          % (name, out, out.stat().st_size / 1e6, len(names), pm.external_attr >> 16 & 0o777), flush=True)


if __name__ == '__main__':
    m = check_inputs()
    if '--kiem-tra' in sys.argv:
        print('Kiem tra dau vao: dat. Chua ghi file nao.')
        sys.exit(0)
    for job in JOBS:
        build(*job, m)
    print('HOAN TAT 3 IPA.')
