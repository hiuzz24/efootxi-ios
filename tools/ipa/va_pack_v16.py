"""Them goi huyen thoai V16 (9 the) vao IPA offline out\\Efootxi-China.ipa. CHI THEM, khong de file cu.

Can san (Claude da dat vao dung cho):
  livedata-extra\\dt870_mobile_ios.cpk      bang cau thu: giu nguyen 46.618 dong cu, them 9 dong moi
  livedata-extra\\pc9297_mobile_ios.*       72 package moi (4 mat, 18 anh, 18 anh the), khong trung package nao cua game
  D:\\PES2027\\pes2027-mod\\ios\\efootxi\\legend_cards.json, efootxi_catalogue.py   15 the huyen thoai (6 cu + 9 moi)
Viec script lam: cap nhat native-manifest.json, sao luu IPA (1 lan), ghi 9 file vao IPA, doc lai kiem tra.
Chi dung thu vien chuan cua Python."""
import hashlib, json, shutil, sys, time, zipfile
from pathlib import Path

EF = Path(r'D:\Efootxi2027-iOS'); MOD = Path(r'D:\PES2027\pes2027-mod')
if len(sys.argv) > 2:                      # test: va_pack_v16.py <EF> <MOD>
    EF, MOD = Path(sys.argv[1]), Path(sys.argv[2])
LX = EF / 'livedata-extra'; IPA = EF / 'out' / 'Efootxi-China.ipa'
APP = 'Payload/PESmobile.app/efootxi/'
SRC = 'efootxi-ios 73efootball V16 legends-v10: 54 new packages only (4 faces, 18 portraits) + 18 card art (BGRA8, faces 1024)'
EXPECT = {'dt870_mobile_ios.cpk': '63035688013bcfea278d3bf70db93f27295140816e286cc75b65ade0c38d2095'}

def rec(p):
    b = p.read_bytes(); return len(b), hashlib.sha256(b).hexdigest()

def main():
    for n, sha in EXPECT.items():
        assert rec(LX / n)[1] == sha, n + ' chua dung ban moi (chep lai file Claude gui)'
    for e in ('pak', 'ucas', 'utoc'):
        assert (LX / ('pc9297_mobile_ios.' + e)).is_file(), 'thieu pc9297_mobile_ios.' + e
    cards = json.loads((MOD / 'ios' / 'efootxi' / 'legend_cards.json').read_text(encoding='utf-8'))
    assert len(cards) == 15, 'legend_cards.json phai co 15 the'
    assert '580542676376992' in (MOD / 'ios' / 'efootxi' / 'efootxi_catalogue.py').read_text(encoding='utf-8'), \
        'efootxi_catalogue.py chua dung ban moi (chep lai file Claude gui)'

    man = LX / 'native-manifest.json'; d = json.loads(man.read_text())
    names = {r['name'] for r in d}
    for e in ('pak', 'ucas', 'utoc'):
        n = 'pc9297_mobile_ios.' + e
        if n not in names:
            d.append({'name': n, 'size': 0, 'sha256': '', 'source': SRC})
    for r in d:
        if r['name'].startswith(('dt870', 'pc9291', 'pc9297')):
            r['size'], r['sha256'] = rec(LX / r['name'])
    STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata'
    for r in d:
        f = LX / r['name'] if (LX / r['name']).is_file() else STAGE / r['name']
        assert rec(f) == (r['size'], r['sha256']), 'manifest lech: ' + r['name']
    man.write_text(json.dumps(d, indent=1))
    print('native-manifest.json: %d file' % len(d))

    files = {APP + 'livedata/' + n: LX / n for n in
             ['dt870_mobile_ios.cpk', 'native-manifest.json'] + [p + '_mobile_ios.' + e for p in ('pc9291', 'pc9297') for e in ('pak', 'ucas', 'utoc')]}
    files[APP + 'legend_cards.json'] = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
    for sub in ('', 'bridge/'):
        files[APP + sub + 'efootxi_catalogue.py'] = MOD / 'ios' / 'efootxi' / 'efootxi_catalogue.py'

    backup = IPA.with_name('Efootxi-China.truoc-v16.ipa')
    if not backup.exists():
        print('sao luu IPA ->', backup.name, '(1 lan)'); shutil.copyfile(IPA, backup)
    z = zipfile.ZipFile(IPA, 'a', compression=zipfile.ZIP_DEFLATED)
    ref = z.getinfo(APP + 'efootxi_ios.py')
    for name in files:   # never touch anything else: only these paths, all inside efootxi/
        assert name.startswith(APP)
    for arc, src in files.items():
        old = z.NameToInfo.get(arc)
        if old:
            z.filelist.remove(old); del z.NameToInfo[arc]
        zi = zipfile.ZipInfo(arc, time.localtime()[:6]); zi.external_attr = (old or ref).external_attr
        zi.create_system = (old or ref).create_system; zi.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(zi, src.read_bytes(), compresslevel=6)
    z.close()
    z = zipfile.ZipFile(IPA)
    for arc, src in files.items():
        assert hashlib.sha256(z.read(arc)).digest() == hashlib.sha256(src.read_bytes()).digest(), arc
    assert len(z.namelist()) == len(set(z.namelist())), 'trung ten trong IPA'
    z.close()
    STAGE_APP = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
    if STAGE_APP.is_dir():
        shutil.copyfile(MOD / 'ios' / 'efootxi' / 'legend_cards.json', STAGE_APP / 'legend_cards.json')
        for sub in ('', 'bridge/'):
            if (STAGE_APP / sub).is_dir():
                shutil.copyfile(MOD / 'ios' / 'efootxi' / 'efootxi_catalogue.py', STAGE_APP / (sub + 'efootxi_catalogue.py'))
    print('XONG: da them 9 the huyen thoai V16 vao', IPA)
    print('Tiep theo: bam gui_ipa_sang_esign.bat (ban offline) va D:\\Efootxi2027-Online\\dong_goi_ipa_online.bat (ban online).')

main()
