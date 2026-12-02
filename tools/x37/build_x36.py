"""x36: x35 + sửa My League (lỗi CMD_GET_SEASON_INFO) — efootxi 1.8.1 gateway trên x34 (iOS). Builds Goc + Buff IPAs from the x34 IPAs and the overlay zips.

    python build_x36.py            (cả hai bản)      python build_x36.py Buff      (một bản)

Không sửa IPA nguồn. Mọi file không đổi được chép nguyên byte (giữ CRC / kích thước nén). Có kiểm tra lại toàn bộ.
"""
import hashlib, json, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EF = Path(__file__).resolve().parents[2]          # D:\Efootxi2027-iOS
APP = 'Payload/PESmobile.app/efootxi/'
SRC = {v: EF / 'out/x34' / ('Efootxi-China-V22-EFX-x34-%s.ipa' % v) for v in ('Goc', 'Buff')}
DST = {v: EF / 'out/x36' / ('Efootxi-China-181-EFX-x36-%s.ipa' % v) for v in ('Goc', 'Buff')}
CHUNK = 1 << 20
KEEP_SHA = ('Payload/PESmobile.app/PESmobile', 'Payload/PESmobile.app/Frameworks/ZiruOffline.dylib',
            APP + 'livedata/dt870_mobile_ios.cpk', APP + 'livedata/native-manifest.json', APP + 'china/base.zip')


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def sha_member(z, name):
    h = hashlib.sha256()
    with z.open(name) as f:
        for b in iter(lambda: f.read(CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def raw_copy(src_fp, zin_info, zout):
    src_fp.seek(zin_info.header_offset)
    header = src_fp.read(30)
    if header[:4] != b'PK\x03\x04':
        raise SystemExit('Hỏng local header: ' + zin_info.filename)
    name_len = int.from_bytes(header[26:28], 'little'); extra_len = int.from_bytes(header[28:30], 'little')
    src_fp.seek(zin_info.header_offset + 30 + name_len + extra_len)
    info = zipfile.ZipInfo(zin_info.filename, zin_info.date_time)
    for field in ('compress_type', 'comment', 'create_system', 'create_version', 'extract_version',
                  'external_attr', 'CRC', 'compress_size', 'file_size', 'internal_attr'):
        setattr(info, field, getattr(zin_info, field))
    info.flag_bits = zin_info.flag_bits & ~0x08
    info.extra = b''
    fp = zout.fp
    fp.seek(zout.start_dir)
    info.header_offset = fp.tell()
    fp.write(info.FileHeader(zip64=info.file_size > 0xFFFFFFFF or info.compress_size > 0xFFFFFFFF))
    left = zin_info.compress_size
    while left:
        block = src_fp.read(min(CHUNK, left))
        if not block:
            raise SystemExit('IPA nguồn bị cụt: ' + zin_info.filename)
        fp.write(block); left -= len(block)
    zout.start_dir = fp.tell()
    zout.filelist.append(info); zout.NameToInfo[info.filename] = info; zout._didModify = True


def add_file(zout, name, data, template=None):
    out = zipfile.ZipInfo(name, (2026, 11, 24, 12, 0, 0))
    out.compress_type = zipfile.ZIP_DEFLATED
    out.external_attr = template.external_attr if template is not None else (0o100644 << 16)
    out.create_system = 3
    zout.writestr(out, data, compresslevel=6)


def build(variant):
    src, dst = SRC[variant], DST[variant]
    if not src.is_file():
        raise SystemExit('Không thấy IPA nguồn: %s' % src)
    with zipfile.ZipFile(HERE / ('x36-overlay-%s.zip' % variant)) as ov:
        meta = json.loads(ov.read('_overlay.json'))
        changes = {APP + r['path']: ov.read(r['path']) for r in meta['files']}
        for r in meta['files']:
            if hashlib.sha256(changes[APP + r['path']]).hexdigest() != r['sha256']:
                raise SystemExit('Overlay hỏng: ' + r['path'])
    before = sha_file(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + '.building')
    if tmp.exists():
        tmp.unlink()
    print('[%s] dựng %s (%d file thay/thêm)' % (variant, dst.name, len(changes)), flush=True)
    with zipfile.ZipFile(src) as zin:
        assert zin.read(APP + 'gateway-release/efx-bundle-release.txt').decode().strip().endswith('-x34'), 'IPA nguồn không phải x34'
        old_names = set(zin.namelist())
        with src.open('rb') as stream, zipfile.ZipFile(tmp, 'x', allowZip64=True) as zout:
            for info in zin.infolist():
                if info.filename in changes:
                    add_file(zout, info.filename, changes[info.filename], info)
                else:
                    raw_copy(stream, info, zout)
            for name in sorted(set(changes) - old_names):
                add_file(zout, name, changes[name])
    print('[%s] kiểm tra CRC toàn bộ, file thay, file giữ nguyên' % variant, flush=True)
    with zipfile.ZipFile(src) as old, zipfile.ZipFile(tmp) as new:
        assert new.testzip() is None
        names = new.namelist()
        assert len(names) == len(set(names)) and set(names) == set(old.namelist()) | set(changes)
        for name, data in changes.items():
            assert new.read(name) == data, name
        for name in old.namelist():
            if name not in changes:
                a, b = old.getinfo(name), new.getinfo(name)
                assert (a.CRC, a.file_size, a.compress_size) == (b.CRC, b.file_size, b.compress_size), name
        for name in KEEP_SHA:
            assert sha_member(old, name) == sha_member(new, name), name
        assert new.read(APP + 'gateway-release/efx-bundle-release.txt').decode().strip().endswith('-x36')
    assert sha_file(src) == before, 'IPA nguồn bị thay đổi'
    if dst.exists():
        dst.unlink()
    tmp.replace(dst)
    digest = sha_file(dst)
    dst.with_name(dst.name + '.sha256').write_text(digest + '  ' + dst.name + '\n', encoding='utf-8')
    report = dict(variant=variant, path=str(dst), bytes=dst.stat().st_size, sha256=digest, base_sha256=before,
                  changed_files=len(changes), new_files=sum(1 for r in meta['files'] if r['new']),
                  zip_crc_verified=True, unrelated_files_preserved=True, device_play_tested=False, requires_signing=True)
    dst.with_suffix('.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('XONG', dst, digest, flush=True)
    return report


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    rows = [build(v) for v in (sys.argv[1:] or ['Goc', 'Buff'])]
    (HERE / 'x36-build-results.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
