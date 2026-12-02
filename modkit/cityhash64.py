"""Pure-Python CityHash64 (Google CityHash v1.0.3 / v1.1 64-bit), as used by Unreal Engine 4.27 IoStore.
No compiler needed on Windows. Verified against the `cityhash` package on random inputs (see selftest)."""
M = 0xFFFFFFFFFFFFFFFF
K0, K1, K2 = 0xc3a5c85c97cb3127, 0xb492b66fbe98f273, 0x9ae16a3b2f90404f
KMUL = 0x9ddfea08eb382d69


def _u64(b, i): return int.from_bytes(b[i:i + 8], 'little')
def _u32(b, i): return int.from_bytes(b[i:i + 4], 'little')
def _rot(v, s): return v if s == 0 else ((v >> s) | (v << (64 - s))) & M
def _smix(v): return v ^ (v >> 47)


def _h128to64(u, v):
    a = ((u ^ v) * KMUL) & M; a ^= a >> 47
    b = ((v ^ a) * KMUL) & M; b ^= b >> 47
    return (b * KMUL) & M


def _hlen16(u, v, mul=None):
    if mul is None:
        return _h128to64(u, v)
    a = ((u ^ v) * mul) & M; a ^= a >> 47
    b = ((v ^ a) * mul) & M; b ^= b >> 47
    return (b * mul) & M


def _hlen0to16(s):
    n = len(s)
    if n >= 8:
        mul = (K2 + n * 2) & M
        a = (_u64(s, 0) + K2) & M
        b = _u64(s, n - 8)
        c = (_rot(b, 37) * mul + a) & M
        d = ((_rot(a, 25) + b) * mul) & M
        return _hlen16(c, d, mul)
    if n >= 4:
        mul = (K2 + n * 2) & M
        a = _u32(s, 0)
        return _hlen16((n + (a << 3)) & M, _u32(s, n - 4), mul)
    if n > 0:
        a, b, c = s[0], s[n >> 1], s[n - 1]
        y = (a + (b << 8)) & 0xFFFFFFFF
        z = (n + (c << 2)) & 0xFFFFFFFF
        return (_smix(((y * K2) ^ (z * K0)) & M) * K2) & M
    return K2


def _hlen17to32(s):
    n = len(s); mul = (K2 + n * 2) & M
    a = (_u64(s, 0) * K1) & M; b = _u64(s, 8)
    c = (_u64(s, n - 8) * mul) & M; d = (_u64(s, n - 16) * K2) & M
    return _hlen16((_rot((a + b) & M, 43) + _rot(c, 30) + d) & M,
                   (a + _rot((b + K2) & M, 18) + c) & M, mul)


def _weak(w, x, y, z, a, b):
    a = (a + w) & M
    b = _rot((b + a + z) & M, 21)
    c = a
    a = (a + x + y) & M
    b = (b + _rot(a, 44)) & M
    return (a + z) & M, (b + c) & M


def _weak_s(s, i, a, b):
    return _weak(_u64(s, i), _u64(s, i + 8), _u64(s, i + 16), _u64(s, i + 24), a, b)


def _hlen33to64(s):
    n = len(s); mul = (K2 + n * 2) & M
    a = (_u64(s, 0) * K2) & M; b = _u64(s, 8); c = _u64(s, n - 24); d = _u64(s, n - 32)
    e = (_u64(s, 16) * K2) & M; f = (_u64(s, 24) * 9) & M; g = _u64(s, n - 8); h = (_u64(s, n - 16) * mul) & M
    u = (_rot((a + g) & M, 43) + (_rot(b, 30) + c) * 9) & M
    v = (((a + g) & M ^ d) + f + 1) & M
    w = (_bswap(((u + v) * mul) & M) + h) & M
    x = (_rot((e + f) & M, 42) + c) & M
    y = ((_bswap(((v + w) * mul) & M) + g) * mul) & M
    z = (e + f + c) & M
    a = (_bswap(((x + z) * mul + y) & M) + b) & M
    b = (_smix(((z + a) * mul + d + h) & M) * mul) & M
    return (b + x) & M


def _bswap(v): return int.from_bytes(v.to_bytes(8, 'little'), 'big')


def CityHash64(s: bytes) -> int:
    s = bytes(s); n = len(s)
    if n <= 32:
        return _hlen0to16(s) if n <= 16 else _hlen17to32(s)
    if n <= 64:
        return _hlen33to64(s)
    x = _u64(s, n - 40)
    y = (_u64(s, n - 16) + _u64(s, n - 56)) & M
    z = _h128to64((_u64(s, n - 48) + n) & M, _u64(s, n - 24))
    v = _weak_s(s, n - 64, n, z)
    w = _weak_s(s, n - 32, (y + K1) & M, x)
    x = (x * K1 + _u64(s, 0)) & M
    n2 = (n - 1) & ~63
    i = 0
    while True:
        x = (_rot((x + y + v[0] + _u64(s, i + 8)) & M, 37) * K1) & M
        y = (_rot((y + v[1] + _u64(s, i + 48)) & M, 42) * K1) & M
        x ^= w[1]
        y = (y + v[0] + _u64(s, i + 40)) & M
        z = (_rot((z + w[0]) & M, 33) * K1) & M
        v = _weak_s(s, i, (v[1] * K1) & M, (x + w[0]) & M)
        w = _weak_s(s, i + 32, (z + w[1]) & M, (y + _u64(s, i + 16)) & M)
        z, x = x, z
        i += 64; n2 -= 64
        if n2 == 0:
            break
    return _h128to64((_h128to64(v[0], w[0]) + _smix(y) * K1 + z) & M,
                     (_h128to64(v[1], w[1]) + x) & M)


def selftest(rounds=3000):
    import os, random
    import cityhash
    for _ in range(rounds):
        b = os.urandom(random.choice([random.randint(0, 80), random.randint(0, 400)]))
        assert CityHash64(b) == cityhash.CityHash64(b), (len(b), b.hex())
    return True


if __name__ == '__main__':
    print(selftest())
