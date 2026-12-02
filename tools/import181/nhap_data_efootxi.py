"""Tạo thư mục Efootxi-Import (ảnh thẻ / mặt / áo mới + dt870 mới) cho bản iOS từ dữ liệu efootxi Android.

    python nhap_data_efootxi.py --apk D:\\Telegram\\efootxi-1.8.1.apk --ipa D:\\Efootxi2027-iOS\\out\\x35\\...-Buff.ipa

Các bước: đọc manifest tài nguyên trong APK -> tải các gói .efr từ GitHub (bỏ 3 gói nền ~1 GB mà iOS đã có) ->
kiểm SHA-256 -> giải mã (khoá lấy trong classes8.dex của chính APK, chỉ giữ trong bộ nhớ) -> lấy các package
iOS chưa có, đổi ảnh Android (ETC2) sang BGRA8 -> đóng gói pc9340_mobile_ios -> gộp dt870 (chỉ thêm dòng mới)
-> ghi Efootxi-Import\\import.json. Không sửa APK, IPA hay file nguồn nào.
Chép cả thư mục Efootxi-Import vào thư mục game trên iPhone (Tệp hoặc 3uTools); mở game là tự cài.
"""
import argparse, collections, glob, hashlib, io, json, os, re, shutil, struct, sys, time, urllib.request, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'mk'))
sys.dont_write_bytecode = True
BIG_BASE_PACK = 900 * 1000 * 1000     # 3 gói nền ~1 GB (pc3001/pc7000/pc1001...) iOS đã có sẵn
PACK_NAME = 'pc9340'
DROPPED = {}


def say(*a):
    print(*a, flush=True)


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- khoá + giải mã (efootxi-aes256gcm-chunked-v1)
def key_from_dex(dex_bytes, purpose='resource-packs'):
    try:
        from loguru import logger; logger.remove()
    except Exception:
        pass
    from androguard.core.dex import DEX
    d = DEX(dex_bytes)
    c = [c for c in d.get_classes() if c.get_name().endswith('/ReleaseKeyMaterial;')]
    if not c:
        raise SystemExit('Không thấy ReleaseKeyMaterial trong dex (APK khác phiên bản?)')
    m = [m for m in c[0].get_methods() if m.get_name() == 'keyFor'][0]
    arrs = []
    for ins in m.get_code().get_bc().get_instructions():
        if ins.get_name() == 'fill-array-data-payload':
            vals = ins.get_raw()[8:]
            arrs.append([struct.unpack_from('<i', vals, 4 * i)[0] & 0xff for i in range(32)])
    a, b = (arrs[0], arrs[1]) if purpose == 'resource-packs' else (arrs[2], arrs[3])
    return bytes(x ^ y for x, y in zip(a, b))


def decrypt(src, dst, key, label):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    with open(src, 'rb') as f, open(dst, 'wb') as out:
        hdr = f.read(70)
        if hdr[:16] != b'EFOOTXI-AESGCM1!':
            raise SystemExit('Không phải gói efootxi: ' + src)
        prefix = hdr[48:56]; length, chunk, lablen = struct.unpack('>qiH', hdr[56:70])
        lab = f.read(lablen)
        if lab.decode() != label:
            raise SystemExit('Sai nhãn gói: ' + src)
        header = hdr + lab; aes = AESGCM(key); idx = 0; left = length; h = hashlib.sha256()
        while left > 0:
            n = min(chunk, left)
            pt = aes.decrypt(prefix + struct.pack('>I', idx), f.read(n + 16), header + struct.pack('>ii', idx, n))
            out.write(pt); h.update(pt); left -= n; idx += 1
        if f.read(1):
            raise SystemExit('Thừa dữ liệu cuối gói: ' + src)
    return h.hexdigest()


def download(url, dst, sha):
    if os.path.isfile(dst) and sha_file(dst) == sha:
        return 'cache'
    tmp = dst + '.part'
    say('  tải', os.path.basename(dst))
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, 'wb') as f:
        shutil.copyfileobj(r, f, 1 << 20)
    if sha_file(tmp) != sha:
        os.remove(tmp)
        raise SystemExit('Sai SHA-256 khi tải ' + url)
    os.replace(tmp, dst)
    return 'downloaded'


