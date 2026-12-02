"""Pure-Python texture decoders (ETC1/ETC2/EAC, ASTC LDR 2D): fallback for modkit when texture2ddecoder
is not installed. Slow, but enough for small game textures. Output is BGRA like texture2ddecoder (26 Oct)."""
MOD = [(2, 8), (5, 17), (9, 29), (13, 42), (18, 60), (24, 80), (33, 106), (47, 183)]
DIST = [3, 6, 11, 16, 23, 32, 41, 64]
EAC = [[-3,-6,-9,-15,2,5,8,14],[-3,-7,-10,-13,2,6,9,12],[-2,-5,-8,-13,1,4,7,12],[-2,-4,-6,-13,1,3,5,12],
       [-3,-6,-8,-12,2,5,7,11],[-3,-7,-9,-11,2,6,8,10],[-4,-7,-8,-11,3,6,7,10],[-3,-5,-8,-11,2,4,7,10],
       [-2,-6,-8,-10,1,5,7,9],[-2,-5,-8,-10,1,4,7,9],[-2,-4,-8,-10,1,3,7,9],[-2,-5,-7,-10,1,4,6,9],
       [-3,-4,-7,-10,2,3,6,9],[-1,-2,-3,-10,0,1,2,9],[-4,-6,-8,-9,3,5,7,8],[-3,-5,-7,-9,2,4,6,8]]
c8 = lambda v: 0 if v < 0 else 255 if v > 255 else v
x4 = lambda v: v * 17
x5 = lambda v: (v << 3) | (v >> 2)
x6 = lambda v: (v << 2) | (v >> 4)
x7 = lambda v: (v << 1) | (v >> 6)


def rgb_block(b):
    w = int.from_bytes(b, 'big'); out = [None] * 16
    idx = lambda i: (((w >> (16 + i)) & 1) << 1) | ((w >> i) & 1)
    diff = (w >> 33) & 1; flip = (w >> 32) & 1
    cw1 = (w >> 37) & 7; cw2 = (w >> 34) & 7
    if not diff:
        c1 = [x4((w >> 60) & 15), x4((w >> 52) & 15), x4((w >> 44) & 15)]
        c2 = [x4((w >> 56) & 15), x4((w >> 48) & 15), x4((w >> 40) & 15)]
    else:
        base = [(w >> 59) & 31, (w >> 51) & 31, (w >> 43) & 31]
        d = [(w >> 56) & 7, (w >> 48) & 7, (w >> 40) & 7]
        d = [v - 8 if v >= 4 else v for v in d]
        s = [base[k] + d[k] for k in range(3)]
        if not 0 <= s[0] <= 31:  # T mode
            r1 = (((w >> 59) & 3) << 2) | ((w >> 56) & 3)
            a = [x4(r1), x4((w >> 52) & 15), x4((w >> 48) & 15)]
            c = [x4((w >> 44) & 15), x4((w >> 40) & 15), x4((w >> 36) & 15)]
            dd = DIST[(((w >> 34) & 3) << 1) | ((w >> 32) & 1)]
            paint = [a, [c8(v + dd) for v in c], c, [c8(v - dd) for v in c]]
            for x in range(4):
                for y in range(4):
                    out[y * 4 + x] = paint[idx(x * 4 + y)]
            return out
        if not 0 <= s[1] <= 31:  # H mode
            r1 = (w >> 59) & 15; g1 = (((w >> 56) & 7) << 1) | ((w >> 52) & 1)
            b1 = (((w >> 51) & 1) << 3) | ((w >> 47) & 7)
            r2 = (w >> 43) & 15; g2 = (w >> 39) & 15; b2 = (w >> 35) & 15
            v1 = (r1 << 8) | (g1 << 4) | b1; v2 = (r2 << 8) | (g2 << 4) | b2
            dd = DIST[(((w >> 34) & 1) << 2) | (((w >> 32) & 1) << 1) | (1 if v1 >= v2 else 0)]
            a = [x4(r1), x4(g1), x4(b1)]; c = [x4(r2), x4(g2), x4(b2)]
            paint = [[c8(v + dd) for v in a], [c8(v - dd) for v in a], [c8(v + dd) for v in c], [c8(v - dd) for v in c]]
            for x in range(4):
                for y in range(4):
                    out[y * 4 + x] = paint[idx(x * 4 + y)]
            return out
        if not 0 <= s[2] <= 31:  # planar
            ro = (w >> 57) & 63; go = (((w >> 56) & 1) << 6) | ((w >> 49) & 63)
            bo = (((w >> 48) & 1) << 5) | (((w >> 43) & 3) << 3) | ((w >> 39) & 7)
            rh = (((w >> 34) & 31) << 1) | ((w >> 32) & 1); gh = (w >> 25) & 127; bh = (w >> 19) & 63
            rv = (w >> 13) & 63; gv = (w >> 6) & 127; bv = w & 63
            O = [x6(ro), x7(go), x6(bo)]; H = [x6(rh), x7(gh), x6(bh)]; V = [x6(rv), x7(gv), x6(bv)]
            for x in range(4):
                for y in range(4):
                    out[y * 4 + x] = [c8((x * (H[k] - O[k]) + y * (V[k] - O[k]) + 4 * O[k] + 2) >> 2) for k in range(3)]
            return out
        c1 = [x5(v) for v in base]; c2 = [x5(v) for v in s]
    for x in range(4):
        for y in range(4):
            second = (y >= 2) if flip else (x >= 2)
            c = c2 if second else c1; a, bb = MOD[cw2 if second else cw1]
            m = (a, bb, -a, -bb)[idx(x * 4 + y)]
            out[y * 4 + x] = [c8(v + m) for v in c]
    return out


