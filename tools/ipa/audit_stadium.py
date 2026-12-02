"""Inspect stadium payload identity and structure without claiming device rendering."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, 'D:/PES2027/pes2027-mod/tools')
from make_extra_pak import Toc


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    logs = ROOT / 'review/missing-packs-20261022/Efootxi-China-logs'
    resources = [json.loads(line) for line in (logs/'resources.jsonl').read_text().splitlines()]
    fileio = [json.loads(line) for line in (logs/'fileio.jsonl').read_text().splitlines()]
    packages = []
    for name in ('pc3001', 'pc3011'):
        directory = ROOT / 'verification/china-installed/pak'
        toc = Toc(str(directory / (name + '_mobile_ios.utoc')))
        payload = directory / (name + '_mobile_ios.ucas')
        assert all(offset + compressed <= payload.stat().st_size for offset, compressed, _, _ in toc.blocks)
        identities = []
        for extension in ('pak', 'utoc', 'ucas'):
            ios = directory / (name + '_mobile_ios.' + extension)
            android = directory / (name + '_mobile_and.' + extension)
            digest = sha(ios)
            assert digest == sha(android)
            observed = next((r for r in resources if r.get('path') == 'pak/' + ios.name), None)
            identities.append(dict(name=ios.name, bytes=ios.stat().st_size, sha256=digest,
                                   identical_to_android=True, logged_device_size=observed.get('size') if observed else None))
        formats = Counter()
        examples = []
        candidates = [(path, index) for path, index in toc.files.items()
                      if path.endswith('.uasset') and '/textures/' in path.lower()][:40]
        for path, index in candidates:
            tags = sorted({s.decode() for s in re.findall(rb'PF_[A-Z0-9_]+', toc.read(index))})
            formats.update(tags)
            if tags and len(examples) < 5:
                examples.append(dict(asset=path, pixel_formats=tags))
        opened = sorted({r['requested'].rsplit('/', 1)[-1] for r in fileio
                         if name in r.get('requested', '') and r.get('operation') == 'open' and r.get('result', -1) >= 0})
        packages.append(dict(name=name, files=identities, indexed_files=len(toc.files),
                             stadium_maps=sum(path.endswith('.umap') for path in toc.files),
                             block_ranges_valid=True, sampled_texture_count=len(candidates),
                             sampled_pixel_formats=dict(formats), texture_examples=examples,
                             logged_device_opened_files=opened))
    commands = sorted({json.loads(path.read_text()).get('msgid', '') for path in (logs/'requests').glob('*.request.json')})
    report = dict(packages=packages, captured_commands=commands, usb_device_available=False,
                  on_field_rendering_verified=False, native_ios_conversion_verified=False,
                  finding='The inspected stadium files retain the Android payload under iOS names. Device logs show these container names are opened. Texture samples include ETC2. This audit does not establish whether they render correctly on the device.',
                  changes_to_stadium_assets=[])
    output = ROOT / 'review/missing-packs-20261022/stadium-audit.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(report=str(output), containers=[dict(name=p['name'], indexed_files=p['indexed_files'],
          stadium_maps=p['stadium_maps'], sampled_pixel_formats=p['sampled_pixel_formats']) for p in packages],
          on_field_rendering_verified=False), indent=2), flush=True)


if __name__ == '__main__':
    main()
