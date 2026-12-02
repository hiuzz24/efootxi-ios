"""x35: manual data import (art packs + dt870) prepared on the PC by nhap_data_efootxi.bat.

The user copies the folder "Efootxi-Import" (import.json + files) anywhere in the app's Documents (Files app or
3uTools). On the next launch every file is checked (size + SHA-256), moved into <data root>/livedata and linked into
pak/ cpk/ Download/ exactly like the packs shipped in the IPA, and the Live Update version file lists them. A newer
import replaces the previous one. Nothing is installed if any file fails its check.
"""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

FOLDER = 'Efootxi-Import'
INSTALLED = 'efx-import.json'
NAME_OK = set('abcdefghijklmnopqrstuvwxyz0123456789_.-')


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _valid_name(name):
    return (isinstance(name, str) and 0 < len(name) < 80 and set(name.lower()) <= NAME_OK
            and name.endswith(('.pak', '.ucas', '.utoc', '.cpk')) and not name.startswith('.'))


def _find(documents):
    docs = Path(documents)
    found = []
    for depth_glob in ('', '*/', '*/*/'):
        for manifest in docs.glob(depth_glob + FOLDER + '/import.json'):
            found.append(manifest.parent)
    return sorted(set(found), key=lambda p: p.stat().st_mtime)


def installed(root):
    path = Path(root) / 'livedata' / INSTALLED
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return None


def records(root):
    data = installed(root)
    return {r['name']: dict(name=r['name'], size=r['size'], sha256=r['sha256']) for r in (data or {}).get('files', [])}


def collect(documents, root, emit, support=None):
    """Install the newest Efootxi-Import folder found in Documents (verified first, then moved)."""
    result = None
    for folder in _find(documents):
        try:
            manifest = json.loads((folder / 'import.json').read_text(encoding='utf-8'))
            files = manifest.get('files')
            if manifest.get('schema') != 1 or not isinstance(files, list) or not files:
                raise ValueError('import.json không hợp lệ')
            for row in files:
                if not _valid_name(row.get('name')):
                    raise ValueError('tên file không hợp lệ: %r' % row.get('name'))
                p = folder / row['name']
                if not p.is_file() or p.stat().st_size != row['size']:
                    raise ValueError('thiếu hoặc sai kích thước: ' + row['name'])
                emit('import_checking', file=row['name'])
                if digest(p) != row['sha256']:
                    raise ValueError('sai SHA-256: ' + row['name'])
            target = Path(root) / 'livedata'
            target.mkdir(parents=True, exist_ok=True)
            for row in files:
                dst = target / row['name']
                tmp = dst.with_name(dst.name + '.importing')
                try:
                    os.replace(folder / row['name'], tmp)
                except OSError:
                    shutil.copyfile(folder / row['name'], tmp)
                if digest(tmp) != row['sha256']:
                    tmp.unlink(missing_ok=True)
                    raise ValueError('chép lỗi: ' + row['name'])
                os.replace(tmp, dst)
            old = records(root)
            for name in set(old) - {r['name'] for r in files}:
                (target / name).unlink(missing_ok=True)   # superseded by this import
            installed_doc = dict(manifest, installed_at=int(time.time()))
            (target / INSTALLED).write_text(json.dumps(installed_doc, ensure_ascii=False, indent=1), encoding='utf-8')
            if support:
                Path(support, INSTALLED).write_text(json.dumps(installed_doc, ensure_ascii=False), encoding='utf-8')
            done = folder.with_name(FOLDER + '.da-cai-' + time.strftime('%Y%m%d-%H%M%S'))
            os.replace(folder, done)
            emit('import_installed', id=manifest.get('id'), files=len(files), moved_to=str(done))
            result = manifest.get('id')
        except Exception as error:
            emit('import_failed', folder=str(folder), error=str(error))
    return result


def link(root, recs, emit):
    """Same placement as efootxi_resources.install_native_live: livedata/<name>, linked from pak|cpk and Download."""
    root = Path(root)
    for name, record in recs.items():
        source = root / 'livedata' / name
        if not source.is_file() or source.stat().st_size != record['size']:
            raise ValueError('Gói import bị thiếu: ' + name)
        group = 'cpk' if name.endswith('.cpk') else 'pak'
        for folder in (group, 'Download'):
            link_path = root / folder / name
            link_path.parent.mkdir(parents=True, exist_ok=True)
            if link_path.is_symlink():
                if os.readlink(link_path) == '../livedata/' + name:
                    continue
                link_path.unlink()
            elif link_path.exists():
                if link_path.stat().st_size == record['size'] and digest(link_path) == record['sha256']:
                    continue
                os.replace(link_path, link_path.with_name(link_path.name + '.previous-' + str(time.time_ns())))
            try:
                os.symlink('../livedata/' + name, link_path)
            except OSError:
                shutil.copy2(source, link_path)
    emit('import_linked', files=len(recs))
