"""Repair Live Update metadata in a new IPA; the source IPA stays untouched."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import zipfile

from make_extra_pak import Toc, parse_header

APP = 'Payload/PESmobile.app/efootxi/'
BAD_PAK_SHA256 = '8dd690077eb9023c0249d1ec033d820659ba7086dc67c865eacad72a6fc6a70b'
DONOR_SHA256 = '48b11fa419ae6a69c244afd993688438487ae379db70c0f6ee993421396bfa17'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def repair(source, output, work):
    if output.exists() or source.resolve() == output.resolve():
        raise FileExistsError('Output must be a new IPA')
    work.mkdir(parents=True, exist_ok=True)
    modules = Path(__file__).resolve().parents[1] / 'ios/efootxi'
    sys.path.insert(0, str(modules))
    from efootxi_livedata import REVISION
    changes, audit = {}, []
    with zipfile.ZipFile(source) as original:
        records = json.loads(original.read(APP + 'livedata/native-manifest.json'))
        for row in records:
            name = row['name']
            if Path(name).name != name:
                raise ValueError('Invalid manifest path')
            data = original.read(APP + 'livedata/' + name)
            if len(data) != row['size'] or sha(data) != row['sha256']:
                raise ValueError('Input does not match its manifest: ' + name)
            (work / name).write_bytes(data)
        donor = (work / 'pc9290_mobile_ios.pak').read_bytes()
        if len(donor) != 365 or sha(donor) != DONOR_SHA256:
            raise ValueError('Unexpected empty native PAK donor')
        for row in records:
            path = work / row['name']
            if path.suffix == '.pak' and row['sha256'] == BAD_PAK_SHA256:
                # This specific 268-byte placeholder has no FPakInfo magic.
                # Assets are in the paired UCAS. Use the verified empty V11 PAK.
                path.write_bytes(donor)
                changes[APP + 'livedata/' + path.name] = donor
        for path in sorted(work.glob('*.utoc')):
            toc = Toc(str(path))
            if toc.flags & 4:
                raise ValueError('Signed TOCs require a separate signing procedure')
            header = parse_header(toc.read(next(i for i, c in enumerate(toc.ids) if c[11] == 10)))
            raw = bytearray(toc.raw)
            hs, count, blocks, stride, methods, width = struct.unpack_from('<6I', raw, 20)
            directory_bytes = struct.unpack_from('<I', raw, 48)[0]
            metadata = hs + count * 22 + blocks * stride + methods * width + directory_bytes
            if metadata + count * 33 != len(raw):
                raise ValueError('Unexpected TOC metadata layout: ' + path.name)
            repaired = []
            for index in range(count):
                payload = toc.read(index)
                if len(payload) != toc.ol[index][1]:
                    raise ValueError('Truncated chunk: ' + path.name)
                digest = hashlib.sha1(payload).digest()
                start = metadata + index * 33
                if raw[start:start + 20] != digest:
                    raw[start:start + 20] = digest
                    repaired.append(index)
            if repaired:
                if path.stem not in ('pc9290_mobile_ios', 'pc9292_mobile_ios'):
                    raise ValueError('Unexpected input corruption: ' + path.name)
                path.write_bytes(raw)
                changes[APP + 'livedata/' + path.name] = bytes(raw)
            verified = Toc(str(path))
            for index in range(count):
                if hashlib.sha1(verified.read(index)).digest() != verified.metas[index][:20]:
                    raise ValueError('Chunk verification failed: ' + path.name)
            audit.append(dict(name=path.name, chunks=count, packages=len(header['pids']),
                              corrected_chunk_hashes=repaired, payload_changed=False))
        for row in records:
            data = (work / row['name']).read_bytes()
            row.update(size=len(data), sha256=sha(data))
        changes[APP + 'livedata/native-manifest.json'] = json.dumps(records, indent=2).encode()
        for name in ('efootxi_ios.py', 'efootxi_livedata.py'):
            payload = (modules / name).read_bytes()
            for folder in ('', 'bridge/'):
                changes[APP + folder + name] = payload
        receipt = json.loads(original.read(APP + 'build-receipt.json'))
        receipt['live_update_repair'] = dict(revision=REVISION,
            repaired_empty_paks=24, repaired_chunk_hashes=4,
            verified_before_version_publish=True, device_play_tested=False)
        changes[APP + 'build-receipt.json'] = json.dumps(receipt, indent=2).encode()
        if sum(n.endswith('.pak') for n in changes) != 24:
            raise ValueError('Unexpected number of malformed PAKs')
        if sum(len(r['corrected_chunk_hashes']) for r in audit) != 4:
            raise ValueError('Unexpected number of stale chunk hashes')
        output.parent.mkdir(parents=True, exist_ok=True)
        partial = output.with_suffix('.ipa.partial')
        if partial.exists():
            raise FileExistsError(partial)
        print('Writing new IPA; preserving all other entries', flush=True)
        with zipfile.ZipFile(partial, 'w', allowZip64=True) as target:
            existing = set()
            for entry in original.infolist():
                existing.add(entry.filename)
                info = copy.copy(entry)
                if info.filename in changes:
                    target.writestr(info, changes[info.filename])
                else:
                    with original.open(entry) as src, target.open(info, 'w', force_zip64=entry.file_size >= 2**31) as dst:
                        shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
            for name in changes.keys() - existing:
                info = zipfile.ZipInfo(name)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                target.writestr(info, changes[name])
        print('Checking ZIP CRC and unchanged resources', flush=True)
        with zipfile.ZipFile(partial) as verified:
            bad = verified.testzip()
            if bad:
                raise ValueError('ZIP CRC failure: ' + bad)
            for entry in original.infolist():
                actual = verified.getinfo(entry.filename)
                if entry.filename not in changes and (actual.CRC, actual.file_size) != (entry.CRC, entry.file_size):
                    raise ValueError('Unrelated entry changed: ' + entry.filename)
            for name, expected in changes.items():
                if verified.read(name) != expected:
                    raise ValueError('Replacement verification failed: ' + name)
            for row in records:
                data = verified.read(APP + 'livedata/' + row['name'])
                if sha(data) != row['sha256'] or len(data) != row['size']:
                    raise ValueError('Rebuilt resource mismatch')
        partial.rename(output)
    with output.open('rb') as stream:
        checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
    report = dict(source=str(source), output=str(output), sha256=checksum,
                  revision=REVISION, files=len(records), changed_entries=sorted(changes), containers=audit,
                  zip_crc_verified=True, device_play_tested=False)
    output.with_suffix('.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    output.with_suffix('.sha256').write_text(checksum + '  ' + output.name + '\n', encoding='ascii')
    print(json.dumps({k: v for k, v in report.items() if k not in ('changed_entries', 'containers')}, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    repair(args.source, args.output, args.work)
