"""Clone a UE4.27 zen package under new object names (same-folder renames), keeping it loadable:
name map rebuilt (header sections shifted 8-aligned when it grows), name hashes, export global ids,
import ids and imported package ids recomputed for every renamed package. Export data is untouched."""
import re, struct
from zenpkg import info, hname, objhash, pkgid

def clone(b, renames, folder='/Game/Assets/character/RealFace/'):
    """renames: {old short name: new short name}, all packages in `folder`."""
    s, names, hs, ex = info(b); out = bytearray(b)
    def ren(x):
        for o, n in renames.items():
            x = re.sub(r'(?<![A-Za-z0-9_])' + re.escape(o) + r'(?![A-Za-z0-9_])', n, x)
        return x
    names2 = [ren(x) for x in names]
    seg2 = b''.join(struct.pack('>H', len(x)) + x.encode('latin1') for x in names2)
    room = s['HashesOff'] - s['NamesOff']
    shift = 0 if len(seg2) <= room else -(-(len(seg2) - room) // 8) * 8
    out[s['NamesOff']:s['HashesOff']] = seg2 + bytes(room + shift - len(seg2))
    struct.pack_into('<i', out, 28, len(seg2))
    if shift:
        for at in (32, 40, 44, 48, 52):
            struct.pack_into('<i', out, at, struct.unpack_from('<i', out, at)[0] + shift)
    s, n3, _, ex = info(bytes(out)); assert n3 == names2
    for i, x in enumerate(names2):
        struct.pack_into('<Q', out, s['HashesOff'] + 8 + 8 * i, hname(x))
    pkg = names2[s['Name'] & 0xffffffff]
    for e in ex:
        if e['gii'] != 0xffffffffffffffff:
            struct.pack_into('<Q', out, e['pos'] + 56, objhash(pkg + '.' + names2[e['name']]) | (e['gii'] & (3 << 62)))
    hit = {'imports': 0, 'graph': 0}
    for o, n in renames.items():
        if o == pkg.rsplit('/', 1)[-1] or n == pkg.rsplit('/', 1)[-1]:
            continue
        old_obj, new_obj = objhash(folder + o + '.' + o), objhash(folder + n + '.' + n)
        for p in range(s['ImportOff'], s['ExportOff'], 8):
            v = struct.unpack_from('<Q', out, p)[0]
            if v != 0xffffffffffffffff and (v & ~(3 << 62)) == old_obj:
                struct.pack_into('<Q', out, p, new_obj | (v & (3 << 62))); hit['imports'] += 1
        op, np_ = pkgid(folder + o), pkgid(folder + n)
        g = s['GraphOff']
        for p in range(g, g + s['GraphSize'] - 7, 4):
            if struct.unpack_from('<Q', out, p)[0] == op:
                struct.pack_into('<Q', out, p, np_); hit['graph'] += 1
    return bytes(out), pkg, hit
