#!/usr/bin/env python3
"""Efootxi Modkit — tools for making iOS mods for Efootxi 2027 (eFootball 11.x, Unreal Engine 4.27 IoStore).

    python efootxi_modkit.py find     <data_folder> <TEXT or PLAYER_ID>   (search every .utoc, also the cards of a player id)
    python efootxi_modkit.py list     <container.utoc> [--find TEXT]
    python efootxi_modkit.py extract  <container.utoc> <out_folder> [--find TEXT]
    python efootxi_modkit.py info     <package.uasset>
    python efootxi_modkit.py export-image  <texture.uasset> <out.png> [--ubulk FILE]
    python efootxi_modkit.py to-ios        <texture.uasset> <out.uasset> [--ubulk FILE]
    python efootxi_modkit.py replace-image <texture.uasset> <image.png> <out.uasset> [--ubulk FILE] [--fit cover|stretch|contain]
    python efootxi_modkit.py pack     <folder_of_uasset> <out_folder> [--name pc9500] [--zip]
    python efootxi_modkit.py check    <container.utoc>          (iOS or Android? texture formats, file count)
    python efootxi_modkit.py zip-stadium <folder_with_pc30xx_files> <out.zip>

Requirements: Python 3.9+, `pip install texture2ddecoder pillow` (and `cryptography` only for encrypted containers).
Never modifies its inputs. Every write is read back and checked.
"""
import argparse, hashlib, os, re, struct, sys, zipfile, zlib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cityhash64 import CityHash64

MAGIC = b"-==--==--==--==-"
BLOCK = 65536
MOUNT = "../../../PesMobile/Content/Assets/"
TOC_HEAD = bytes.fromhex(  # header of a working Efootxi iOS container (fields are rewritten for each pack)
    "2d3d3d2d2d3d3d2d2d3d3d2d2d3d3d2d02000000900000000b000000370000000c0000000100000020000000000001008c020000"
    "00000000f2b587dcb6b85350000000000000000000000000000000000900000000000000ffffffffffffffff0000000000000000"
    "00000000000000000000000000000000000000000000000000000000000000000000000000000000"
)
PAK_STUB = bytes.fromhex(
    "1c16ab8cb2a1091cf84d53aeab3d27fe3a57f40554a3acbaa5279b107a00584d2f548648d312366bf87e0d9b4155ac505c49ee9c"
    "8d6d42e91833f87fe5f3e856486c8e9f21638b889956e22548386beed6e760ec1810df8c963807c0487332c3d9305b1ae8f93361"
    "17611cff46e01d4c97c6254721f28d25b3db268dd88f023e97c6254721f28d25b3db268dd88f023e000000000000000000000000"
    "0000000001e1126f5a0b000000000000000000000070000000000000009259e2ee2087dcbde1c4e24bcd4746ffb83d21d5"
) + b"\0" * 160
PAK_KEY = bytes.fromhex("4552d45005dfe94964893f4925ec747d3d591401e060ed8b3d58be5721c81295")


def die(msg):
    sys.exit("LOI: " + msg)


# ------------------------------------------------------------------ IoStore container (.utoc/.ucas)
def _aes_ecb_dec(b):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    d = Cipher(algorithms.AES(PAK_KEY), modes.ECB()).decryptor()
    return d.update(b) + d.finalize()


def _rstr(b, p):
    n, = struct.unpack_from("<i", b, p); p += 4
    if n < 0:
        return b[p:p - 2 * n].decode("utf-16-le").rstrip("\0"), p - 2 * n
    return b[p:p + n].decode("latin1").rstrip("\0"), p + n


def _wstr(s):
    b = s.encode("latin1") + b"\0"
    return struct.pack("<i", len(b)) + b