def eac_block(b):
    base = b[0]; mult = b[1] >> 4; tab = EAC[b[1] & 15]; bits = int.from_bytes(b[2:8], 'big'); out = [0] * 16
    for x in range(4):
        for y in range(4):
            i = x * 4 + y
            out[y * 4 + x] = c8(base + tab[(bits >> (45 - 3 * i)) & 7] * mult)
    return out


def _decode(data, w, h, alpha):
    bw, bh = (w + 3) // 4, (h + 3) // 4; px = bytearray(w * h * 4); step = 16 if alpha else 8; p = 0
    for by in range(bh):
        for bx in range(bw):
            if alpha:
                al = eac_block(data[p:p + 8]); col = rgb_block(data[p + 8:p + 16])
            else:
                al = [255] * 16; col = rgb_block(data[p:p + 8])
            p += step
            for k in range(16):
                x = bx * 4 + (k & 3); y = by * 4 + (k >> 2)
                if x < w and y < h:
                    o = (y * w + x) * 4; px[o:o + 3] = bytes(col[k]); px[o + 3] = al[k]
    return bytes(px)



QW = [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32]
QC = [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 160, 192, 256]
M32 = 0xFFFFFFFF


def rinfo(r):
    for m in (1, 3, 5):
        if r % m == 0:
            n = (r // m).bit_length() - 1
            if m << n == r:
                return m, n


def bise_bits(r, cnt):
    m, n = rinfo(r)
    if m == 3: return n * cnt + (8 * cnt + 4) // 5
    if m == 5: return n * cnt + (7 * cnt + 2) // 3
    return n * cnt


def bit(v, i): return (v >> i) & 1


def trits(T):
    if (T >> 2) & 7 == 7:
        C = (((T >> 5) & 7) << 2) | (T & 3); t4 = t3 = 2
    else:
        C = T & 31
        if (T >> 5) & 3 == 3: t4 = 2; t3 = bit(T, 7)
        else: t4 = bit(T, 7); t3 = (T >> 5) & 3
    if C & 3 == 3: t2 = 2; t1 = bit(C, 4); t0 = (bit(C, 3) << 1) | (bit(C, 2) & (1 - bit(C, 3)))
    elif (C >> 2) & 3 == 3: t2 = 2; t1 = 2; t0 = C & 3
    else: t2 = bit(C, 4); t1 = (C >> 2) & 3; t0 = (bit(C, 1) << 1) | (bit(C, 0) & (1 - bit(C, 1)))
    return [t0, t1, t2, t3, t4]


def quints(Q):
    if (Q >> 1) & 3 == 3 and (Q >> 5) & 3 == 0:
        q2 = (bit(Q, 0) << 2) | ((bit(Q, 4) & (1 - bit(Q, 0))) << 1) | (bit(Q, 3) & (1 - bit(Q, 0))); q1 = q0 = 4
    else:
        if (Q >> 1) & 3 == 3:
            q2 = 4; C = (((Q >> 3) & 3) << 3) | ((~(Q >> 5) & 3) << 1) | (Q & 1)
        else:
            q2 = (Q >> 5) & 3; C = Q & 31
        if C & 7 == 5: q1 = 4; q0 = (C >> 3) & 3
        else: q1 = (C >> 3) & 3; q0 = C & 7
    return [q0, q1, q2]


def bise(data, pos, r, cnt):
    """returns list of (value_m (low bits), tq, n, m) for cnt values"""
    m, n = rinfo(r); out = []
    rd = lambda p, k: (data >> p) & ((1 << k) - 1)
    if m == 1:
        for i in range(cnt):
            out.append((rd(pos, n), 0)); pos += n
        return out, m, n
    if m == 3:
        while len(out) < cnt:
            ms = []; T = 0; layout = (2, 2, 1, 2, 1); tb = 0
            for k in range(5):
                ms.append(rd(pos, n)); pos += n
                T |= rd(pos, layout[k]) << tb; pos += layout[k]; tb += layout[k]
            for v, t in zip(ms, trits(T)):
                out.append((v, t))
        return out[:cnt], m, n
    while len(out) < cnt:
        ms = []; Q = 0; layout = (3, 2, 2); qb = 0
        for k in range(3):
            ms.append(rd(pos, n)); pos += n
            Q |= rd(pos, layout[k]) << qb; pos += layout[k]; qb += layout[k]
        for v, q in zip(ms, quints(Q)):
            out.append((v, q))
    return out[:cnt], m, n


def rep(v, n, to):
    if n == 0: return 0
    r = 0; s = to
    while s > 0:
        s -= n
        r |= (v << s) if s >= 0 else (v >> -s)
    return r & ((1 << to) - 1)


CB = {(3, 1): (lambda a: 0, 204), (3, 2): (lambda b: b * 0b100010110, 93),
      (3, 3): (lambda cb: (cb << 7) | (cb << 2) | cb, 44), (3, 4): (lambda dcb: (dcb << 6) | dcb, 22),
      (3, 5): (lambda edcb: (edcb << 5) | (edcb >> 2), 11), (3, 6): (lambda fedcb: (fedcb << 4) | (fedcb >> 4), 5),
      (5, 1): (lambda a: 0, 113), (5, 2): (lambda b: b * 0b100001100, 54),
      (5, 3): (lambda cb: (cb << 7) | (cb << 1) | (cb >> 1), 26), (5, 4): (lambda dcb: (dcb << 6) | (dcb >> 1), 13),
      (5, 5): (lambda edcb: (edcb << 5) | (edcb >> 3), 6)}


def unq_color(v, tq, m, n):
    if m == 1: return rep(v, n, 8)
    A = 0x1FF if v & 1 else 0
    f, C = CB[(m, n)]
    B = f(v >> 1) if n > 1 else 0
    T = tq * C + B; T ^= A
    return (A & 0x80) | (T >> 2)


WB = {(3, 1): (lambda a: 0, 50), (3, 2): (lambda b: b * 0b1000101, 23), (3, 3): (lambda cb: (cb << 5) | cb, 11),
      (5, 1): (lambda a: 0, 28), (5, 2): (lambda b: b * 0b1000011, 13)}


def unq_weight(v, tq, m, n):
    if m == 1: w = rep(v, n, 6)
    elif n == 0: w = [0, 32, 63][tq] if m == 3 else [0, 16, 32, 47, 63][tq]
    else:
        A = 0x7F if v & 1 else 0
        f, C = WB[(m, n)]
        B = f(v >> 1) if n > 1 else 0
        T = tq * C + B; T ^= A
        w = (A & 0x20) | (T >> 2)
    return w + 1 if w > 32 else w


def bts(a, b):
    b = (b >> 1) | (a & 0x80); a = (a >> 1) & 0x3F
    if a & 0x20: a -= 0x40
    return a, b


cl = lambda x: 0 if x < 0 else 255 if x > 255 else x
bc = lambda r, g, b, a: ((r + b) >> 1, (g + b) >> 1, b, a)


def endpoints(cem, v):
    if cem == 0: return (v[0],) * 3 + (255,), (v[1],) * 3 + (255,)
    if cem == 1:
        L0 = (v[0] >> 2) | (v[1] & 0xC0); L1 = min(255, L0 + (v[1] & 0x3F))
        return (L0,) * 3 + (255,), (L1,) * 3 + (255,)
    if cem == 4: return (v[0],) * 3 + (v[2],), (v[1],) * 3 + (v[3],)
    if cem == 5:
        a1, a0 = bts(v[1], v[0]); b1, b0 = bts(v[3], v[2])
        return (a0,) * 3 + (b0,), (cl(a0 + a1),) * 3 + (cl(b0 + b1),)
    if cem in (6, 10):
        s = v[3]; a0, a1 = (255, 255) if cem == 6 else (v[4], v[5])
        return ((v[0] * s) >> 8, (v[1] * s) >> 8, (v[2] * s) >> 8, a0), (v[0], v[1], v[2], a1)
    if cem in (8, 12):
        a0, a1 = (255, 255) if cem == 8 else (v[6], v[7])
        if v[1] + v[3] + v[5] >= v[0] + v[2] + v[4]:
            return (v[0], v[2], v[4], a0), (v[1], v[3], v[5], a1)
        return bc(v[1], v[3], v[5], a1), bc(v[0], v[2], v[4], a0)
    if cem in (9, 13):
        d = [0] * 8; b = [0] * 8; k = 8 if cem == 13 else 6; vv = list(v) + [255, 0]
        for i in range(0, 8, 2):
            d[i + 1], b[i] = bts(vv[i + 1], vv[i])
        if cem == 9: b[6] = 255; d[7] = 0
        if d[1] + d[3] + d[5] >= 0:
            return (b[0], b[2], b[4], b[6]), (cl(b[0] + d[1]), cl(b[2] + d[3]), cl(b[4] + d[5]), cl(b[6] + d[7]))
        e0 = bc(cl(b[0] + d[1]), cl(b[2] + d[3]), cl(b[4] + d[5]), cl(b[6] + d[7]))
        e1 = bc(b[0], b[2], b[4], b[6])
        return e0, e1
    raise ValueError('hdr')


def h52(p):
    p &= M32
    p ^= p >> 15; p = (p - (p << 17)) & M32; p = (p + (p << 7)) & M32; p = (p + (p << 4)) & M32
    p ^= p >> 5; p = (p + (p << 16)) & M32; p ^= p >> 7; p ^= p >> 3; p = (p ^ (p << 6)) & M32; p ^= p >> 17
    return p


def part(seed, x, y, pc, small):
    if small: x <<= 1; y <<= 1
    seed += (pc - 1) * 1024; r = h52(seed)
    s = [(r >> k) & 0xF for k in (0, 4, 8, 12, 16, 20, 24, 28, 18, 22, 26)] + [((r >> 30) | (r << 2)) & 0xF]
    s = [v * v for v in s]
    if seed & 1:
        sh1 = 4 if seed & 2 else 5; sh2 = 6 if pc == 3 else 5
    else:
        sh1 = 6 if pc == 3 else 5; sh2 = 4 if seed & 2 else 5
    sh3 = sh1 if seed & 0x10 else sh2
    sh = [sh1, sh2, sh1, sh2, sh1, sh2, sh1, sh2, sh3, sh3, sh3, sh3]
    s = [v >> k for v, k in zip(s, sh)]
    a = (s[0] * x + s[1] * y + (r >> 14)) & 0x3F
    b = (s[2] * x + s[3] * y + (r >> 10)) & 0x3F
    c = (s[4] * x + s[5] * y + (r >> 6)) & 0x3F if pc >= 3 else 0
    d = (s[6] * x + s[7] * y + (r >> 2)) & 0x3F if pc >= 4 else 0
    if a >= b and a >= c and a >= d: return 0
    if b >= c and b >= d: return 1
    if c >= d: return 2
    return 3


ERR = None


def block_mode(bm):
    if bm & 3:
        q = ((bm >> 4) & 1) | ((bm & 3) << 1); A = (bm >> 5) & 3; B = (bm >> 7) & 3; k = (bm >> 2) & 3
        if k == 0: W, H = B + 4, A + 2
        elif k == 1: W, H = B + 8, A + 2
        elif k == 2: W, H = A + 2, B + 8
        else:
            B &= 1
            W, H = (B + 2, A + 2) if bm & 0x100 else (A + 2, B + 6)
        D = bit(bm, 10); Hp = bit(bm, 9)
    else:
        q = ((bm >> 1) & 6) | ((bm >> 4) & 1)
        if bm & 0xF == 0: return None
        A = (bm >> 5) & 3; k = (bm >> 7) & 3; D = bit(bm, 10); Hp = bit(bm, 9)
        if k == 0: W, H = 12, A + 2
        elif k == 1: W, H = A + 2, 12
        elif k == 2: W, H = A + 6, ((bm >> 9) & 3) + 6; D = Hp = 0
        else:
            k2 = (bm >> 5) & 3
            if k2 == 0: W, H = 6, 10
            elif k2 == 1: W, H = 10, 6
            else: return None
    if q < 2: return None
    return W, H, D, QW[q - 2 + 6 * Hp]


def decode_block(blk, bw, bh):
    v = int.from_bytes(blk, 'little'); err = [(255, 0, 255, 255)] * (bw * bh)
    bm = v & 0x7FF
    if bm & 0x1FF == 0x1FC:
        if bit(v, 9): return err
        c = tuple(((v >> (64 + 16 * i)) & 0xFFFF) >> 8 for i in range(4))
        return [c] * (bw * bh)
    md = block_mode(bm)
    if md is None: return err
    W, H, D, wr = md
    if W > bw or H > bh: return err
    nw = W * H * (D + 1)
    if nw > 64: return err
    wbits = bise_bits(wr, nw)
    if wbits < 24 or wbits > 96: return err
    pc = ((v >> 11) & 3) + 1
    if D and pc == 4: return err
    below = 128 - wbits
    if pc == 1:
        cems = [(v >> 13) & 15]; cstart = 17; extra = 0
    else:
        seed = (v >> 13) & 0x3FF; f = (v >> 23) & 0x3F; cstart = 29
        if f & 3 == 0:
            cems = [(f >> 2) & 15] * pc; extra = 0
        else:
            extra = 3 * pc - 4
            eb = (v >> (below - extra)) & ((1 << extra) - 1)
            allb = (f >> 2) | (eb << 4); base = (f & 3) - 1
            cems = [((base + bit(allb, i)) << 2) | ((allb >> (pc + 2 * i)) & 3) for i in range(pc)]
    ccs_pos = below - extra - (2 if D else 0)
    ccs = (v >> ccs_pos) & 3 if D else -1
    nvals = sum(((c >> 2) + 1) * 2 for c in cems)
    if nvals > 18: return err
    avail = ccs_pos - cstart
    cr = None
    for r in QC:
        if bise_bits(r, nvals) <= avail: cr = r
    if cr is None: return err
    vals, m, n = bise(v, cstart, cr, nvals)
    cv = [unq_color(a, t, m, n) for a, t in vals]
    eps = []; p = 0
    try:
        for c in cems:
            k = ((c >> 2) + 1) * 2; eps.append(endpoints(c, cv[p:p + k])); p += k
    except ValueError:
        return err
    rev = int('{:0128b}'.format(v)[::-1], 2)
    wv, m, n = bise(rev, 0, wr, nw)
    w = [unq_weight(a, t, m, n) for a, t in wv]
    planes = [w[0::2], w[1::2]] if D else [w]
    Ds = (1024 + bw // 2) // (bw - 1); Dt = (1024 + bh // 2) // (bh - 1)
    small = bw * bh < 31; out = []
    for t in range(bh):
        for s in range(bw):
            gs = (Ds * s * (W - 1) + 32) >> 6; gt = (Dt * t * (H - 1) + 32) >> 6
            js, fs, jt, ft = gs >> 4, gs & 15, gt >> 4, gt & 15
            w11 = (fs * ft + 8) >> 4; w10 = ft - w11; w01 = fs - w11; w00 = 16 - fs - ft + w11
            i0 = js + jt * W
            def g(pl, i):
                return pl[i] if i < len(pl) else 0
            pw = [(g(pl, i0) * w00 + g(pl, i0 + 1) * w01 + g(pl, i0 + W) * w10 + g(pl, i0 + W + 1) * w11 + 8) >> 4 for pl in planes]
            pi = part(seed, s, t, pc, small) if pc > 1 else 0
            e0, e1 = eps[pi]; px = []
            for ch in range(4):
                ww = pw[1] if ch == ccs else pw[0]
                c0 = e0[ch] * 257; c1 = e1[ch] * 257
                px.append(((c0 * (64 - ww) + c1 * ww + 32) >> 6) >> 8)
            out.append(tuple(px))
    return out


def _astc(data, w, h, bw, bh):
    nx = (w + bw - 1) // bw; ny = (h + bh - 1) // bh; img = bytearray(w * h * 4); p = 0
    for by in range(ny):
        for bx in range(nx):
            px = decode_block(data[p:p + 16], bw, bh); p += 16
            for k, c in enumerate(px):
                x = bx * bw + k % bw; y = by * bh + k // bw
                if x < w and y < h:
                    o = (y * w + x) * 4; img[o:o + 4] = bytes(c)
    return bytes(img)


def _bgra(rgba):
    b = bytearray(rgba); b[0::4], b[2::4] = b[2::4], b[0::4]
    return bytes(b)


def decode_etc2(d, w, h): return _bgra(_decode(d, w, h, False))
def decode_etc2a8(d, w, h): return _bgra(_decode(d, w, h, True))
decode_etc1 = decode_etc2
def decode_astc(d, w, h, bw, bh): return _bgra(_astc(d, w, h, bw, bh))
def _unsupported(*a): raise RuntimeError('dinh dang nay can texture2ddecoder (pip install texture2ddecoder)')
decode_bc1 = decode_bc3 = decode_bc5 = _unsupported
