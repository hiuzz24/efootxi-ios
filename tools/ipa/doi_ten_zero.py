"""Doi thuong hieu iOSVN -> Zero?? trong IPA offline out\\Efootxi-China.ipa (ban online lay lai tu IPA nay).

    python tools\\doi_ten_zero.py

- Frameworks/ZiruOffline.dylib: watermark "⚡ Made by iOSVN" -> "⚡ Zero??" (ca chuoi kiem tra di kem), sua thang
  trong file (chuoi ngan hon ban cu, do dai CFString cap nhat). eSign ky lai khi cai.
- Moi file chu (.py .json .txt .plist .strings .html) trong app: "iOSVN" -> "Zero??".
Ban goc cua cac file bi sua luu 1 lan o out\\truoc-zero\\. Chay lai nhieu lan van an toan.
Chi dung thu vien chuan cua Python."""
import hashlib, re, shutil, struct, sys, time, zipfile
from pathlib import Path

EF = Path(r'D:\Efootxi2027-iOS')
if len(sys.argv) > 1:
    EF = Path(sys.argv[1])
IPA = EF / 'out' / 'Efootxi-China.ipa'
KEEP = EF / 'out' / 'truoc-zero'
APP = 'Payload/PESmobile.app/'
DYLIB = APP + 'Frameworks/ZiruOffline.dylib'
TEXT = ('.py', '.json', '.txt', '.plist', '.strings', '.html', '.md', '.csv')
OLD, NEW = b'iOSVN', b'Zero??'


def macho_sections(d):
    magic, _, _, _, ncmds = struct.unpack_from('<IiiII', d, 0)
    assert magic == 0xfeedfacf, 'dylib khong phai arm64 Mach-O'
    off, out = 32, {}
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', d, off)
        if cmd == 0x19:
            for k in range(struct.unpack_from('<I', d, off + 64)[0]):
                so = off + 72 + 80 * k
                addr, sz, fo = struct.unpack_from('<QQI', d, so + 32)
                out[d[so:so + 16].rstrip(b'\0').decode()] = (addr, sz, fo)
        off += size
    return out


def patch_dylib(d):
    """Returns (new bytes, list of changes). Strings are rewritten in place, shorter, NUL padded."""
    if OLD not in d and OLD.decode().encode('utf-16-le') not in d:
        return d, []
    sec = macho_sections(d)
    addr, size, fo = sec['__cfstring']
    assert addr == fo, 'dylib co dia chi khac file offset, khong sua tu dong duoc'
    entries = {}
    for o in range(fo, fo + size, 32):
        flags, ptr, length = struct.unpack_from('<QQQ', d, o + 8)
        entries.setdefault(ptr & 0xFFFFFFFFF, []).append((o, flags, length))
    out = bytearray(d); changes = []
    plans = [('Made by iOSVN', 'Zero??', False),
             ('\u26a1 Made by iOSVN', '\u26a1 Zero??', True),
             ('[CRITICAL ERROR] Integrity failure: Watermark Made by iOSVN was modified or removed.',
              '[CRITICAL ERROR] Integrity failure: Watermark Zero?? was modified or removed.', False)]
    for old, new, wide in plans:
        enc = (lambda s: s.encode('utf-16-le')) if wide else (lambda s: s.encode('ascii'))
        term = b'\0\0' if wide else b'\0'
        pat = enc(old) + term
        hits = [m.start() for m in re.finditer(re.escape(pat), bytes(out))]
        if wide:
            hits = [h for h in hits if h % 2 == 0]
        assert len(hits) == 1, 'khong tim thay dung 1 chuoi: %r (%d)' % (old, len(hits))
        at = hits[0]
        refs = entries.get(at, [])
        unit = 2 if wide else 1
        assert refs and all(r[2] == len(enc(old)) // unit for r in refs), 'khong thay CFString cua %r' % old
        out[at:at + len(pat)] = enc(new) + bytes(len(pat) - len(enc(new)))
        for o, _, _ in refs:
            struct.pack_into('<Q', out, o + 24, len(enc(new)) // unit)
        changes.append('%s -> %s' % (old, new))
    assert OLD not in out and OLD.decode().encode('utf-16-le') not in out
    return bytes(out), changes


def main():
    if not IPA.is_file():
        sys.exit('Khong thay ' + str(IPA))
    z = zipfile.ZipFile(IPA)
    files, report = {}, []
    for i in z.infolist():
        n = i.filename
        if not n.startswith(APP) or i.is_dir() or '/python/lib/' in n:
            continue
        if n == DYLIB:
            d = z.read(i); new, ch = patch_dylib(d)
            if ch:
                files[n] = (d, new); report += ['dylib: ' + c for c in ch]
        elif n.endswith(TEXT) and i.file_size < 8 << 20:
            d = z.read(i)
            if OLD in d:
                files[n] = (d, d.replace(OLD, NEW)); report.append('%s: %d cho' % (n[len(APP):], d.count(OLD)))
    z.close()
    if not files:
        print('IPA da sach iOSVN, khong can sua.')
    else:
        KEEP.mkdir(parents=True, exist_ok=True)
        for n, (old, _) in files.items():
            k = KEEP / n[len(APP):]
            if not k.exists():
                k.parent.mkdir(parents=True, exist_ok=True); k.write_bytes(old)
        z = zipfile.ZipFile(IPA, 'a', compression=zipfile.ZIP_DEFLATED)
        for n, (_, new) in files.items():
            old = z.NameToInfo[n]
            z.filelist.remove(old); del z.NameToInfo[n]
            zi = zipfile.ZipInfo(n, time.localtime()[:6])
            zi.external_attr, zi.create_system, zi.compress_type = old.external_attr, old.create_system, zipfile.ZIP_DEFLATED
            z.writestr(zi, new, compresslevel=6)
        z.close()
        print('\n'.join(report))
    # verify: no iOSVN anywhere in the app's text files or the dylib
    z = zipfile.ZipFile(IPA); left = []
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)), 'trung ten trong IPA'
    for i in z.infolist():
        n = i.filename
        if n.startswith(APP) and not i.is_dir() and '/python/lib/' not in n and (n == DYLIB or (n.endswith(TEXT) and i.file_size < 8 << 20)):
            d = z.read(i)
            if re.search(rb'(?i)iosvn', d) or 'iOSVN'.encode('utf-16-le') in d:
                left.append(n[len(APP):])
    for n, (_, new) in files.items():
        assert hashlib.sha256(z.read(n)).digest() == hashlib.sha256(new).digest(), n
    z.close()
    # stage copies (used by later builds)
    stage = EF / 'stage' / 'Payload' / 'PESmobile.app'
    for n, (_, new) in files.items():
        p = stage / n[len(APP):]
        if p.is_file():
            p.write_bytes(new)
    if left:
        print('CON chu iOSVN trong:', *left, sep='\n  ')
    else:
        print('XONG: IPA offline khong con chu iOSVN. Watermark: "\u26a1 Zero??".')
    print('Tiep theo: gui_ipa_sang_esign.bat, roi D:\\Efootxi2027-Online\\dong_goi_ipa_online.bat')


if __name__ == '__main__':
    main()
