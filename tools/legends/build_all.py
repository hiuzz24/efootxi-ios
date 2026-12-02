"""Import V16 legends (once), rebuild pc9295 + dt870, refresh livedata-extra/native-manifest.json, patch the IPA in place.
Usage: python build_all.py            (build + patch IPA)
       python build_all.py --no-ipa   (build only)"""
import subprocess, sys, json, hashlib, zipfile, time, os
from paths import *
here = os.path.dirname(os.path.abspath(__file__))
for script in ('add_v16_legends.py', 'build_art.py', 'build_dt870.py', 'build_payloads.py', os.path.join('..', 'assets11', 'build_pc9296.py')):
    subprocess.run([sys.executable, os.path.join(here, script)], check=True)
def rec(p): b = open(p, 'rb').read(); return len(b), hashlib.sha256(b).hexdigest()
man = LX / 'native-manifest.json'; d = json.loads(man.read_text())
SOURCES_TEXT = {'pc9295': 'efootxi-ios R9 Epic + Henry Epic card art and Henry face (BGRA8)',
                'pc9296': 'efootxi-ios Android 11.0.1 assetpacks: 42 faces, portraits, emblems, kit thumbnails, 0601_493 (BGRA8)',
                'pc9297': 'efootxi-ios 73efootball V16 legends-v10: 54 new packages only (4 faces, 18 portraits) + 18 card art (BGRA8, faces 1024)'}
names = {r['name'] for r in d}
for stem, text in SOURCES_TEXT.items():
    for e in ('pak', 'ucas', 'utoc'):
        n = stem + '_mobile_ios.' + e
        if n not in names and (LX / n).is_file():
            d.append({'name': n, 'size': 0, 'sha256': '', 'source': text})
for r in d:
    if r['name'].startswith(('dt870', 'pc9295', 'pc9296', 'pc9297')):
        r['size'], r['sha256'] = rec(LX / r['name'])
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'livedata'
for r in d:
    f = LX / r['name'] if (LX / r['name']).is_file() else STAGE / r['name']
    assert rec(f) == (r['size'], r['sha256']), r['name']
man.write_text(json.dumps(d, indent=1))
print('manifest ok', len(d))
if '--no-ipa' in sys.argv: sys.exit(0)
APP = 'Payload/PESmobile.app/efootxi/livedata/'
files = {APP + n: LX / n for n in ['dt870_mobile_ios.cpk', 'native-manifest.json'] + [p + '_mobile_ios.' + e for p in ('pc9295', 'pc9296', 'pc9297') for e in ('pak', 'ucas', 'utoc')]}
files['Payload/PESmobile.app/efootxi/legend_cards.json'] = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
for name in ('efootxi_ios.py', 'efootxi_catalogue.py'):
    for sub in ('', 'bridge/'):
        files['Payload/PESmobile.app/efootxi/' + sub + name] = MOD / 'ios' / 'efootxi' / name
z = zipfile.ZipFile(IPA, 'a', compression=zipfile.ZIP_DEFLATED)
ref = z.getinfo('Payload/PESmobile.app/efootxi/efootxi_ios.py')
for arc, src in files.items():
    old = z.NameToInfo.get(arc)
    if old: z.filelist.remove(old); del z.NameToInfo[arc]
    zi = zipfile.ZipInfo(arc, time.localtime()[:6]); zi.external_attr = (old or ref).external_attr
    zi.create_system = (old or ref).create_system; zi.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(zi, open(src, 'rb').read(), compresslevel=6)
z.close()
z = zipfile.ZipFile(IPA)
for arc, src in files.items(): assert hashlib.sha256(z.read(arc)).digest() == hashlib.sha256(open(src, 'rb').read()).digest(), arc
STAGE_APP = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
import shutil
for name in ('efootxi_ios.py', 'efootxi_catalogue.py', 'legend_cards.json'):
    for sub in ('', 'bridge/') if name.endswith('.py') else ('',):
        shutil.copyfile(MOD / 'ios' / 'efootxi' / name, STAGE_APP / (sub + name))
print('IPA patched', IPA)
