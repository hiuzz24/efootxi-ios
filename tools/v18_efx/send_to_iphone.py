"""Copy the verified V18 EFX IPAs to ESign Downloads on iPhone and verify SHA-256."""
import asyncio, hashlib, json, sys, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from pymobiledevice3.usbmux import list_devices
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

WORK = Path(r'D:\Efootxi2027-iOS\tools\v18_efx')
REPORT = WORK / 'v18-efx-iphone-transfer.json'
DEST = '/Documents/Downloads'
CHUNK = 4 * 1024 * 1024

def save(report):
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

async def remote_hash(afc, path, size):
    h = hashlib.sha256()
    handle = await afc.fopen(path, 'r')
    done = 0
    next_progress = 256 * 1024 * 1024
    try:
        while done < size:
            data = await afc.fread(handle, min(CHUNK, size - done))
            if not data:
                raise RuntimeError('Unexpected EOF during device readback')
            h.update(data)
            done += len(data)
            if done >= next_progress:
                print('  verify', done * 100 // size, '%', flush=True)
                next_progress += 256 * 1024 * 1024
    finally:
        await afc.fclose(handle)
    return h.hexdigest()

async def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

    builds = json.loads((WORK / 'build-results.json').read_bytes())
    rows = []
    for build in builds:
        path = Path(build['path'])
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        assert digest == build['sha256'] == path.with_suffix('.ipa.sha256').read_text(encoding='utf-8').split()[0]
        assert path.stat().st_size == build['bytes']
        rows.append(dict(source=str(path), name=path.name, bytes=build['bytes'], sha256=digest))
        print('Local SHA-256 OK:', path.name, flush=True)

    devices = await asyncio.wait_for(list_devices(), timeout=15)
    devices = [d for d in devices if str(d.connection_type).upper() == 'USB']
    assert len(devices) == 1, 'Expected exactly one connected USB iPhone'
    ld = await asyncio.wait_for(create_using_usbmux(serial=devices[0].serial, connection_type='USB'), timeout=20)
    report = dict(device_name=ld.display_name, ios=ld.product_version, destination='ESign / Downloads',
                  started=datetime.now(timezone(timedelta(hours=7))).isoformat(), files=[], signed=False, installed=False, complete=False)
    save(report)
    print('Connected:', ld.display_name, 'iOS', ld.product_version, flush=True)

    async with await HouseArrestService.create(ld, 'p3.xyz.yyyue.esign') as afc:
        assert await afc.isdir(DEST)
        space = await afc.get_device_info()
        assert int(space['FSFreeBytes']) > sum(r['bytes'] for r in rows) + 1024**3, 'Insufficient phone storage'
        for r in rows:
            target = DEST + '/' + r['name']
            if await afc.exists(target):
                if int((await afc.stat(target))['st_size']) == r['bytes'] and await remote_hash(afc, target, r['bytes']) == r['sha256']:
                    r.update(remote_path=target, full_remote_sha256_verified=True, already_present=True)
                    report['files'].append(r)
                    save(report)
                    print('Already verified:', target, flush=True)
                    continue
                target = DEST + '/' + Path(r['name']).stem + '-' + str(time.time_ns()) + '.ipa'
            assert not await afc.exists(target)
            temporary = target + '.uploading-' + str(time.time_ns())
            print('Uploading:', r['name'], 'bytes', r['bytes'], flush=True)
            handle = await afc.fopen(temporary, 'w')
            done = 0
            next_progress = 256 * 1024 * 1024
            try:
                with Path(r['source']).open('rb') as stream:
                    while data := stream.read(CHUNK):
                        await afc.fwrite(handle, data)
                        done += len(data)
                        if done >= next_progress:
                            print('  upload', done * 100 // r['bytes'], '%', flush=True)
                            next_progress += 256 * 1024 * 1024
            finally:
                await afc.fclose(handle)
            assert done == r['bytes'] and int((await afc.stat(temporary))['st_size']) == r['bytes']
            print('Reading back complete file:', r['name'], flush=True)
            actual = await remote_hash(afc, temporary, r['bytes'])
            assert actual == r['sha256'], 'Phone SHA-256 mismatch: ' + r['name']
            await afc.rename(temporary, target)
            assert int((await afc.stat(target))['st_size']) == r['bytes']
            r.update(remote_path=target, full_remote_sha256_verified=True, remote_sha256=actual, already_present=False)
            report['files'].append(r)
            save(report)
            print('VERIFIED ON IPHONE:', target, flush=True)

    report.update(complete=len(report['files']) == 2, finished=datetime.now(timezone(timedelta(hours=7))).isoformat())
    save(report)
    print('ALL V18 EFX IPAS COPIED AND VERIFIED:', REPORT, flush=True)

if __name__ == '__main__':
    asyncio.run(main())