# ---------------------------------------------------------------- nguồn APK
def read_apk(apk):
    """Trả về (manifest, dex) từ file .apk hoặc thư mục apk-small đã bung."""
    if os.path.isdir(apk):
        man = glob.glob(os.path.join(apk, '*resource-bootstrap__manifest.json'))
        dex = glob.glob(os.path.join(apk, '**', 'classes8.dex'), recursive=True)
        if not man or not dex:
            raise SystemExit('Thư mục APK thiếu manifest.json hoặc classes8.dex')
        return json.load(open(man[0], encoding='utf-8')), open(dex[0], 'rb').read()
    with zipfile.ZipFile(apk) as z:
        manifest = json.loads(z.read('assets/resource-bootstrap/manifest.json'))
        dexes = [n for n in z.namelist() if re.fullmatch(r'classes\d*\.dex', n)]
        for n in dexes:
            data = z.read(n)
            if b'ReleaseKeyMaterial' in data:
                return manifest, data
    raise SystemExit('APK không có ReleaseKeyMaterial')


def android_containers(manifest, dex, cache, merged):
    key = key_from_dex(dex)
    os.makedirs(cache, exist_ok=True); shutil.rmtree(merged, ignore_errors=True); os.makedirs(merged)
    shutil.rmtree(os.path.join(os.path.dirname(merged), 'android-base'), ignore_errors=True)
    for f in manifest['files']:               # đúng thứ tự cài của APK: gói sau ghi đè gói trước
        base = f['bytes'] >= BIG_BASE_PACK      # gói nền ~1 GB: chỉ dùng làm dữ liệu phụ thuộc (bulk) cho ảnh mới
        efr = os.path.join(cache, f['name'])
        download(f['url'], efr, f['sha256'])
        plain = efr + '.zip'
        if not (os.path.isfile(plain) and sha_file(plain) == f['encryption']['plainSha256']):
            if decrypt(efr, plain, key, f['encryption']['label']) != f['encryption']['plainSha256']:
                raise SystemExit('Giải mã sai: ' + f['name'])
        target = os.path.join(os.path.dirname(merged), 'android-base') if base else merged
        os.makedirs(target, exist_ok=True)
        with zipfile.ZipFile(plain) as z:
            for i in z.infolist():
                name = os.path.basename(i.filename)
                pattern = (r'pc\d{4}_mobile_and(_optional)?\.(ucas|utoc)' if base else
                           r'(pc9\d{3}_mobile_and\.(pak|ucas|utoc)|dt870_mobile_and\.cpk)')
                if i.filename.endswith('/') or not re.fullmatch(pattern, name):
                    continue
                with z.open(i) as s, open(os.path.join(target, name), 'wb') as d:
                    shutil.copyfileobj(s, d)
        if base:
            os.remove(plain)   # 1 GB mỗi gói: không giữ bản giải mã
    return {n: sha_file(os.path.join(merged, n)) for n in sorted(os.listdir(merged))}


# ---------------------------------------------------------------- ảnh -> gói iOS
def raw_ids(data):
    hs, ec = struct.unpack_from('<II', data, 20)
    return {struct.unpack_from('<Q', data, hs + 12 * i)[0] for i in range(ec) if data[hs + 12 * i + 11] == 2}


