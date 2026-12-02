#!/usr/bin/env python3
"""In-place editor for IoStore packs such as pc7000_mobile_ios (.utoc/.ucas/.pak).

Preserves the Package Store chunk (4,967 packages linked to card backgrounds)
and all untouched assets while replacing specific textures or raw .uasset/.ubulk
files. Works on both unencrypted (flags=9) and AES-encrypted (flags=11) containers.

Examples:
  python tools/ipa/edit_pc7000.py list pc7000_mobile_ios.utoc --find T_90sysAd
  python tools/ipa/edit_pc7000.py extract pc7000_mobile_ios.utoc out_dir --find T_90sysAd --png
  python tools/ipa/edit_pc7000.py replace-png pc7000_mobile_ios.utoc T_90sysAd_face_07 new_banner.png --out-dir patched_pak
  python tools/ipa/edit_pc7000.py replace-raw pc7000_mobile_ios.utoc SomeAsset.uasset modified.uasset --out-dir patched_pak
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(REPO / 'modkit'))

import efootxi_modkit as mk  # noqa: E402


def _aes_ecb_enc(b: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    pad = (-len(b)) & 15
    if pad:
        b = b + b'\0' * pad
    enc = Cipher(algorithms.AES(mk.PAK_KEY), modes.ECB()).encryptor()
    return enc.update(b) + enc.finalize()


def _compress_blocks(data: bytes, cbs: int, encrypt: bool) -> list[tuple[bytes, int, int, int]]:
    out = []
    if not data:
        return out
    for off in range(0, len(data), cbs):
        raw = data[off:off + cbs]
        comp = zlib.compress(raw, 9)
        chunk, m = (comp, 1) if len(comp) < len(raw) else (raw, 0)
        cs = len(chunk)
        stored = _aes_ecb_enc(chunk) if encrypt else chunk
        out.append((stored, cs, len(raw), m))
    return out


def _resolve_asset(toc: mk.Toc, query: str) -> str:
    q = query.strip().lower().replace('\\', '/')
    matches = [p for p in sorted(toc.files) if q in p.lower() and p.lower().endswith('.uasset')]
    if not matches:
        matches = [p for p in sorted(toc.files) if q in p.lower()]
    if not matches:
        raise KeyError(f'No asset matching {query!r} in {toc.path}')
    exact = [p for p in matches if p.lower() == q or p.lower() == q + '.uasset']
    if len(exact) == 1:
        return exact[0]
    if len(matches) == 1:
        return matches[0]
    sample = '\n  '.join(matches[:12])
    raise ValueError(f'Multiple assets matched {query!r}:\n  {sample}\nUse a more specific path.')


def _prepare_target(utoc_src: Path, out_dir: str | None, in_place: bool) -> Path:
    if not in_place and not out_dir:
        raise ValueError('Specify either --out-dir DIR (safe copy) or --in-place')
    if in_place:
        return utoc_src
    dst_dir = Path(out_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    stem = utoc_src.stem
    for ext in ('.utoc', '.ucas', '.pak'):
        src = utoc_src.with_suffix(ext)
        if src.is_file():
            dst = dst_dir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
    return dst_dir / utoc_src.name


def _patch_container(utoc_path: Path, updates: dict[int, bytes]):
    """Rewrite specific chunk indices in-place in .utoc/.ucas without touching Package Store."""
    toc = mk.Toc(str(utoc_path))
    raw = bytes(toc.raw)
    hs, ec, bc, bs, nc, nl, cbs, dis, pc = struct.unpack_from('<IIIIIIIII', raw, 20)
    assert bs == 12, f'Unexpected IoStore block size {bs}'
    encrypt = bool(toc.flags & 2)

    p_ids = hs
    p_ol = p_ids + 12 * ec
    p_blocks = p_ol + 10 * ec
    p_methods = p_blocks + bs * bc
    p_di = p_methods + nc * nl
    p_metas = p_di + dis

    ids_sec = raw[p_ids:p_ol]
    ol_list = list(toc.ol)
    blocks_list = list(toc.blocks)
    methods_di = bytearray(raw[p_methods:p_metas])
    metas_sec = bytearray(raw[p_metas:])
    meta_stride = len(metas_sec) // ec if ec else 33

    ucas_path = utoc_path.with_suffix('.ucas')
    with open(ucas_path, 'r+b') as uf:
        uf.seek(0, os.SEEK_END)
        for idx, new_bytes in updates.items():
            orig_voff, orig_len = ol_list[idx]
            orig_nblk = (orig_len + cbs - 1) // cbs if orig_len else 0
            new_chunks = _compress_blocks(new_bytes, cbs, encrypt)

            if len(new_chunks) <= orig_nblk:
                start_bi = orig_voff // cbs
                new_voff = orig_voff
            else:
                start_bi = len(blocks_list)
                new_voff = start_bi * cbs
                blocks_list.extend([(0, 0, 0, 0)] * len(new_chunks))

            for k, (stored, cs, us, m) in enumerate(new_chunks):
                ucas_off = uf.tell()
                uf.write(stored)
                blocks_list[start_bi + k] = (ucas_off, cs, us, m)

            ol_list[idx] = (new_voff, len(new_bytes))
            if ec and len(metas_sec) >= meta_stride * (idx + 1) and meta_stride >= 20:
                m_pos = meta_stride * idx
                metas_sec[m_pos:m_pos + 20] = hashlib.sha1(new_bytes).digest()

    head = bytearray(raw[:hs])
    struct.pack_into('<I', head, 28, len(blocks_list))
    ol_sec = b''.join(o.to_bytes(5, 'big') + n.to_bytes(5, 'big') for o, n in ol_list)
    blocks_sec = b''.join(
        o.to_bytes(5, 'little') + cs.to_bytes(3, 'little') + us.to_bytes(3, 'little') + bytes([m])
        for o, cs, us, m in blocks_list
    )
    out_utoc = bytes(head) + ids_sec + ol_sec + blocks_sec + bytes(methods_di) + bytes(metas_sec)
    tmp = utoc_path.with_suffix('.utoc.building')
    tmp.write_bytes(out_utoc)
    os.replace(tmp, utoc_path)

    # Read back and verify every patched chunk
    chk = mk.Toc(str(utoc_path))
    for idx, want in updates.items():
        got = chk.read(idx)
        if got != want:
            raise AssertionError(f'Read-back mismatch on chunk {idx}: {len(got)} vs {len(want)}')


def _inplace_bgra8(orig_uasset: bytes, orig_ubulk: bytes | None, img) -> tuple[bytes, bytes | None]:
    """Update mip pixel data inside existing BGRA8 texture preserving exact asset/ubulk byte sizes."""
    from PIL import Image
    info = mk.tex_parse(orig_uasset, orig_ubulk)
    if info['fmt'] != 'PF_B8G8R8A8':
        raise ValueError(f'Expected PF_B8G8R8A8, got {info["fmt"]}')
    nu = bytearray(orig_uasset)
    nb = bytearray(orig_ubulk) if orig_ubulk is not None else None
    rgba = img.convert('RGBA')
    for m in info['mips']:
        px = rgba.resize((m['x'], m['y']), Image.LANCZOS).tobytes('raw', 'BGRA')
        if m['flags'] & 0x100:
            off = m['off']
            if nb is None or off < 0 or off + len(px) > len(nb):
                raise ValueError('Mip exceeds .ubulk bounds')
            nb[off:off + len(px)] = px
        else:
            ds = m['ds']
            if ds < 0 or ds + len(px) > len(nu):
                raise ValueError('Mip exceeds .uasset bounds')
            nu[ds:ds + len(px)] = px
    return bytes(nu), (bytes(nb) if nb is not None else None)


def cmd_list(a):
    t = mk.Toc(a.utoc)
    pkg_chunks = sum(1 for cid in t.ids if len(cid) == 12 and cid[11] == 10)
    print(f'Container: {a.utoc} | files={len(t.files)} chunks={len(t.ids)} blocks={len(t.blocks)} flags={t.flags} pkg_store_chunks={pkg_chunks}')
    filt = a.find.lower() if a.find else None
    shown = 0
    for p, idx in sorted(t.files.items()):
        if filt and filt not in p.lower():
            continue
        _, ln = t.ol[idx]
        print(f'[{idx:5d}] {ln:9d}B | {p}')
        shown += 1
    if filt:
        print(f'Matched: {shown} / {len(t.files)}')


def cmd_extract(a):
    t = mk.Toc(a.utoc)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    filt = a.find.lower() if a.find else None
    paths = [p for p in sorted(t.files) if (not filt or filt in p.lower())]
    for p in paths:
        dst = out / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(t.read(t.files[p]))
    png_count = 0
    if a.png:
        from PIL import Image
        for p in paths:
            if not p.lower().endswith('.uasset'):
                continue
            b = t.read(t.files[p])
            ub_p = p[:-7] + '.ubulk'
            ub = t.read(t.files[ub_p]) if ub_p in t.files else None
            try:
                info = mk.tex_parse(b, ub)
                m = info['mips'][0]
                png_out = (out / p).with_suffix('.png')
                Image.frombytes(
                    'RGBA', (m['x'], m['y']), mk.decode_mip(info['fmt'], m),
                    'raw', 'BGRA' if info['fmt'] == 'PF_B8G8R8A8' else 'RGBA',
                ).save(png_out)
                png_count += 1
            except BaseException:
                continue
    print(f'Extracted {len(paths)} asset(s) to {out}' + (f' (+ {png_count} PNGs)' if a.png else ''))


def cmd_replace_png(a):
    from PIL import Image
    utoc_src = Path(a.utoc)
    toc = mk.Toc(str(utoc_src))
    asset_p = _resolve_asset(toc, a.asset)
    if not asset_p.lower().endswith('.uasset'):
        raise ValueError(f'Target must be a .uasset texture, got {asset_p}')
    u_idx = toc.files[asset_p]
    orig_u = toc.read(u_idx)
    ub_p = asset_p[:-7] + '.ubulk'
    b_idx = toc.files.get(ub_p)
    orig_b = toc.read(b_idx) if b_idx is not None else None

    info = mk.tex_parse(orig_u, orig_b)
    img = Image.open(a.image).convert('RGBA')
    updates = {}

    if not a.to_bgra8 and info['fmt'] == 'PF_B8G8R8A8':
        m0 = info['mips'][0]
        fitted = mk._image_fit(img, m0['x'], m0['y'], a.fit)
        new_u, new_b = _inplace_bgra8(orig_u, orig_b, fitted)
        updates[u_idx] = new_u
        if b_idx is not None and new_b is not None:
            updates[b_idx] = new_b
    else:
        new_u = mk.replace_image(orig_u, img, a.fit, orig_b)
        updates[u_idx] = new_u
        if b_idx is not None:
            updates[b_idx] = b''

    target_utoc = _prepare_target(utoc_src, a.out_dir, a.in_place)
    _patch_container(target_utoc, updates)
    print(f'OK: {target_utoc} | patched {asset_p} ({len(orig_u)}B -> {len(updates[u_idx])}B)')


def cmd_replace_raw(a):
    utoc_src = Path(a.utoc)
    toc = mk.Toc(str(utoc_src))
    q = a.asset.strip().lower().replace('\\', '/')
    matches = [p for p in sorted(toc.files) if q in p.lower()]
    exact = [p for p in matches if p.lower() == q]
    asset_p = exact[0] if len(exact) == 1 else (matches[0] if len(matches) == 1 else None)
    if not asset_p:
        raise ValueError(f'Ambiguous or missing asset {a.asset!r}: {matches[:10]}')
    new_bytes = Path(a.file).read_bytes()
    target_utoc = _prepare_target(utoc_src, a.out_dir, a.in_place)
    _patch_container(target_utoc, {toc.files[asset_p]: new_bytes})
    print(f'OK: {target_utoc} | replaced {asset_p} ({len(new_bytes):,} bytes)')


def main():
    ap = argparse.ArgumentParser(description='In-place IoStore editor for pc7000_mobile_ios (preserves Package Store)')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('list', help='List container assets and Package Store status')
    p.add_argument('utoc')
    p.add_argument('--find', help='Filter by asset path substring')
    p.set_defaults(fn=cmd_list)

    p = sp.add_parser('extract', help='Extract assets (and optionally decode textures to PNG)')
    p.add_argument('utoc')
    p.add_argument('out_dir')
    p.add_argument('--find', help='Filter by asset path substring')
    p.add_argument('--png', action='store_true', help='Also export extracted textures as PNG')
    p.set_defaults(fn=cmd_extract)

    p = sp.add_parser('replace-png', help='Replace a texture in-place preserving Package Store')
    p.add_argument('utoc')
    p.add_argument('asset', help='Texture path or unique substring inside container')
    p.add_argument('image', help='Replacement PNG/JPG image')
    p.add_argument('--out-dir', help='Copy pak/ucas/utoc to this folder before patching (recommended)')
    p.add_argument('--in-place', action='store_true', help='Modify source .utoc/.ucas directly')
    p.add_argument('--fit', choices=('cover', 'stretch', 'contain'), default='cover')
    p.add_argument('--to-bgra8', action='store_true', help='Inline mips into single BGRA8 .uasset (use if source is ASTC/DXT)')
    p.set_defaults(fn=cmd_replace_png)

    p = sp.add_parser('replace-raw', help='Replace any raw .uasset/.ubulk chunk in-place preserving Package Store')
    p.add_argument('utoc')
    p.add_argument('asset', help='Asset path or unique substring inside container')
    p.add_argument('file', help='Replacement raw bytes file')
    p.add_argument('--out-dir', help='Copy pak/ucas/utoc to this folder before patching')
    p.add_argument('--in-place', action='store_true', help='Modify source .utoc/.ucas directly')
    p.set_defaults(fn=cmd_replace_raw)

    args = ap.parse_args()
    args.fn(args)


if __name__ == '__main__':
    main()
