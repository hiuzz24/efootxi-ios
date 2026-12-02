"""One Live Update version for the bundled files, login response and local cache."""
import hashlib
import json
import os
from pathlib import Path
import time

REPAIR_BUILD = 'EFX-20261028-R2'
REVISION = 2026110205


def build_version(records, previous=None):
    version = dict(previous or {})
    version.pop('targetAppVersion', None)
    version['version'] = max(int(version.get('version', 0)), REVISION)
    table = records['dt870_mobile_ios.cpk']
    version.update(dt870Hash=table['sha256'], dt870FileSize=table['size'])
    packs = []
    for stem in sorted({n.split('_mobile_ios.')[0] for n in records if n.endswith('.utoc')}):
        entry = {'name': stem}
        for extension, field in (('pak', 'hash'), ('ucas', 'ucas'), ('utoc', 'utoc')):
            record = records[stem + '_mobile_ios.' + extension]
            entry[field] = record['sha256']
            entry[field + 'FileSize'] = record['size']
        packs.append(entry)
    version['dt880'] = packs
    return version


def cipher(data):
    """The client's Read/WriteLiveUpdateVersionFile Vernam cipher."""
    out, state = bytearray(len(data)), 0xDC46AEE8
    for index, byte in enumerate(data):
        word = ((state << 11) ^ (state << 22)) & 0xFFFFFFFF
        word = (state >> 19) ^ (word >> 8)
        word = (word ^ state ^ (state << 11)) & 0xFFFFFFFF
        state = (word >> 8) & 0xFF
        out[index] = byte ^ state
    return bytes(out)


def sync_installed_version(root, records, emit):
    """Publish completion only after every actual Download file passes SHA-256."""
    download = Path(root) / 'Download'
    version = build_version(records)
    for name, record in records.items():
        if Path(name).name != name or '/' in name or '\\' in name:
            raise ValueError('Invalid Live Update filename')
        path = download / name
        with path.open('rb') as stream:
            if (path.stat().st_size != record['size'] or
                    hashlib.file_digest(stream, 'sha256').hexdigest() != record['sha256']):
                raise ValueError('Installed Live Update integrity failed: ' + name)
    target = download / 'version.bin'
    old = target.read_bytes() if target.is_file() else None
    try:
        current = json.loads(cipher(old)) if old is not None else None
    except (ValueError, UnicodeError):
        current = None
    if current == version:
        emit('live_update_version_ready', version=version['version'], files=len(records))
        return version
    stamp = str(time.time_ns())
    if old is not None:
        backup = download / ('version.bin.before-liveupdate-' + stamp)
        with backup.open('xb') as stream:
            stream.write(old)
    payload = cipher((json.dumps(version, separators=(',', ':')) + '\n').encode())
    temporary = download / ('version.bin.installing-' + stamp)
    try:
        with temporary.open('xb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if json.loads(cipher(temporary.read_bytes())) != version:
            raise ValueError('Live Update version did not round-trip')
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    emit('live_update_version_repaired', version=version['version'], files=len(records))
    return version
