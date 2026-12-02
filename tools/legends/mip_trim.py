"""Drop the largest mip levels of an inline BGRA8 Texture2D package (iOS memory: 2048 -> 1024)."""
import struct, sys
sys.path.insert(0, __import__('os').path.dirname(__file__))
import efootxi_modkit as mk

def trim(b, max_size=1024):
    t = mk.tex_parse(b); assert t['fmt'] == 'PF_B8G8R8A8'
    mips = t['mips']; drop = 0
    while drop < len(mips) - 1 and max(mips[drop]['x'], mips[drop]['y']) > max_size: drop += 1
    if not drop: return b, 0
    assert not any(m['flags'] & 0x100 for m in mips)
    f = t['f']; C = mips[0]['off'] - mips[0]['ds']
    keep = mips[drop:]
    head = bytearray(b[:t['start']])
    struct.pack_into('<III', head, f - 16, keep[0]['x'], keep[0]['y'], 1)
    p = f + len(t['fmt']) + 1; first, count = struct.unpack_from('<II', head, p)
    struct.pack_into('<II', head, p, first, len(keep))
    body = bytearray()
    for m in keep:
        ds = len(head) + len(body) + 24
        body += struct.pack('<IIIIq', 1, m['flags'], len(m['data']), len(m['data']), ds + C) + m['data'] + struct.pack('<III', m['x'], m['y'], 1)
    out = head + body + b[t['end']:]
    delta = len(out) - len(b); s = mk._summary(b)
    struct.pack_into('<Q', out, s['ExportOff'] + 8, struct.unpack_from('<Q', b, s['ExportOff'] + 8)[0] + delta)
    struct.pack_into('<q', out, f - 24, struct.unpack_from('<q', b, f - 24)[0] + delta)
    out = bytes(out); v = mk.tex_parse(out)
    assert [m['data'] for m in v['mips']] == [m['data'] for m in keep] and v['mips'][0]['x'] == keep[0]['x']
    return out, drop
