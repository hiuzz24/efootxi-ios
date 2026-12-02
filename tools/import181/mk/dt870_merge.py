"""Add to the iOS dt870 every player / card / coach row that a newer efootxi dt870 has and iOS lacks.
Existing rows are never changed (same additive rule as x31 dt870_ziru.py).

x36: the CPK is rebuilt only with cpk_like_base (same layout, same encrypted header/TOC as the iOS file).
Adding new files (uniform .bin) needs a rewritten, unencrypted TOC; the iOS game stalled on that CPK
right after login (x35 import, 24/11), so new files are no longer added."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dt870_ziru as dz
from merge_cpk import read_cpk


def _same_container(base, out):
    """Header and TOC packets stay encrypted, same sizes and file list as the iOS base."""
    for off in (0, 2048):
        if base[off:off + 4] != out[off:off + 4]:
            raise ValueError('CPK đổi cấu trúc')
        nb = struct.unpack_from('<Q', base, off + 8)[0]; no = struct.unpack_from('<Q', out, off + 8)[0]
        if nb != no or (base[off + 16:off + 20] == b'@UTF') != (out[off + 16:off + 20] == b'@UTF'):
            raise ValueError('CPK đổi header/TOC')
    if set(read_cpk(base)[3]) != set(read_cpk(out)[3]):
        raise ValueError('CPK đổi danh sách file')


def merge(base_bytes, new_bytes):
    saved = dz.NEW_UNIFORMS
    base_files = set(read_cpk(base_bytes)[3]); src_files = read_cpk(new_bytes)[3]
    dz.NEW_UNIFORMS = set()
    try:
        out, report = dz.merge(base_bytes, new_bytes)
    finally:
        dz.NEW_UNIFORMS = saved
    _same_container(base_bytes, out)
    report['uniform_files'] = 0
    report['new_files_not_added'] = sorted('/'.join(k) for k in src_files if k not in base_files)[:50]
    return out, report


if __name__ == '__main__':
    import hashlib, json
    a, b, o = sys.argv[1:4]
    out, report = merge(open(a, 'rb').read(), open(b, 'rb').read())
    open(o, 'wb').write(out)
    print(json.dumps(dict(report=report, size=len(out), sha256=hashlib.sha256(out).hexdigest()), ensure_ascii=False, indent=1))
