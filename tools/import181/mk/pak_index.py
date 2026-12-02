"""Minimal reader for UE4.27 legacy .pak (v11) file names (encrypted index, full directory index)."""
import struct
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = 0x5A6F12E1


def _dec(key, b):
    d = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return d.update(b) + d.finalize()


def _fstr(b, p):
    n, = struct.unpack_from('<i', b, p); p += 4
    if n < 0:
        return b[p:p - 2 * n].decode('utf-16-le').rstrip('\0'), p - 2 * n
    return b[p:p + n].decode('latin1').rstrip('\0'), p + n


def names(data, key):
    for size in (221, 222, 205, 189):
        f = data[-size:]
        enc = f[16]
        magic, version, ioff, isize = struct.unpack_from('<IiQQ', f, 17)
        if magic == MAGIC:
            break
    else:
        raise ValueError('not a pak')
    idx = data[ioff:ioff + isize]
    if enc:
        idx = _dec(key, idx[:len(idx) // 16 * 16])
    mount, p = _fstr(idx, 0)
    count, seed = struct.unpack_from('<iQ', idx, p); p += 12
    has_path, = struct.unpack_from('<i', idx, p); p += 4
    if has_path:
        p += 8 + 8 + 20
    has_full, = struct.unpack_from('<i', idx, p); p += 4
    if not has_full:
        return mount, []
    doff, dsize = struct.unpack_from('<QQ', idx, p)
    d = data[doff:doff + dsize]
    if enc:
        d = _dec(key, d[:len(d) // 16 * 16])
    q = 0; out = []
    ndirs, = struct.unpack_from('<i', d, q); q += 4
    for _ in range(ndirs):
        dname, q = _fstr(d, q)
        nfiles, = struct.unpack_from('<i', d, q); q += 4
        for _ in range(nfiles):
            fname, q = _fstr(d, q); q += 4
            out.append(dname + fname)
    return mount, out