class Toc:
    def __init__(s, path):
        d = open(path, "rb").read(); s.path = str(path); s.raw = d
        if d[:16] != MAGIC or d[16] not in (2, 3):
            die("%s khong phai file .utoc IoStore (UE4.27)" % path)
        hs, ec, bc, bs, nc, nl, cbs, dis, pc = struct.unpack_from("<IIIIIIIII", d, 20)
        s.hs, s.flags, s.cbs = hs, d[80], cbs
        p = hs
        s.ids = [d[p + 12 * i:p + 12 * i + 12] for i in range(ec)]; p += 12 * ec
        s.ol = [(int.from_bytes(d[p + 10 * i:p + 10 * i + 5], "big"), int.from_bytes(d[p + 10 * i + 5:p + 10 * i + 10], "big"))
                for i in range(ec)]; p += 10 * ec
        s.blocks = []
        for i in range(bc):
            e = d[p + bs * i:p + bs * i + 12]
            s.blocks.append((int.from_bytes(e[0:5], "little"), int.from_bytes(e[5:8], "little"),
                             int.from_bytes(e[8:11], "little"), e[11]))
        p += bc * bs
        s.methods = [d[p + i * nl:p + (i + 1) * nl].rstrip(b"\0") for i in range(nc)]; p += nc * nl
        di = d[p:p + dis]; p += dis
        if s.flags & 2:
            di = _aes_ecb_dec(di)
        q = 0; s.mount, q = _rstr(di, q)
        n, = struct.unpack_from("<I", di, q); q += 4
        dirs = [struct.unpack_from("<IIII", di, q + 16 * i) for i in range(n)]; q += 16 * n
        n, = struct.unpack_from("<I", di, q); q += 4
        fil = [struct.unpack_from("<III", di, q + 12 * i) for i in range(n)]; q += 12 * n
        n, = struct.unpack_from("<I", di, q); q += 4
        strs = []
        for _ in range(n):
            x, q = _rstr(di, q); strs.append(x)
        s.files = {}
        stack = [(0, "")]
        while stack:
            i, pre = stack.pop()
            nm, fc, ns, ff = dirs[i]
            path = pre + strs[nm] + "/" if nm != 0xFFFFFFFF else pre
            f = ff
            while f != 0xFFFFFFFF:
                fn, nx, ud = fil[f]; s.files[path + strs[fn]] = ud; f = nx
            c = fc
            while c != 0xFFFFFFFF:
                stack.append((c, path)); c = dirs[c][2]

    def read(s, idx):
        off, ln = s.ol[idx]
        out = bytearray()
        with open(s.path[:-5] + ".ucas", "rb") as u:
            for bi in range(off // s.cbs, (off + ln - 1) // s.cbs + 1):
                o, cs, us, m = s.blocks[bi]
                u.seek(o); raw = u.read((cs + 15) & ~15 if s.flags & 2 else cs)
                if s.flags & 2:
                    raw = _aes_ecb_dec(raw)
                raw = raw[:cs]
                out += zlib.decompress(raw) if m else raw[:us]
        st = off - (off // s.cbs) * s.cbs
        return bytes(out[st:st + ln])


def _dir_index(mount, paths_to_index):
    strings, sidx = [], {}
    def S(x):
        if x not in sidx:
            sidx[x] = len(strings); strings.append(x)
        return sidx[x]
    dirs = [[0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF]]
    files, children = [], {0: {}}
    for path, idx in sorted(paths_to_index.items()):
        parts = path.split("/"); d = 0
        for part in parts[:-1]:
            ch = children[d]
            if part not in ch:
                nd = len(dirs); dirs.append([S(part), 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF]); children[nd] = {}
                dirs[nd][2] = dirs[d][1]; dirs[d][1] = nd; ch[part] = nd
            d = ch[part]
        fi = len(files); files.append([S(parts[-1]), dirs[d][3], idx]); dirs[d][3] = fi
    out = bytearray(_wstr(mount))
    out += struct.pack("<I", len(dirs)) + b"".join(struct.pack("<IIII", *x) for x in dirs)
    out += struct.pack("<I", len(files)) + b"".join(struct.pack("<III", *x) for x in files)
    out += struct.pack("<I", len(strings)) + b"".join(_wstr(x) for x in strings)
    return bytes(out)


def _build_store(entries):
    n = len(entries); head = bytearray(); tail = bytearray(); tail_base = 16 * n
    for i, (fixed, imports) in enumerate(entries):
        e = bytearray(fixed); field = 16 * i + 8
        if imports:
            pos = tail_base + len(tail); tail += struct.pack("<%dQ" % len(imports), *imports)
            e += struct.pack("<II", len(imports), pos - field)
        else:
            e += struct.pack("<II", 0, 0)
        head += e
    return bytes(head + tail)


# ------------------------------------------------------------------ zen package (.uasset)
def _summary(b):
    keys = "Name SourceName Flags CookedHeaderSize NamesOff NamesSize HashesOff HashesSize ImportOff ExportOff BundlesOff GraphOff GraphSize Pad".split()
    return dict(zip(keys, struct.unpack_from("<QQIIiiiiiiiiii", b, 0)))


def _names(b, s):
    out = []; p = s["NamesOff"]
    while p < s["NamesOff"] + s["NamesSize"]:
        h0, h1 = b[p], b[p + 1]; n = ((h0 & 0x7f) << 8) | h1; p += 2
        if h0 & 0x80:
            out.append(b[p:p + 2 * n].decode("utf-16-le")); p += 2 * n
        else:
            out.append(b[p:p + n].decode("latin1")); p += n
    return out


def package_name(b):
    s = _summary(b)
    try:
        return _names(b, s)[s["Name"] & 0xffffffff]
    except Exception:
        die("file khong phai package .uasset cua IoStore (zen)")


def package_id(name):
    return CityHash64(name.lower().encode("utf-16-le"))


def _store_from_pkg(d):
    f = struct.unpack_from("<QQIIIIIIIIIIII", d, 0)
    exo, ebo, go = f[9], f[10], f[11]
    ec = (ebo - exo) // 72; bc = (go - ebo - 8 * 2 * ec) // 8
    p = go; n = struct.unpack_from("<i", d, p)[0]; p += 4; imps = []
    for _ in range(n):
        pid, arcs = struct.unpack_from("<Qi", d, p); p += 12 + 8 * arcs; imps.append(pid)
    return ec, bc, imps


# ------------------------------------------------------------------ Texture2D
def _decoders():
    try:
        import texture2ddecoder as t
    except ImportError:  # pure-Python fallback (slow), 26 Oct
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import _texdec_py as t
    dec = {"PF_ETC2_RGB": lambda d, x, y: t.decode_etc2(d, x, y), "PF_ETC2_RGBA": lambda d, x, y: t.decode_etc2a8(d, x, y),
           "PF_ETC1": lambda d, x, y: t.decode_etc1(d, x, y), "PF_DXT1": lambda d, x, y: t.decode_bc1(d, x, y),
           "PF_DXT5": lambda d, x, y: t.decode_bc3(d, x, y), "PF_BC5": lambda d, x, y: t.decode_bc5(d, x, y)}
    for k in (4, 6, 8, 10, 12):
        dec["PF_ASTC_%dx%d" % (k, k)] = (lambda kk: lambda d, x, y: t.decode_astc(d, x, y, kk, kk))(k)
    return dec


def tex_parse(b, ubulk=None):
    found = list(re.finditer(rb"PF_[A-Za-z0-9_]+\x00", b))
    if not found:
        die("package nay khong phai texture (khong co PF_...)")
    f = found[-1].start(); fmt = b[f:b.index(b"\0", f)].decode()
    if struct.unpack_from("<I", b, f - 4)[0] != len(fmt) + 1:
        die("khong doc duoc dinh dang texture")
    p = f + len(fmt) + 1; first, count = struct.unpack_from("<II", b, p); p += 8
    start = p; mips = []
    for _ in range(count):
        cooked, flags, n, size, off = struct.unpack_from("<IIIIq", b, p); ds = p + 24; p += 24
        if flags & 0x100:
            if ubulk is None:
                die("texture co mip nam trong file .ubulk: them --ubulk <file .ubulk cung ten>")
            data = ubulk[off:off + size]
        else:
            data = b[p:p + size]; p += size
        x, y, z = struct.unpack_from("<III", b, p); p += 12
        mips.append(dict(flags=flags, off=off, ds=ds, data=data, x=x, y=y))
    return dict(fmt=fmt, f=f, start=start, end=p, mips=mips)


def decode_mip(fmt, m):
    if fmt == "PF_B8G8R8A8":
        return m["data"]
    dec = _decoders()
    if fmt not in dec:
        die("chua ho tro dinh dang %s" % fmt)
    return dec[fmt](m["data"], m["x"], m["y"])


def to_bgra8(b, ubulk=None):
    """Any supported texture -> inline uncompressed BGRA8 (works on iOS Metal). Returns (bytes, changed)."""
    t = tex_parse(b, ubulk); fmt = t["fmt"]
    if fmt == "PF_B8G8R8A8" and not any(m["flags"] & 0x100 for m in t["mips"]):
        return b, False
    inl = [m for m in t["mips"] if not m["flags"] & 0x100]
    C = (inl[0]["off"] - inl[0]["ds"]) if inl else None
    new = "PF_B8G8R8A8"; f = t["f"]
    head = bytearray(b[:f - 4]) + struct.pack("<I", len(new) + 1) + new.encode() + b"\0" + b[f + len(fmt) + 1:t["start"]]
    body = bytearray(); pos = len(head); decoded = []
    for m in t["mips"]:
        raw = decode_mip(fmt, m); decoded.append(raw)
        ds = pos + len(body) + 24
        off = ds + C if C is not None else 0
        body += struct.pack("<IIIIq", 1, 0x48, len(raw), len(raw), off) + raw + struct.pack("<III", m["x"], m["y"], 1)
    out = head + body + b[t["end"]:]
    delta = len(out) - len(b); s = _summary(b)
    struct.pack_into("<Q", out, s["ExportOff"] + 8, struct.unpack_from("<Q", b, s["ExportOff"] + 8)[0] + delta)
    struct.pack_into("<q", out, f - 24, struct.unpack_from("<q", b, f - 24)[0] + delta)
    names = _names(b, s)
    if fmt != new:
        if any(ord(c) > 127 for n in names for c in n):
            die("ten trong package co ky tu unicode, chua ho tro doi dinh dang")
        # The PixelFormat FName can differ from the platform-data string (hair: name PF_ETC2_RGB, data PF_ETC2_RGBA).
        pf = [i for i, x in enumerate(names) if x.startswith("PF_")]
        if fmt in names:
            k = names.index(fmt)
        elif len(pf) == 1:
            k = pf[0]
        else:
            die("khong tim thay ten dinh dang %s trong package" % fmt)
        names[k] = new
        seg = b"".join(bytes([len(x) >> 8, len(x) & 0xff]) + x.encode("latin1") for x in names)
        if s["NamesOff"] + len(seg) > s["HashesOff"]:
            die("ten dinh dang moi dai hon cho trong (%s -> %s)" % (fmt, new))
        out[s["NamesOff"]:s["NamesOff"] + s["NamesSize"]] = seg + b"\0" * (s["NamesSize"] - len(seg))
        struct.pack_into("<i", out, 20, len(seg))
        struct.pack_into("<Q", out, s["HashesOff"] + 8 + 8 * k, CityHash64(new.lower().encode("latin1")))
    out = bytes(out)
    v = tex_parse(out)
    assert v["fmt"] == new and [x["data"] for x in v["mips"]] == decoded
    return out, True


def _image_fit(img, w, h, fit):
    from PIL import Image
    img = img.convert("RGBA")
    if fit == "stretch":
        return img.resize((w, h), Image.LANCZOS)
    scale = (max if fit == "cover" else min)(w / img.width, h / img.height)
    r = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(r, ((w - r.width) // 2, (h - r.height) // 2 if fit == "contain" else 0))
    return canvas


def replace_image(b, img, fit="cover", ubulk=None):
    from PIL import Image
    b, _ = to_bgra8(b, ubulk)
    t = tex_parse(b); out = bytearray(b)
    big = _image_fit(img, t["mips"][0]["x"], t["mips"][0]["y"], fit)
    for m in t["mips"]:
        px = big.resize((m["x"], m["y"]), Image.LANCZOS).tobytes("raw", "BGRA")
        assert len(px) == len(m["data"])
        out[m["ds"]:m["ds"] + len(px)] = px
    return bytes(out)


# ------------------------------------------------------------------ commands
def cmd_list(a):
    t = Toc(a.utoc)
    rows = sorted(t.files.items())
    if a.find:
        rows = [r for r in rows if a.find.lower() in r[0].lower()]
    for path, i in rows:
        print("%10d  %s" % (t.ol[i][1], path))
    print("-- %d file (mount %s)" % (len(rows), t.mount))


def cmd_find(a):
    want = a.text.lower(); pid = int(a.text) if a.text.isdigit() and len(a.text) <= 9 else None
    hits = 0
    for utoc in sorted(Path(a.folder).rglob("*.utoc")):
        try:
            t = Toc(utoc)
        except SystemExit:
            continue
        for path in sorted(t.files):
            low = path.lower(); name = low.rsplit("/", 1)[-1]
            card = re.match(r"(\d{12,16})_", name)
            if want in low or (pid is not None and card and int(card.group(1)) & 0xFFFFFFF == pid):
                print("%-34s %s" % (utoc.name, path)); hits += 1
    print("-- %d ket qua" % hits)


def cmd_extract(a):
    t = Toc(a.utoc); out = Path(a.out); n = 0
    for path, i in sorted(t.files.items()):
        if a.find and a.find.lower() not in path.lower():
            continue
        rel = path.split("Content/Assets/", 1)[-1] if "Content/Assets/" in path else path.lstrip("./")
        p = out / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(t.read(i)); n += 1
    print("XONG: giai nen %d file vao %s" % (n, out))


def cmd_info(a):
    b = Path(a.uasset).read_bytes(); name = package_name(b)
    print("package :", name)
    print("id      : %016x" % package_id(name))
    if re.search(rb"PF_[A-Za-z0-9_]+\x00", b):
        ub = Path(a.uasset).with_suffix(".ubulk")
        t = tex_parse(b, ub.read_bytes() if ub.is_file() else None)
        ios = "OK cho iOS" if t["fmt"] in ("PF_B8G8R8A8",) or t["fmt"].startswith("PF_ASTC") else "can doi bang to-ios (dinh dang Android/PC)"
        print("texture : %s, %d mip, lon nhat %dx%d -> %s" % (t["fmt"], len(t["mips"]), t["mips"][0]["x"], t["mips"][0]["y"], ios))
        if any(m["flags"] & 0x100 for m in t["mips"]):
            print("          co mip trong .ubulk (to-ios se gop vao 1 file)")


def _outfile(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def _ubulk(a):
    if a.ubulk:
        return Path(a.ubulk).read_bytes()
    ub = Path(a.uasset).with_suffix(".ubulk")
    return ub.read_bytes() if ub.is_file() else None


def cmd_export_image(a):
    from PIL import Image
    b = Path(a.uasset).read_bytes(); t = tex_parse(b, _ubulk(a)); m = t["mips"][0]
    Image.frombytes("RGBA", (m["x"], m["y"]), decode_mip(t["fmt"], m), "raw", "BGRA" if t["fmt"] == "PF_B8G8R8A8" else "RGBA").save(_outfile(a.out))
    print("XONG: %s (%dx%d, goc %s)" % (a.out, m["x"], m["y"], t["fmt"]))


def cmd_to_ios(a):
    b = Path(a.uasset).read_bytes(); out, changed = to_bgra8(b, _ubulk(a))
    Path(_outfile(a.out)).write_bytes(out)
    print("XONG: %s (%s)" % (a.out, "da doi sang BGRA8" if changed else "da la BGRA8, giu nguyen"))


def cmd_replace_image(a):
    from PIL import Image
    b = Path(a.uasset).read_bytes()
    out = replace_image(b, Image.open(a.image), a.fit, _ubulk(a))
    if package_name(out) != package_name(b):
        die("ten package bi doi")
    Path(_outfile(a.out)).write_bytes(out)
    m = tex_parse(out)["mips"][0]
    print("XONG: %s (%dx%d, fit=%s)" % (a.out, m["x"], m["y"], a.fit))


def cmd_pack(a):
    name = a.name
    if not re.fullmatch(r"pc\d{4}", name):
        die("--name phai dang pcXXXX, vd pc9500")
    files = sorted(Path(a.folder).rglob("*.uasset"))
    if not files:
        die("thu muc khong co file .uasset")
    chunks, paths, entries, pids = [], {}, [], []
    for f in files:
        d = f.read_bytes(); pkg = package_name(d)
        if not pkg.startswith("/Game/Assets/"):
            die("%s: package %s khong nam trong /Game/Assets/" % (f, pkg))
        if re.search(rb"PF_[A-Za-z0-9_]+\x00", d):
            t = tex_parse(d, (f.with_suffix(".ubulk").read_bytes() if f.with_suffix(".ubulk").is_file() else None))
            if any(m["flags"] & 0x100 for m in t["mips"]):
                die("%s co mip trong .ubulk: chay to-ios truoc khi pack" % f.name)
            if not (t["fmt"] == "PF_B8G8R8A8" or t["fmt"].startswith("PF_ASTC")):
                print("CANH BAO: %s dang %s (Android/PC) - tren iPhone de bi trang. Nen chay to-ios." % (f.name, t["fmt"]))
        pid = package_id(pkg)
        if pid in pids:
            die("trung package %s" % pkg)
        rel = pkg[len("/Game/Assets/"):] + ".uasset"
        ec, bc, imps = _store_from_pkg(d)
        pids.append(pid); entries.append((struct.pack("<ii", ec, bc), imps))
        paths[rel] = len(chunks); chunks.append((struct.pack("<Q", pid) + b"\0\0\0\x02", d))
        ub = f.with_suffix(".ubulk")
        if ub.is_file() and not re.search(rb"PF_[A-Za-z0-9_]+\x00", d):
            paths[rel[:-7] + ".ubulk"] = len(chunks); chunks.append((struct.pack("<Q", pid) + b"\0\0\0\x03", ub.read_bytes()))
    cid = struct.unpack("<Q", hashlib.sha1((name + "_mobile_ios").encode()).digest()[:8])[0]
    hb = bytearray(struct.pack("<QI", cid, len(pids))) + struct.pack("<i", 0) + struct.pack("<i", 8) + struct.pack("<Q", 0xC1640000)
    hb += struct.pack("<i", len(pids)) + struct.pack("<%dQ" % len(pids), *pids)
    st = _build_store(entries); hb += struct.pack("<i", len(st)) + st + struct.pack("<i", 0) + struct.pack("<i", 0)
    chunks.append((struct.pack("<Q", cid) + b"\0\0\0\x0a", bytes(hb)))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); stem = out / (name + "_mobile_ios")
    blocks, offs, metas, v = [], [], [], 0
    with open(str(stem) + ".ucas", "wb") as u:
        for _, d in chunks:
            offs.append((v, len(d))); metas.append(hashlib.sha1(d).digest() + b"\0" * 13)
            for p in range(0, len(d), BLOCK):
                raw = d[p:p + BLOCK]; c = zlib.compress(raw, 9); data, m = (c, 1) if len(c) < len(raw) else (raw, 0)
                blocks.append((u.tell(), len(data), len(raw), m)); u.write(data)
            v += (len(d) + BLOCK - 1) // BLOCK * BLOCK
    index = _dir_index(MOUNT, paths)
    head = bytearray(TOC_HEAD)
    struct.pack_into("<IIIIIIIII", head, 20, 144, len(chunks), len(blocks), 12, 1, 32, BLOCK, len(index), 0)
    struct.pack_into("<Q", head, 56, cid); head[64:80] = b"\0" * 16; head[80] = 9
    raw = head + b"".join(c for c, _ in chunks)
    raw += b"".join(o.to_bytes(5, "big") + n.to_bytes(5, "big") for o, n in offs)
    raw += b"".join(o.to_bytes(5, "little") + c.to_bytes(3, "little") + n.to_bytes(3, "little") + bytes([m]) for o, c, n, m in blocks)
    raw += b"Zlib".ljust(32, b"\0") + index + b"".join(metas)
    Path(str(stem) + ".utoc").write_bytes(raw); Path(str(stem) + ".pak").write_bytes(PAK_STUB)
    t = Toc(str(stem) + ".utoc")
    assert t.files == paths and all(t.read(i) == d for i, (_, d) in enumerate(chunks))
    print("XONG: %s.pak/.ucas/.utoc  (%d package, %.1f MB)" % (stem, len(pids), os.path.getsize(str(stem) + ".ucas") / 1e6))
    if a.zip:
        z = out / (name + "-mod.zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            for e in ("pak", "ucas", "utoc"):
                zf.write(str(stem) + "." + e, "pak/" + name + "_mobile_ios." + e)
        print("     ZIP de chia se: %s (giai nen vao Efootxi-China-Data, cac file nam trong pak/)" % z)



def pack_generic(folder, out, name, mount="../../../PesMobile/Content/", prefix="/Game/"):
    """cmd_pack with a chosen mount point (Movies live outside /Game/Assets/)."""
    import argparse as _ap
    a = _ap.Namespace(folder=folder, out=out, name=name, zip=False)
    name = a.name
    if not re.fullmatch(r"pc\d{4}", name):
        die("--name phai dang pcXXXX, vd pc9500")
    files = sorted(Path(a.folder).rglob("*.uasset"))
    if not files:
        die("thu muc khong co file .uasset")
    chunks, paths, entries, pids = [], {}, [], []
    for f in files:
        d = f.read_bytes(); pkg = package_name(d)
        if not pkg.startswith(prefix):
            die("%s: package %s khong nam trong /Game/Assets/" % (f, pkg))
        if re.search(rb"PF_[A-Za-z0-9_]+\x00", d):
            t = tex_parse(d, (f.with_suffix(".ubulk").read_bytes() if f.with_suffix(".ubulk").is_file() else None))
            if any(m["flags"] & 0x100 for m in t["mips"]):
                die("%s co mip trong .ubulk: chay to-ios truoc khi pack" % f.name)
            if not (t["fmt"] == "PF_B8G8R8A8" or t["fmt"].startswith("PF_ASTC")):
                print("CANH BAO: %s dang %s (Android/PC) - tren iPhone de bi trang. Nen chay to-ios." % (f.name, t["fmt"]))
        pid = package_id(pkg)
        if pid in pids:
            die("trung package %s" % pkg)
        rel = pkg[len(prefix):] + ".uasset"
        ec, bc, imps = _store_from_pkg(d)
        pids.append(pid); entries.append((struct.pack("<ii", ec, bc), imps))
        paths[rel] = len(chunks); chunks.append((struct.pack("<Q", pid) + b"\0\0\0\x02", d))
        ub = f.with_suffix(".ubulk")
        if ub.is_file() and not re.search(rb"PF_[A-Za-z0-9_]+\x00", d):
            paths[rel[:-7] + ".ubulk"] = len(chunks); chunks.append((struct.pack("<Q", pid) + b"\0\0\0\x03", ub.read_bytes()))
    cid = struct.unpack("<Q", hashlib.sha1((name + "_mobile_ios").encode()).digest()[:8])[0]
    hb = bytearray(struct.pack("<QI", cid, len(pids))) + struct.pack("<i", 0) + struct.pack("<i", 8) + struct.pack("<Q", 0xC1640000)
    hb += struct.pack("<i", len(pids)) + struct.pack("<%dQ" % len(pids), *pids)
    st = _build_store(entries); hb += struct.pack("<i", len(st)) + st + struct.pack("<i", 0) + struct.pack("<i", 0)
    chunks.append((struct.pack("<Q", cid) + b"\0\0\0\x0a", bytes(hb)))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); stem = out / (name + "_mobile_ios")
    blocks, offs, metas, v = [], [], [], 0
    with open(str(stem) + ".ucas", "wb") as u:
        for _, d in chunks:
            offs.append((v, len(d))); metas.append(hashlib.sha1(d).digest() + b"\0" * 13)
            for p in range(0, len(d), BLOCK):
                raw = d[p:p + BLOCK]; c = zlib.compress(raw, 9); data, m = (c, 1) if len(c) < len(raw) else (raw, 0)
                blocks.append((u.tell(), len(data), len(raw), m)); u.write(data)
            v += (len(d) + BLOCK - 1) // BLOCK * BLOCK
    index = _dir_index(mount, paths)
    head = bytearray(TOC_HEAD)
    struct.pack_into("<IIIIIIIII", head, 20, 144, len(chunks), len(blocks), 12, 1, 32, BLOCK, len(index), 0)
    struct.pack_into("<Q", head, 56, cid); head[64:80] = b"\0" * 16; head[80] = 9
    raw = head + b"".join(c for c, _ in chunks)
    raw += b"".join(o.to_bytes(5, "big") + n.to_bytes(5, "big") for o, n in offs)
    raw += b"".join(o.to_bytes(5, "little") + c.to_bytes(3, "little") + n.to_bytes(3, "little") + bytes([m]) for o, c, n, m in blocks)
    raw += b"Zlib".ljust(32, b"\0") + index + b"".join(metas)
    Path(str(stem) + ".utoc").write_bytes(raw); Path(str(stem) + ".pak").write_bytes(PAK_STUB)
    t = Toc(str(stem) + ".utoc")
    assert t.files == paths and all(t.read(i) == d for i, (_, d) in enumerate(chunks))
    print("XONG: %s.pak/.ucas/.utoc  (%d package, %.1f MB)" % (stem, len(pids), os.path.getsize(str(stem) + ".ucas") / 1e6))
    if a.zip:
        z = out / (name + "-mod.zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            for e in ("pak", "ucas", "utoc"):
                zf.write(str(stem) + "." + e, "pak/" + name + "_mobile_ios." + e)
        print("     ZIP de chia se: %s (giai nen vao Efootxi-China-Data, cac file nam trong pak/)" % z)


def cmd_check(a):
    from collections import Counter
    t = Toc(a.utoc); formats = Counter(); shaders = Counter(); n = 0
    for path, i in t.files.items():
        low = path.lower()
        if "shaderarchive" in low or low.endswith(".ushaderbytecode"):
            shaders["METAL" if "metal" in low else "VULKAN/GLES" if ("vulkan" in low or "gles" in low) else path.rsplit("/", 1)[-1]] += 1
        if low.endswith(".uasset") and ("/textures/" in low or "/texture/" in low or "/t_" in low) and n < 60:
            fmts = set(m.decode() for m in re.findall(rb"PF_[A-Za-z0-9_]+", t.read(i)))
            formats.update(fmts); n += 1
    print("file trong goi :", len(t.files))
    print("texture (mau)  :", dict(formats) or "khong co")
    print("shader         :", dict(shaders) or "khong co")
    android = any(k.startswith("PF_ETC") for k in formats) or shaders.get("VULKAN/GLES")
    print("KET LUAN       :", "CO DAU HIEU ANDROID - tren iPhone de bi trang/loi" if android else "khong thay dau hieu Android")


def cmd_zip_stadium(a):
    folder = Path(a.folder)
    stems = sorted({p.name[:6] for p in folder.glob("pc30??_mobile_ios.ucas")})
    if not stems:
        die("khong thay pc30xx_mobile_ios.ucas trong thu muc")
    with zipfile.ZipFile(_outfile(a.out), "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for s in stems:
            if s in ("pc3001", "pc3011"):
                die("%s la san goc cua game, khong dong goi" % s)
            for e in ("pak", "ucas", "utoc"):
                p = folder / (s + "_mobile_ios." + e)
                if not p.is_file() or p.stat().st_size == 0:
                    die("thieu %s" % p.name)
                zf.write(p, "Download/" + p.name)
    print("XONG: %s (%s). Nguoi dung giai nen roi chep vao thu muc game." % (a.out, ", ".join(stems)))


def main():
    ap = argparse.ArgumentParser(description="Efootxi Modkit (iOS)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("find"); p.add_argument("folder"); p.add_argument("text"); p.set_defaults(fn=cmd_find)
    p = sp.add_parser("list"); p.add_argument("utoc"); p.add_argument("--find"); p.set_defaults(fn=cmd_list)
    p = sp.add_parser("extract"); p.add_argument("utoc"); p.add_argument("out"); p.add_argument("--find"); p.set_defaults(fn=cmd_extract)
    p = sp.add_parser("info"); p.add_argument("uasset"); p.set_defaults(fn=cmd_info)
    p = sp.add_parser("export-image"); p.add_argument("uasset"); p.add_argument("out"); p.add_argument("--ubulk"); p.set_defaults(fn=cmd_export_image)
    p = sp.add_parser("to-ios"); p.add_argument("uasset"); p.add_argument("out"); p.add_argument("--ubulk"); p.set_defaults(fn=cmd_to_ios)
    p = sp.add_parser("replace-image"); p.add_argument("uasset"); p.add_argument("image"); p.add_argument("out")
    p.add_argument("--ubulk"); p.add_argument("--fit", choices=("cover", "stretch", "contain"), default="cover"); p.set_defaults(fn=cmd_replace_image)
    p = sp.add_parser("pack"); p.add_argument("folder"); p.add_argument("out"); p.add_argument("--name", default="pc9500")
    p.add_argument("--zip", action="store_true"); p.set_defaults(fn=cmd_pack)
    p = sp.add_parser("check"); p.add_argument("utoc"); p.set_defaults(fn=cmd_check)
    p = sp.add_parser("zip-stadium"); p.add_argument("folder"); p.add_argument("out"); p.set_defaults(fn=cmd_zip_stadium)
    a = ap.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
