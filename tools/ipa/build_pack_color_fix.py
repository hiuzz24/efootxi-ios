"""Package the verified cache, catalogue and saved-color repair as a new IPA."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = Path('D:/PES2027/pes2027-mod')
APP = 'Payload/PESmobile.app/'
SOURCE = ROOT / 'out/Efootxi-China-UI-Logs-Fix.ipa'
OUTPUT = ROOT / 'out/Efootxi-China-Pack-Color-Fix.ipa'
BRIDGE_FILES = ('efootxi_ios.py', 'efootxi_catalogue.py', 'country_names.json')
CI_REPORT = ROOT / 'review/missing-packs-20261022/ci-result.json'
PYTHON_TESTS = 15
NATIVE_RENDER = False


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dylib', required=True, type=Path)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--run', required=True)
    args = parser.parse_args()
    before = json.loads(SOURCE.with_suffix('.json').read_text(encoding='utf-8'))
    assert sha(SOURCE) == before['sha256'], 'Source IPA changed'
    assert not OUTPUT.exists(), OUTPUT
    checksum = args.dylib.with_suffix('.dylib.sha256').read_text().split()[0]
    assert sha(args.dylib) == checksum, 'CI adapter checksum mismatch'
    replay = json.loads((ROOT / 'review/missing-packs-20261022/replay-result.json').read_text())
    assert replay['agent_count'] == 38 and replay['restored_pack_draw_valid']
    assert replay['migration_idempotent'] and replay['consumed_history_preserved']
    ci = json.loads(CI_REPORT.read_text(encoding='utf-8-sig'))
    assert ci['headSha'] == args.commit and ci['conclusion'] == 'success'
    assert all(job['conclusion'] == 'success' for job in ci['jobs'])
    stadium = json.loads((ROOT / 'review/missing-packs-20261022/stadium-audit.json').read_text(encoding='utf-8'))
    replacements = {APP + 'Frameworks/ZiruOffline.dylib': args.dylib.read_bytes()}
    for name in BRIDGE_FILES:
        replacements[APP + 'efootxi/bridge/' + name] = (REPO / 'ios/efootxi' / name).read_bytes()
    with zipfile.ZipFile(SOURCE) as original:
        receipt = json.loads(original.read(APP + 'efootxi/build-receipt.json'))
        receipt.update(commit=args.commit, ci_run=args.run, dylib_sha256=checksum,
                       base_ui_logs_ipa_sha256=before['sha256'], device_play_tested=False,
                       requires_signing=True, agent_count=38, restored_pack_ids=replay['restored_ids'],
                       changes=['Keep native temporary image cache paths intact',
                                'Use content hashes for local home banner cache identities',
                                'Restore 30 existing league/position packs without resetting draw history',
                                'Back up and remove legacy color/HDR/gamma overrides from saved config'],
                       color_device_verified=False, home_images_device_verified=False)
        receipt.update(stadium_audit='review/missing-packs-20261022/stadium-audit.json',
                       stadium_assets_changed=False, stadium_rendering_verified=stadium['on_field_rendering_verified'])
        if NATIVE_RENDER:
            receipt['changes'].append('Use hash-verified original iOS base for stadiums, characters, movies and visual effects while preserving China account data')
            receipt.update(native_render_source='existing original iOS base in Documents/pak',
                           requires_existing_ios_base=True, native_base_assets_embedded=False,
                           native_base_manifest_sha256=sha(REPO / 'ios/efootxi/native_base_manifest.json'))
        replacements[APP + 'efootxi/build-receipt.json'] = json.dumps(receipt, ensure_ascii=False, indent=2).encode()
        print('Writing new IPA from verified source', flush=True)
        with zipfile.ZipFile(OUTPUT, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as result:
            found = set()
            for entry in original.infolist():
                info = copy.copy(entry)
                if entry.filename in replacements:
                    result.writestr(info, replacements[entry.filename])
                    found.add(entry.filename)
                else:
                    with original.open(entry) as source, result.open(info, 'w', force_zip64=entry.file_size > 1024**3) as destination:
                        shutil.copyfileobj(source, destination, 4 * 1024 * 1024)
            for name, data in replacements.items():
                if name not in found:
                    result.writestr(name, data)
    print('Verifying every ZIP CRC and preserved entry', flush=True)
    with zipfile.ZipFile(OUTPUT) as result, zipfile.ZipFile(SOURCE) as original:
        assert len(result.namelist()) == len(set(result.namelist())), 'Duplicate ZIP entry'
        assert result.testzip() is None
        for name, data in replacements.items():
            assert result.read(name) == data, name
        for entry in original.infolist():
            if entry.filename not in replacements:
                actual = result.getinfo(entry.filename)
                assert (actual.CRC, actual.file_size) == (entry.CRC, entry.file_size), entry.filename
        executable_sha = hashlib.sha256(result.read(APP + 'PESmobile')).hexdigest()
        assert executable_sha == hashlib.sha256(original.read(APP + 'PESmobile')).hexdigest()
    assert sha(SOURCE) == before['sha256']
    report = {**before, **receipt, 'output': str(OUTPUT), 'bytes': OUTPUT.stat().st_size,
              'sha256': sha(OUTPUT), 'executable_sha256': executable_sha,
              'executable_unchanged': True, 'original_resource_files_preserved': True,
              'zip_crc_verified': True,
              'validation': {'python_regressions': PYTHON_TESTS, 'gateway_replay': replay,
                             'ci_run': args.run, 'ci_success': True, 'device_play_tested': False}}
    OUTPUT.with_suffix('.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    OUTPUT.with_suffix('.sha256').write_text(report['sha256'] + '  ' + OUTPUT.name + '\n')
    print(json.dumps({k: report[k] for k in ('output', 'bytes', 'sha256', 'commit', 'agent_count')}, indent=2), flush=True)


if __name__ == '__main__':
    main()