def drop_missing_mips(mk, b):
    """Texture whose top mips live in bulk data that no container ships: keep the inline (smaller) mips.
    Rewrites the mip list, SizeX/SizeY and the export size, then the normal to_bgra8 runs on it."""
    found = list(re.finditer(rb"PF_[A-Za-z0-9_]+\x00", b))
    f = found[-1].start(); fmt = b[f:b.index(b"\0", f)]
    p = f + len(fmt) + 1; first, count = struct.unpack_from("<II", b, p); head_end = p; p += 8
    recs = []
    for _ in range(count):
        cooked, flags, n, size, off = struct.unpack_from("<IIIIq", b, p)
        q = p + 24 + (0 if flags & 0x100 else size)
        x, y, z = struct.unpack_from("<III", b, q)
        recs.append((p, q + 12, flags, x, y)); p = q + 12
    keep = next((i for i, r in enumerate(recs) if not r[2] & 0x100 and all(not rr[2] & 0x100 for rr in recs[i:])), None)
    if not keep:
        return None
    removed = recs[keep][0] - recs[0][0]
    out = bytearray(b[:head_end] + struct.pack("<II", first, count - keep) + b[recs[keep][0]:])
    struct.pack_into("<ii", out, f - 16, recs[keep][3], recs[keep][4])
    s = mk._summary(b)
    struct.pack_into("<Q", out, s["ExportOff"] + 8, struct.unpack_from("<Q", b, s["ExportOff"] + 8)[0] - removed)
    struct.pack_into("<q", out, f - 24, struct.unpack_from("<q", b, f - 24)[0] - removed)
    return bytes(out)


def build_movies(android, ios_usm, stage_root, out, first=9341):
    """Card videos: USM files live in the legacy .pak, their MediaSource packages in the IoStore container.
    Each Android .pak with a video iOS lacks is shipped byte for byte (same game-wide key) under a new
    number, paired with an IoStore container holding the movie packages that point at those videos."""
    import efootxi_modkit as mk, pak_index
    tocs = {os.path.basename(u)[:6]: mk.Toc(u) for u in sorted(glob.glob(os.path.join(android, '*_mobile_and.utoc')))}
    movie_pkgs = {}          # stem -> (toc, idx, package name)
    for name, t in tocs.items():
        for path, idx in t.files.items():
            if '/Content/Movies/' in path and path.endswith('.uasset'):
                movie_pkgs[path.split('/Content/Movies/')[1][:-7]] = (t, idx)
    rep = collections.Counter(); files = []; ids = set(); number = first
    for pak in sorted(glob.glob(os.path.join(android, '*_mobile_and.pak'))):
        data = open(pak, 'rb').read()
        if len(data) < 400:
            continue
        try:
            mount, names = pak_index.names(data, mk.PAK_KEY)
        except Exception:
            rep['pak_khong_doc_duoc'] += 1; continue
        full = [(mount + n).replace('//', '/').split('/Content/Movies/')[-1] for n in names]
        usm = [f for f in full if f.lower().endswith('.usm')]
        if not usm or all(f in ios_usm for f in usm):
            rep['video_da_co'] += len(usm); continue
        own = os.path.basename(pak)[:6]
        wanted = {f[:-4] for f in usm}
        chosen = {stem: v for stem, v in movie_pkgs.items()
                  if stem in wanted or (v[0] is tocs.get(own) and stem.split('/')[0] in {w.split('/')[0] for w in wanted})}
        if not chosen:
            rep['video_khong_co_package'] += len(usm); continue
        stage = os.path.join(stage_root, 'pc%d' % number); shutil.rmtree(stage, ignore_errors=True)
        for stem, (t, idx) in chosen.items():
            b = t.read(idx); pkg = mk.package_name(b)
            dst = os.path.join(stage, pkg[len('/Game/'):] + '.uasset'); os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(b); ids.add(mk.package_id(pkg))
        name = 'pc%d' % number
        mk.pack_generic(stage, out, name)
        open(os.path.join(out, name + '_mobile_ios.pak'), 'wb').write(data)   # the videos themselves
        files += [name + '_mobile_ios.' + e for e in ('pak', 'ucas', 'utoc')]
        rep['video_moi'] += sum(f not in ios_usm for f in usm); rep['goi_video'] += 1
        say('      video %s <- %s (%d video, %d package)' % (name, own, len(usm), len(chosen)))
        number += 1
    return rep, files, ids


