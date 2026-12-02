"""CRI @UTF tables: read, write, CPK table XOR. (tools/music, 25 Oct)"""
import struct
FMT = {0: '>B', 1: '>b', 2: '>H', 3: '>h', 4: '>I', 5: '>i', 6: '>Q', 7: '>q', 8: '>f', 9: '>d'}
SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 9: 8, 0xA: 4, 0xB: 8}


def xor(b):
    """CPK table masking (symmetric)."""
    out = bytearray(b); m = 0x655f
    for i in range(len(out)):
        out[i] ^= m & 0xff; m = (m * 0x4115) & 0xffffffff
    return bytes(out)


def parse(buf, base=0):
    if buf[base:base + 4] != b'@UTF':
        size = len(buf) - base
        dec = xor(buf[base:base + size])
        assert dec[:4] == b'@UTF', 'not a UTF table'
        r = parse(dec); r['masked'] = True; return r
    size = struct.unpack_from('>I', buf, base + 4)[0]; t = buf[base + 8:base + 8 + size]
    ver, rows_off, str_off, data_off, name_off, ncol, rowlen, nrows = struct.unpack_from('>HHIIIHHI', t, 0)

    def s(o):
        e = t.index(b'\0', str_off + o); return t[str_off + o:e].decode('utf-8', 'replace')
    cols = []; p = 24
    for i in range(ncol):
        fl = t[p]; nm = struct.unpack_from('>I', t, p + 1)[0]; p += 5
        st = fl & 0xf0; ty = fl & 0x0f; const = None
        if st == 0x30:
            const, p = _val(t, p, ty, s, data_off)
        cols.append([s(nm), st, ty, const])
    rows = []; pos = []
    for r in range(nrows):
        q = rows_off + r * rowlen; row = {}; ps = {}
        for nm, st, ty, const in cols:
            if st == 0x50:
                ps[nm] = base + 8 + q
                row[nm], q = _val(t, q, ty, s, data_off)
            elif st == 0x30: row[nm] = const
            else: row[nm] = None
        rows.append(row); pos.append(ps)
    return dict(name=s(name_off), cols=cols, rows=rows, ver=ver, pos=pos, masked=False)


def _val(t, p, ty, s, data_off):
    if ty in FMT:
        f = FMT[ty]; return struct.unpack_from(f, t, p)[0], p + SIZE[ty]
    if ty == 0xA: return s(struct.unpack_from('>I', t, p)[0]), p + 4
    if ty == 0xB:
        o, n = struct.unpack_from('>II', t, p); return t[data_off + o:data_off + o + n], p + 8
    raise ValueError(ty)


def write(tab, data_align=None, base_align=None, dedup=False, cpk=False):
    """Serialize {name, cols, rows, ver}. A constant column whose rows differ becomes per-row."""
    if cpk: dedup = True
    if data_align is None: data_align = 1 if cpk else 32 if tab.get('ver', 1) == 0 else 1
    if base_align is None: base_align = 1 if cpk else 32 if tab.get('ver', 1) == 0 else 1
    cols = []
    for nm, st, ty, const in tab['cols']:
        vals = [r.get(nm) for r in tab['rows']]
        if st == 0x30 and any(v != const for v in vals):
            st = 0x50
        if st == 0x50 and not tab['rows']:
            st = 0x10
        cols.append((nm, st, ty, const))
    strings = bytearray(); sidx = {}

    def sref(x):                                   # ACB tools do not share strings, CPK tools do
        if dedup and x in sidx: return sidx[x]
        o = len(strings); strings.extend(x.encode('utf-8') + b'\0'); sidx.setdefault(x, o); return o
    if cpk: strings.extend(b'<NULL>\0')     # CPK tables open their string pool with <NULL>
    name_off = sref(tab['name'])
    blobs = []

    def bref(b):
        if not b: return (0, 0)
        blobs.append(b); return None

    def enc(ty, v, deferred):
        if ty in FMT: return struct.pack(FMT[ty], v)
        if ty == 0xA: return struct.pack('>I', sref(v if v is not None else ''))
        if ty == 0xB:
            v = v or b''
            if not v: return struct.pack('>II', 0, 0)
            deferred.append(v); return b'\0' * 8
        raise ValueError(ty)
    # columns
    colb = bytearray(); fix = []   # (where in table, blob)
    for nm, st, ty, const in cols:
        colb += bytes([st | ty]) + struct.pack('>I', sref(nm))
        if st == 0x30:
            d = []
            colb += enc(ty, const, d)
            if d: fix.append(('col', 24 + len(colb) - 8, d[0]))
    rowlen = sum(SIZE[ty] for nm, st, ty, c in cols if st == 0x50)
    rowsb = bytearray()
    for r in tab['rows']:
        for nm, st, ty, const in cols:
            if st != 0x50: continue
            d = []
            rowsb += enc(ty, r.get(nm), d)
            if d: fix.append(('row', len(rowsb) - 8, d[0]))
    rows_off = 24 + len(colb)
    for r in tab['rows']:
        for nm, st, ty, const in cols:
            if st == 0x50 and ty == 0xA: pass
    str_off = rows_off + len(rowsb)
    data_off = str_off + len(strings)
    # absolute alignment of the data area (8 = @UTF header)
    while (8 + data_off) % base_align: data_off += 1
    data = bytearray(); refs = []
    for kind, at, blob in fix:
        while len(data) % data_align: data += b'\0'
        refs.append((kind, at, len(data), len(blob))); data += blob
    body = bytearray(struct.pack('>HHIIIHHI', tab.get('ver', 1), rows_off, str_off, data_off, name_off, len(cols), rowlen,
                                 len(tab['rows'])))
    body += colb; body += rowsb; body += strings
    body += b'\0' * (data_off - len(body)); body += data
    while len(body) % 4: body += b'\0'
    for kind, at, off, n in refs:
        p = at if kind == 'col' else rows_off + at
        struct.pack_into('>II', body, p, off, n)
    return b'@UTF' + struct.pack('>I', len(body)) + bytes(body)
