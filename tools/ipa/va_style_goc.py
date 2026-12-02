"""Tra Playing Style ve dung goc - 25/10/2026. Nguon: 2 IPA Final hien tai (giu nguyen booster v1.4 va moi thu khac).

Ban ghi tai khoan chinh thuc (2.408 cau thu): the khong co style 2 trong du lieu thi server tra 0, khong tu dien;
the co style 2 (ke ca dang [0, 16] / [x, 9]) thi tra dung nhu du lieu. Vi vay:
  efootxi/efootxi_ios.py, bridge/efootxi_ios.py  -> bo lenh _fill_second_styles(resp) (tu dien style 2 theo vi tri)
  gateway-release/work/tools/player_parameters.py, club_store.py -> ban goc (bo style_pair)
Moi file khac giu nguyen tung byte. IPA Final KHONG bi sua; ket qua ghi ra *-Final-StyleGoc.ipa.

  python tools\\va_style_goc.py            dong 2 IPA
  python tools\\va_style_goc.py --kiem-tra chi kiem tra
"""
import hashlib, os, shutil, sys, time, zipfile
from pathlib import Path

if os.name == 'nt':
    EF, ON = Path(r'D:\Efootxi2027-iOS'), Path(r'D:\Efootxi2027-Online')
else:
    EF, ON = Path.home() / 'mnt' / 'Efootxi2027-iOS', Path.home() / 'mnt' / 'Efootxi2027-Online'
APP = 'Payload/PESmobile.app/efootxi/'
ORIG = EF / 'review' / 'gateway-fix-20261024' / 'original'
JOBS = [('Offline', EF / 'out' / 'Efootxi-China-Final.ipa', EF / 'out' / 'Efootxi-China-Final-StyleGoc.ipa'),
        ('Online', ON / 'out' / 'Efootxi-Online-PRIVATE-Final.ipa', ON / 'out' / 'Efootxi-Online-PRIVATE-Final-StyleGoc.ipa')]
OLD_CALL = b'    _fill_second_styles(resp)'
NEW_CALL = b'    pass  # 25/10: khong tu dien style 2 - server goc tra 0 khi the khong co (_fill_second_styles bo)'
GW = {APP + 'gateway-release/work/tools/' + f: (ORIG / f).read_bytes() for f in ('player_parameters.py', 'club_store.py')}


def patched(z):
    new = dict(GW)
    assert b'def style_pair' not in GW[APP + 'gateway-release/work/tools/player_parameters.py']
    for sub in ('', 'bridge/'):
        arc = APP + sub + 'efootxi_ios.py'; t = z.read(arc)
        if t.count(NEW_CALL) == 1:
            new[arc] = t; continue
        assert t.count(OLD_CALL) == 1, 'khong thay dung 1 lenh _fill_second_styles trong ' + arc
        new[arc] = t.replace(OLD_CALL, NEW_CALL)
        compile(new[arc].decode('utf-8'), arc, 'exec')
    return new


def build(name, src, out, check_only=False):
    with zipfile.ZipFile(src) as z:
        before = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}
        new = {a: b for a, b in patched(z).items() if z.read(a) != b}
    print('OK  %-8s %s (%.0f MB) - se thay %d file: %s' % (name, src.name, src.stat().st_size / 1e6, len(new),
          ', '.join(a[len(APP):] for a in new)), flush=True)
    if check_only:
        return
    tmp = out.with_suffix('.ipa.building')
    shutil.copyfile(src, tmp)
    z = zipfile.ZipFile(tmp, 'a')
    for arc, data in new.items():
        old = z.getinfo(arc); z.filelist.remove(old); del z.NameToInfo[arc]
        zi = zipfile.ZipInfo(arc, time.localtime()[:6])
        zi.external_attr, zi.create_system, zi.compress_type = old.external_attr, old.create_system, old.compress_type
        z.writestr(zi, data)
    z.close()
    z = zipfile.ZipFile(tmp)
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)) and set(names) == set(before), 'danh sach file sai'
    for i in z.infolist():
        if i.filename not in new:
            assert (i.CRC, i.file_size) == before[i.filename], 'file khac bi doi: ' + i.filename
    for arc, data in new.items():
        assert hashlib.sha256(z.read(arc)).digest() == hashlib.sha256(data).digest(), arc
    assert z.getinfo('Payload/PESmobile.app/PESmobile').external_attr >> 16 & 0o111, 'PESmobile mat quyen chay'
    assert z.testzip() is None, 'IPA co file loi CRC'
    z.close()
    tmp.replace(out)
    print('XONG [%s] %s (%.0f MB, %d file, thay %d)' % (name, out, out.stat().st_size / 1e6, len(names), len(new)), flush=True)


if __name__ == '__main__':
    for job in JOBS:
        assert job[1].is_file(), 'thieu ' + str(job[1])
        build(*job, check_only='--kiem-tra' in sys.argv)
    print('Kiem tra dau vao: dat.' if '--kiem-tra' in sys.argv else 'HOAN TAT 2 IPA STYLE GOC.')