def build_art(android, known, stage, out, deps=None):
    import efootxi_modkit as mk
    shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage)
    rep = collections.Counter(); seen = set(); pkgs = {}; imports = {}
    tocs = [mk.Toc(u) for u in sorted(glob.glob(os.path.join(android, '*_mobile_and.utoc')))]
    dep_tocs = []
    for u in sorted(glob.glob(os.path.join(deps, '*.utoc'))) if deps else []:
        try:
            dep_tocs.append(mk.Toc(u))
        except SystemExit:
            pass
    bulk = {}
    for t in dep_tocs + tocs:   # later containers win, like the game's mount order
        for i, cid in enumerate(t.ids):
            if cid[11] == 3:     # BulkData chunk (the .ubulk), found by chunk ID even without a file name
                bulk[cid[:8]] = (t, i)
    for t in tocs:
        for path, idx in sorted(t.files.items()):
            if not path.endswith('.uasset'):
                continue
            pid = struct.unpack('<Q', t.ids[idx][:8])[0]
            if pid in known:
                rep['da_co_tren_ios'] += 1; continue
            b = t.read(idx); name = mk.package_name(b)
            if not name.startswith('/Game/Assets/'):
                rep['bo_qua_ngoai_Assets'] += 1; continue      # video thẻ, giao diện cúp riêng của Android
            if pid in seen:
                continue
            key = t.ids[idx][:8]
            ubulk = bulk[key][0].read(bulk[key][1]) if key in bulk else None
            if re.search(rb"PF_[A-Za-z0-9_]+\x00", b):
                try:
                    b, changed = mk.to_bgra8(b, ubulk)
                except SystemExit:
                    smaller = drop_missing_mips(mk, b) if ubulk is None else None
                    try:
                        b, changed = mk.to_bgra8(smaller, None)
                        rep['anh_thieu_mip_lon_dung_mip_nho'] += 1
                    except (SystemExit, TypeError):
                        rep['anh_thieu_du_lieu'] += 1; continue
                ubulk = None; rep['anh_doi_bgra8' if changed else 'anh_giu_nguyen'] += 1
            else:
                rep['package_khac'] += 1
            seen.add(pid)
            dst = os.path.join(stage, name[len('/Game/Assets/'):] + '.uasset')
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(b)
            if ubulk is not None:
                open(dst[:-7] + '.ubulk', 'wb').write(ubulk)
            pkgs[pid] = dst; imports[pid] = mk._store_from_pkg(b)[2]
    while True:   # bỏ package thiếu phụ thuộc (và các package dùng nó) để game không lỗi khi nạp
        bad = [p for p in list(pkgs) if any(i not in known and i not in pkgs for i in imports[p])]
        if not bad:
            break
        for p in bad:
            DROPPED[p] = [i for i in imports[p] if i not in known and i not in pkgs]
            f = pkgs.pop(p)
            for x in (f, f[:-7] + '.ubulk'):
                if os.path.exists(x):
                    os.remove(x)
            rep['bo_vi_thieu_phu_thuoc'] += 1
    if not pkgs:
        return rep, []
    import argparse as ap
    mk.cmd_pack(ap.Namespace(folder=stage, out=out, name=PACK_NAME, zip=False))
    return rep, [PACK_NAME + '_mobile_ios.' + e for e in ('pak', 'ucas', 'utoc')]


