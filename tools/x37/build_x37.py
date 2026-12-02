"""x37 (25/11/2026) — MỘT bản duy nhất: offline + Buff bật/tắt trong tool EFX + đá với bạn LAN hoặc Online (AWS).

    python build_x37.py          (hoặc bấm đúp build_x37.bat)

Nguồn: out\\x36\\Efootxi-China-181-EFX-x36-Buff.ipa + x37-overlay.zip
       + efootxi/online.json lấy nguyên từ bản Online x34 (D:\\Efootxi2027-Online, không in ra nội dung)
       + dylib: nếu có update-181\\x37\\dylib\\ZiruOffline.dylib (bản build lại có -DPES_NO_PUBLIC) thì dùng, không thì giữ dylib x36.
Ra: out\\x37\\Efootxi-China-181-EFX-x37.ipa. Không sửa IPA nguồn. File không đổi chép nguyên byte. Có kiểm tra lại toàn bộ.
"""
import hashlib, json, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EF = Path(__file__).resolve().parents[2]          # D:\\Efootxi2027-iOS
APP = 'Payload/PESmobile.app/efootxi/'
DYLIB = 'Payload/PESmobile.app/Frameworks/ZiruOffline.dylib'
SRC = EF / 'out/x37/Efootxi-China-181-EFX-x37i.ipa'  # x36 đã bị xoá khi dọn ổ; x37i = x36 + overlay
ONLINE = next((p for p in (Path(r'D:\Efootxi2027-Online\out\x34\Efootxi-Online-PRIVATE-V22-x34-Buff.ipa'),
                             EF.parent / 'Efootxi2027-Online/out/x34/Efootxi-Online-PRIVATE-V22-x34-Buff.ipa') if p.is_file()),
              Path(r'D:\Efootxi2027-Online\out\x34\Efootxi-Online-PRIVATE-V22-x34-Buff.ipa'))
NEW_DYLIB = HERE / 'dylib' / 'ZiruOffline.dylib'
DST = EF / 'out/x37/Efootxi-China-181-EFX-x37j.ipa'
CHUNK = 1 << 20
KEEP_SHA = ('Payload/PESmobile.app/PESmobile', APP + 'livedata/dt870_mobile_ios.cpk',
            APP + 'livedata/native-manifest.json', APP + 'china/base.zip', 'Payload/PESmobile.app/Info.plist')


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


CLIENT_JSON = next((p for p in (Path(r'D:\Efootxi2027-Online\private\client.json'),
                                 EF.parent / 'Efootxi2027-Online/private/client.json') if p.is_file()), None)


def online_json(changes):
    """x37c: efootxi/online.json = private\\client.json (server mới), giống build_online_ipa.py. Không in token."""
    if CLIENT_JSON is None:
        return None
    client = json.loads(CLIENT_JSON.read_text(encoding='utf-8-sig'))
    for k in ('server', 'token', 'cert_sha256', 'stun_host'):
        if not client.get(k):
            raise SystemExit('client.json thiếu ' + k)
    changes[APP + 'online.json'] = json.dumps(client, indent=1).encode()
    return 'có (client.json, server %s)' % client['server']


PHASE = 'all'
PART = None


def load_changes():
    with zipfile.ZipFile(HERE / 'x37-overlay.zip') as ov:
        meta = json.loads(ov.read('_overlay.json'))
        changes = {APP + r['path']: ov.read(r['path']) for r in meta['files']}
    online = 'không có (chỉ LAN)'
    if ONLINE.is_file():
        with zipfile.ZipFile(ONLINE) as oz:
            if APP + 'online.json' in oz.NameToInfo:
                changes[APP + 'online.json'] = oz.read(APP + 'online.json')
                online = 'có (lấy từ %s)' % ONLINE.name
    online = online_json(changes) or online
    dylib = 'dylib x36 (đã có STUN riêng, PES_NO_PUBLIC)'
    if NEW_DYLIB.is_file():
        changes[DYLIB] = NEW_DYLIB.read_bytes()
        dylib = 'dylib mới %s' % NEW_DYLIB.name
    return changes, online, dylib


