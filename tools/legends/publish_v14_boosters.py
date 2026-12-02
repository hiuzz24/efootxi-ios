"""Publish the audited booster inputs to the active source/staging folders."""
import hashlib
import json
from pathlib import Path
from paths import EF, MOD, TG

review = EF / 'review/booster-v14-20261025'
prepared = review / 'prepared'
assert json.loads((review / 'migration-test-results.json').read_bytes())
source = MOD / 'ios/efootxi'
stage = EF / 'stage/Payload/PESmobile.app/efootxi'
cpk = (prepared / 'dt870_mobile_ios.cpk').read_bytes()
manifest = (prepared / 'native-manifest.json').read_bytes()
record = next(r for r in json.loads(manifest) if r['name'] == 'dt870_mobile_ios.cpk')
assert hashlib.sha256(cpk).hexdigest() == record['sha256'] and len(cpk) == record['size']
catalogue = (source / 'efootxi_catalogue_toggle.py').read_bytes()
live = (source / 'efootxi_livedata.py').read_bytes()
assert b'def _refresh_legend_boosters' in catalogue
assert b'REVISION = 2026102501' in live
files = {}
for name in ('legend_cards.json', 'legend_cards_buffed.json'):
    data = (prepared / name).read_bytes()
    files[source / name] = data
    files[stage / name] = data
roots = [EF / 'livedata-extra', stage / 'livedata']
legacy_export = TG / '1_iOS_Converted_Ready_LiveUpdate_Fix'
if legacy_export.is_dir():
    roots.append(legacy_export)
for root in roots:
    assert root.is_dir()
    files[root / 'dt870_mobile_ios.cpk'] = cpk
    files[root / 'native-manifest.json'] = manifest
if legacy_export.is_dir():
    files[legacy_export / 'legend_cards.json'] = files[source / 'legend_cards.json']
files[source / 'efootxi_catalogue.py'] = catalogue
for sub in ('', 'bridge'):
    files[stage / sub / 'efootxi_catalogue.py'] = catalogue
    files[stage / sub / 'efootxi_livedata.py'] = live
for path, data in files.items():
    compile(data, path.name, 'exec') if path.suffix == '.py' else None
    temporary = path.with_name(path.name + '.booster-updating')
    temporary.write_bytes(data)
    assert hashlib.sha256(temporary.read_bytes()).digest() == hashlib.sha256(data).digest()
    temporary.replace(path)
(review / 'published-inputs.json').write_text(json.dumps(
    [dict(path=str(path), sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)) for path, data in files.items()],
    indent=2), encoding='utf-8')
print('Published', len(files), 'source/stage/data files; revision 2026102501.')
