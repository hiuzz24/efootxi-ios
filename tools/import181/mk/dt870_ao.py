"""x36b: add the 4 new realUni kit files to the iOS dt870 the way efootxi 1.8.1 Android itself lists them.

The TOC is the Android 1.8.1 TOC (same 105 rows, same order, same IDs, encrypted), with sizes/offsets
pointing at the iOS payloads. The header is the iOS header (encrypted, same size) with the counts updated.
Every iOS file keeps its exact bytes and position; the 4 kit files are appended at the end."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cpk_toc import decrypt_utf
from cpk_like_base import _layout, _get, _set, _packet
from merge_cpk import read_cpk

def build(ios_bytes, and_bytes):
    henc, hn, hp = _packet(ios_bytes, 0)
    hro, _, _, hcols, _, ht = _layout(bytes(hp)); ht = bytearray(ht)
    H = lambda k: _get(ht, hro, *hcols[k])
    toc_off, content_off, align = H('TocOffset'), H('ContentOffset'), H('Align')
    rel = min(toc_off, content_off)
    ios_files = read_cpk(ios_bytes)[3]
    and_files = read_cpk(and_bytes)[3]
    aenc, an, ap = _packet(and_bytes, 2048)
    ro, rl, nrows, cols, s, tt = _layout(bytes(ap)); tt = bytearray(tt)
    out = bytearray(ios_bytes)
    A = lambda n: (n + align - 1) // align * align
    keys, added, sizes = set(), [], []
    for i in range(nrows):
        b = ro + i * rl
        key = (s(_get(tt, b, *cols['DirName'])), s(_get(tt, b, *cols['FileName'])))
        keys.add(key)
        if key in ios_files:
            row, payload = ios_files[key]
            off = row['FileOffset']
        else:
            if not key[0].startswith('common/etc/uniform/'):
                raise ValueError('file mới không phải áo: %r' % (key,))
            payload = and_files[key][1]
            at = A(len(out)); out += b'\0' * (at - len(out)) + payload; off = at - rel
            added.append('/'.join(key))
        _set(tt, b, *cols['FileOffset'], off)
        _set(tt, b, *cols['FileSize'], len(payload)); _set(tt, b, *cols['ExtractSize'], len(payload))
        sizes.append(len(payload))
    if not set(ios_files) <= keys:
        raise ValueError('TOC Android thiếu file iOS: %r' % sorted(set(ios_files) - keys))
    ap[8:] = tt
    traw = decrypt_utf(bytes(ap)) if aenc else bytes(ap)
    if toc_off + 16 + len(traw) > content_off:
        raise ValueError('TOC không vừa')
    out[toc_off:toc_off + 16] = and_bytes[2048:2064]
    out[toc_off + 16:toc_off + 16 + len(traw)] = traw
    pad_end = content_off  # keep the rest of the iOS gap bytes as they were
    for k, v in (('TocSize', 16 + len(traw)), ('Files', nrows), ('ContentSize', len(out) - content_off),
                 ('EnabledPackedSize', sum(sizes)), ('EnabledDataSize', sum(sizes))):
        _set(ht, hro, *hcols[k], v)
    hp[8:] = ht
    hraw = decrypt_utf(bytes(hp)) if henc else bytes(hp)
    assert len(hraw) == hn
    out[16:16 + hn] = hraw
    out = bytes(out)
    check = read_cpk(out)[3]
    for k, (_, p) in ios_files.items():
        assert check[k][1] == p, k
    for k in check:
        if k not in ios_files:
            assert check[k][1] == and_files[k][1], k
    return out, added

if __name__ == '__main__':
    import hashlib, json
    out, added = build(open(sys.argv[1], 'rb').read(), open(sys.argv[2], 'rb').read())
    open(sys.argv[3], 'wb').write(out)
    print(json.dumps(dict(added=added, size=len(out), sha256=hashlib.sha256(out).hexdigest()), indent=1))