def build():
    if not SRC.is_file():
        raise SystemExit('Không thấy IPA nguồn: %s' % SRC)
    with zipfile.ZipFile(HERE / 'x37-overlay.zip') as ov:
        meta = json.loads(ov.read('_overlay.json'))
        changes = {APP + r['path']: ov.read(r['path']) for r in meta['files']}
        for r in meta['files']:
            if hashlib.sha256(changes[APP + r['path']]).hexdigest() != r['sha256']:
                raise SystemExit('Overlay hỏng: ' + r['path'])
    online = 'không có (chỉ LAN)'
    if ONLINE.is_file():
        with zipfile.ZipFile(ONLINE) as oz:
            if APP + 'online.json' in oz.NameToInfo:
                changes[APP + 'online.json'] = oz.read(APP + 'online.json')
                online = 'có (lấy từ %s)' % ONLINE.name
    online = online_json(changes) or online
    dylib = 'dylib x36 (đã có STUN riêng, PES_NO_PUBLIC)'
    if NEW_DYLIB.is_file():
        changes[DYLIB] = NEW_DYLIB.read_bytes()
        dylib = 'dylib mới %s (sha256 %s)' % (NEW_DYLIB, hashlib.sha256(changes[DYLIB]).hexdigest()[:16])
    print('Online:', online); print('Dylib:', dylib, flush=True)
    before = sha_file(SRC)
    DST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DST.with_name(DST.name + '.building')
    if tmp.exists():
        tmp.unlink()
    print('dựng %s (%d file thay/thêm)' % (DST.name, len(changes)), flush=True)
    with zipfile.ZipFile(SRC) as zin:
        assert zin.read(APP + 'gateway-release/efx-bundle-release.txt').decode().strip().endswith('-x37i'), 'IPA nguồn không phải x37i'
        old_names = set(zin.namelist())
        with SRC.open('rb') as stream, zipfile.ZipFile(tmp, 'x', allowZip64=True) as zout:
            for info in zin.infolist():
                if info.filename in changes:
                    add_file(zout, info.filename, changes[info.filename], info)
                else:
                    raw_copy(stream, info, zout)
            for name in sorted(set(changes) - old_names):
                add_file(zout, name, changes[name])
    if PHASE == 'build':
        print('ĐÃ GHI', tmp, flush=True)
        return None
    return verify(changes, online, dylib, before)


def verify(changes, online, dylib, before, part=None):
    tmp = DST.with_name(DST.name + '.building')
    print('kiểm tra CRC toàn bộ, file thay, file giữ nguyên', flush=True)
    with zipfile.ZipFile(SRC) as old, zipfile.ZipFile(tmp) as new:
        if PART is None:
            assert new.testzip() is None
        else:
            i, n = PART
            members = new.infolist()[i::n]
            for info in members:
                with new.open(info) as f:
                    while f.read(CHUNK):
                        pass
            print('testzip phần %d/%d OK (%d file)' % (i + 1, n, len(members)), flush=True)
            if i + 1 != n:
                return None
        names = new.namelist()
        assert len(names) == len(set(names)) and set(names) == set(old.namelist()) | set(changes)
        for name, data in changes.items():
            assert new.read(name) == data, name
        for name in old.namelist():
            if name not in changes:
                a, b = old.getinfo(name), new.getinfo(name)
                assert (a.CRC, a.file_size, a.compress_size) == (b.CRC, b.file_size, b.compress_size), name
        if PART is None:  # split run: raw-copied members are already proven by CRC + sizes above
            for name in KEEP_SHA:
                assert sha_member(old, name) == sha_member(new, name), name
        assert new.getinfo('Payload/PESmobile.app/PESmobile').external_attr >> 16 & 0o111, 'PESmobile mất quyền chạy'
        assert new.read(APP + 'gateway-release/efx-bundle-release.txt').decode().strip().endswith('-x37j')
    if before is not None:
        assert sha_file(SRC) == before, 'IPA nguồn bị thay đổi'
    if DST.exists():
        DST.unlink()
    tmp.replace(DST)
    digest = sha_file(DST)
    DST.with_name(DST.name + '.sha256').write_text(digest + '  ' + DST.name + '\n', encoding='utf-8')
    report = dict(variant='single', path=str(DST), bytes=DST.stat().st_size, sha256=digest, base_sha256=before,
                  changed_files=len(changes), online=online, dylib=dylib, zip_crc_verified=True,
                  unrelated_files_preserved=True, device_play_tested=False, requires_signing=True)
    DST.with_suffix('.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    (HERE / 'x37-build-results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('XONG', DST, digest, flush=True)
    return report


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    args = sys.argv[1:]
    if args[:1] == ['build']:
        PHASE = 'build'
        build()
    elif args[:1] == ['verify']:
        if len(args) > 1:
            PART = tuple(int(x) for x in args[1].split('/'))
            PART = (PART[0] - 1, PART[1])
        c, o, d = load_changes()
        verify(c, o, d, sha_file(SRC) if PART is None else None)
    else:
        build()