def ios_inputs(ipa, extra_utoc_dirs):
    import efootxi_modkit as mk, pak_index
    known = set(); cpk = None; usm = set()
    with zipfile.ZipFile(ipa) as z:
        for i in z.infolist():
            n = i.filename
            if n.endswith('.utoc') and not os.path.basename(n).startswith(PACK_NAME):
                known |= raw_ids(z.read(n))
            elif n.endswith('efootxi/livedata/dt870_mobile_ios.cpk'):
                cpk = z.read(n)
            elif '/efootxi/livedata/' in n and n.endswith('_mobile_ios.pak') and i.file_size > 400:
                try:
                    mount, names = pak_index.names(z.read(n), mk.PAK_KEY)
                    usm |= {(mount + x).replace('//', '/').split('/Content/Movies/')[-1] for x in names}
                except Exception:
                    pass
    for d in extra_utoc_dirs:
        for p in glob.glob(os.path.join(d, '**', '*.utoc'), recursive=True):
            known |= raw_ids(open(p, 'rb').read())
    if cpk is None:
        raise SystemExit('IPA không có efootxi/livedata/dt870_mobile_ios.cpk')
    return known, cpk, usm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apk', required=True, help='efootxi .apk (hoặc thư mục apk-small)')
    ap.add_argument('--ipa', required=True, help='IPA iOS đang cài (x35 trở lên)')
    ap.add_argument('--utoc-goc', default=None, help='thư mục utoc gốc của game (review/utoc-goc)')
    ap.add_argument('--utoc-ios', default=None, help='thư mục utoc nền iOS lấy từ iPhone (pc0000…)')
    ap.add_argument('--out', required=True, help='nơi tạo thư mục Efootxi-Import')
    ap.add_argument('--work', required=True, help='thư mục tạm (cache gói tải về)')
    ap.add_argument('--da-giai-ma', action='store_true', help='bỏ bước tải/giải mã, dùng work/android và work/android-base có sẵn')
    a = ap.parse_args()
    t0 = time.time()
    say('[1/5] Đọc APK'); manifest, dex = read_apk(a.apk)
    say('      bản tài nguyên', manifest.get('resourceVersion'))
    say('[2/5] Tải + giải mã gói tài nguyên')
    merged = os.path.join(a.work, 'android')
    if a.da_giai_ma:
        say('      dùng dữ liệu đã giải mã sẵn trong', a.work)
        sources = {n: sha_file(os.path.join(merged, n)) for n in sorted(os.listdir(merged))}
    else:
        sources = android_containers(manifest, dex, os.path.join(a.work, 'efr-cache'), merged)
    say('[3/5] Đọc dữ liệu iOS trong IPA')
    known, base_cpk, ios_usm = ios_inputs(a.ipa, [a.utoc_goc, a.utoc_ios] if a.utoc_ios else [a.utoc_goc] if a.utoc_goc else [])
    out = os.path.join(a.out, 'Efootxi-Import')
    tmp = out + '.dang-tao'; shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    say('[4/5] Video thẻ + đổi ảnh sang iOS')
    vrep, videos, movie_ids = build_movies(merged, ios_usm, os.path.join(a.work, 'movies'), tmp)
    say('      ', dict(vrep))
    rep, art = build_art(merged, known | movie_ids, os.path.join(a.work, 'uasset'), tmp, deps=os.path.join(a.work, 'android-base'))
    art = art + videos
    rep.update(vrep)
    say('      ', dict(rep))
    say('[5/5] Gộp dt870')
    import dt870_merge
    cpk, cpk_report = dt870_merge.merge(base_cpk, open(os.path.join(merged, 'dt870_mobile_and.cpk'), 'rb').read())
    open(os.path.join(tmp, 'dt870_mobile_ios.cpk'), 'wb').write(cpk)
    say('      ', {k: v for k, v in cpk_report.items() if k != 'other_new_files_not_added'})
    files = []
    for name in art + ['dt870_mobile_ios.cpk']:
        p = os.path.join(tmp, name)
        files.append(dict(name=name, size=os.path.getsize(p), sha256=sha_file(p)))
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    doc = dict(schema=1, id='%s-ios-%s' % (manifest.get('resourceVersion'), digest), created=time.strftime('%Y-%m-%d %H:%M'),
               resource_version=manifest.get('resourceVersion'), files=files, android_sources=sources,
               art=dict(rep), dt870=cpk_report)
    json.dump(doc, open(os.path.join(tmp, 'import.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.replace(tmp, out)
    say('XONG (%.0f giây): %s' % (time.time() - t0, out))
    for f in files:
        say('   %-28s %6.1f MB' % (f['name'], f['size'] / 1e6))
    say('Chép cả thư mục Efootxi-Import vào thư mục game trên iPhone rồi mở game.')


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
