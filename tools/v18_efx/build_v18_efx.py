"""Build eFootXI V18 + EFX (R2 tool, fixed skill/style names, Form A-E, Booster 3, booster 777 +10).

Inputs : out\\Efootxi-China-V18-Goc.ipa and out\\Efootxi-China-V18-Buff.ipa (unchanged, verified by SHA-256)
Outputs: out\\Efootxi-China-V18-EFX-Goc.ipa and out\\Efootxi-China-V18-EFX-Buff.ipa (+ .sha256)

Every untouched entry is copied byte for byte (no recompression). Only the files listed in
manifest.json are replaced/added, and PESmobile gets the 4-region Form A-E patch from
pesmobile_patch.json. The script refuses to overwrite an existing output.
Run with CPython 3.10+ (Windows: dong_ipa_v18_efx.bat).
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EF = HERE.parents[1]
APP = 'Payload/PESmobile.app/'
SOURCES = {
    'Goc': ('Efootxi-China-V18-Goc.ipa', '987467677d97f539020eb236fb3622be80536256216388218c601aa49f8187c8'),
    'Buff': ('Efootxi-China-V18-Buff.ipa', '450a5602dd1bcbeeea9ba899e471b92f6e9c8eeab563efc17a5c7254f13b05dc'),
}
CHUNK = 1 << 20


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(CHUNK), b''):
            h.update(block)
    return h.hexdigest()


def patched_pesmobile(original, patch):
    if hashlib.sha256(original).hexdigest() != patch['source_sha256'] or len(original) != patch['size']:
        raise SystemExit('PESmobile trong IPA V18 không đúng bản gốc mong đợi; dừng để tránh vá sai.')
    data = bytearray(original)
    for p in patch['patches']:
        old, new = bytes.fromhex(p['original']), bytes.fromhex(p['patched'])
        at = p['offset']
        if bytes(data[at:at + len(old)]) != old:
            raise SystemExit('Vùng vá PESmobile tại %#x không khớp.' % at)
        data[at:at + len(new)] = new
    out = bytes(data)
    if hashlib.sha256(out).hexdigest() != patch['result_sha256']:
        raise SystemExit('PESmobile sau khi vá không đúng mã băm mong đợi.')
    return out


def raw_copy(src_fp, zin_info, zout):
    """Append one member's compressed bytes unchanged (fresh local header, no data descriptor)."""
    src_fp.seek(zin_info.header_offset)
    header = src_fp.read(30)
    if header[:4] != b'PK\x03\x04':
        raise SystemExit('Hỏng local header: ' + zin_info.filename)
    name_len = int.from_bytes(header[26:28], 'little')
    extra_len = int.from_bytes(header[28:30], 'little')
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
        fp.write(block)
        left -= len(block)
    zout.start_dir = fp.tell()
    zout.filelist.append(info)
    zout.NameToInfo[info.filename] = info
    zout._didModify = True


def build(variant, src, dst, files, patch):
    if dst.exists():
        raise SystemExit('Đã có %s – đổi tên hoặc xoá bản cũ trước khi dựng lại.' % dst)
    tmp = dst.with_name(dst.name + '.building')
    if tmp.exists():
        tmp.unlink()
    replaced = {APP + rel: (HERE / 'files' / APP / rel) for rel in files if rel != 'PESmobile'}
    with zipfile.ZipFile(src) as zin, open(src, 'rb') as src_fp, \
            zipfile.ZipFile(tmp, 'w', allowZip64=True) as zout:
        names = {i.filename for i in zin.infolist()}
        done = set()
        for info in zin.infolist():
            name = info.filename
            if name == APP + 'PESmobile':
                new = patched_pesmobile(zin.read(info), patch)
            elif name in replaced:
                new = replaced[name].read_bytes()
            else:
                raw_copy(src_fp, info, zout)
                continue
            out = zipfile.ZipInfo(name, info.date_time)
            out.compress_type = zipfile.ZIP_DEFLATED if info.compress_type != zipfile.ZIP_STORED else zipfile.ZIP_STORED
            out.external_attr = info.external_attr
            out.create_system = info.create_system
            zout.writestr(out, new)
            done.add(name)
        for name, path in sorted(replaced.items()):
            if name not in names:   # new EFX files (loader, form patch module, LAN, efxr2.html)
                out = zipfile.ZipInfo(name, (2026, 10, 28, 12, 0, 0))
                out.compress_type = zipfile.ZIP_DEFLATED
                out.external_attr = 0o100644 << 16
                out.create_system = 3
                zout.writestr(out, path.read_bytes())
                done.add(name)
    # Verify: every CRC, the replaced files, the patched executable.
    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit('CRC lỗi trong IPA mới: ' + bad)
        for name, path in replaced.items():
            if z.read(name) != path.read_bytes():
                raise SystemExit('File thay thế không khớp: ' + name)
        if hashlib.sha256(z.read(APP + 'PESmobile')).hexdigest() != patch['result_sha256']:
            raise SystemExit('PESmobile trong IPA mới không đúng bản vá.')
        with zipfile.ZipFile(src) as zin:
            if len(z.infolist()) != len(set(i.filename for i in zin.infolist()) | set(replaced)):
                raise SystemExit('Số file trong IPA mới không đúng.')
    tmp.replace(dst)
    digest = sha256_file(dst)
    dst.with_name(dst.name + '.sha256').write_text('%s  %s\n' % (digest, dst.name), encoding='utf-8')
    return dict(variant=variant, path=str(dst), bytes=dst.stat().st_size, sha256=digest, replaced=len(done))


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(EF / 'out'))
    ap.add_argument('--source-dir', default=str(EF / 'out'))
    ap.add_argument('--only', choices=sorted(SOURCES))
    ap.add_argument('--skip-source-hash', action='store_true', help='chỉ dùng khi thử nghiệm')
    args = ap.parse_args()
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    patch = json.loads((HERE / 'pesmobile_patch.json').read_text(encoding='utf-8'))
    for rel, want in manifest['files'].items():
        if rel == 'PESmobile':
            continue
        got = sha256_file(HERE / 'files' / APP / rel)
        if got != want:
            raise SystemExit('File trong bộ công cụ bị thay đổi: ' + rel)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    source_dir = Path(args.source_dir)
    results = []
    for variant, (name, want) in SOURCES.items():
        if args.only and variant != args.only:
            continue
        src = source_dir / name
        if not src.is_file():
            raise SystemExit('Không thấy ' + str(src))
        print('Kiểm tra', src.name, '...', flush=True)
        if not args.skip_source_hash and sha256_file(src) != want:
            raise SystemExit(src.name + ' không đúng bản V18 đã kiểm tra; dừng lại.')
        dst = out / name.replace('-V18-', '-V18-EFX-')
        print('Dựng', dst.name, '...', flush=True)
        results.append(build(variant, src, dst, manifest['files'], patch))
        print('  xong:', results[-1]['sha256'], flush=True)
    (HERE / 'build-results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Hoàn tất. IPA nằm trong', out)


if __name__ == '__main__':
    main()
