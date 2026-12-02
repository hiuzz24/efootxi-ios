"""x31: thêm vào dt870 của Efootxi các cầu thủ / thẻ / HLV mới trong dt870 của Ziru (29/10), không đổi dòng đã có.

Bảng chèn theo khoá (giữ thứ tự): Player.bin (400 B, khoá +8), PlayerAppearance.bin (64), PlayerVariationDetail.bin
(168), PlayerVariationPrSkill.bin (16), BootsList.bin / GloveList.bin (16, chỉ cầu thủ mới), Coach.bin (176).
Thêm cuối bảng: PlayerWeekly.bin (16 B, chỉ thẻ / cầu thủ mới), CoachVariationDetail.bin (160 B, HLV mới),
filenameConvTable.csv (dòng mới). Cách ghi CPK như tools/legends/build_dt870.py.
"""
import os, struct, sys, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from merge_cpk import read_cpk, merge as merge_cpk  # noqa: E402
from wes import unpack_wesys  # noqa: E402
import cpk_like_base  # noqa: E402

KEYED = {'Player.bin': (400, 8), 'PlayerAppearance.bin': (64, 0), 'PlayerVariationDetail.bin': (168, 0),
         'PlayerVariationPrSkill.bin': (16, 0), 'Coach.bin': (176, 0)}
NEW_PLAYER_ONLY = {'BootsList.bin': (16, 0), 'GloveList.bin': (16, 0)}
NEW_UNIFORMS = {
    ('common/etc/uniform/team/108', '108_DEF_4th_realUni.bin'),
    ('common/etc/uniform/team/5082', '5082_DEF_3rd_realUni.bin'),
    ('common/etc/uniform/team/5082', '5082_DEF_4th_realUni.bin'),
    ('common/etc/uniform/team/5082', '5082_DEF_6th_realUni.bin'),
}


def _xor(payload, compressed, size):
    payload = bytearray(payload); x, y, z = 0xed5b2960, 0x4a523b4e, 0xf3a31bad; w = (compressed | size << 16) & 0xffffffff
    for p in range(0, compressed // 4 * 4, 4):
        t = (x ^ x << 11) & 0xffffffff; x, y, z = y, z, w; w = (w ^ w >> 19 ^ t ^ t >> 8) & 0xffffffff
        struct.pack_into('<I', payload, p, struct.unpack_from('<I', payload, p)[0] ^ w)
    return bytes(payload)


def wes(raw):
    c = zlib.compress(raw, 9)
    out = b'\xff\x22\x83WESYS' + struct.pack('<II', len(c), len(raw)) + _xor(c, len(c), len(raw))
    assert unpack_wesys(out) == raw
    return out


def _tables(data):
    H, HS, TS, F = read_cpk(data)
    return F, {f: (unpack_wesys(p) if p[3:8] == b'WESYS' else p) for (d, f), (row, p) in F.items()}


def _rows(raw, n, ko):
    return {struct.unpack_from('<Q', raw, i + ko)[0]: raw[i:i + n] for i in range(0, len(raw), n)}


def merge(base_bytes, ziru_bytes):
    files, base = _tables(base_bytes)
    _, z = _tables(ziru_bytes)
    rep, report = {}, {}
    new_keys = {}
    for name, (n, ko) in KEYED.items():
        b, zz = _rows(base[name], n, ko), _rows(z[name], n, ko)
        add = {k: v for k, v in zz.items() if k not in b}
        new_keys[name] = set(add)
        if add:
            b.update(add)
            rep[name] = b''.join(b[k] for k in sorted(b))
        report[name] = len(add)
    players = new_keys['Player.bin'] | new_keys['PlayerVariationDetail.bin']
    for name, (n, ko) in NEW_PLAYER_ONLY.items():
        b, zz = _rows(base[name], n, ko), _rows(z[name], n, ko)
        add = {k: v for k, v in zz.items() if k not in b and k in players}
        if add:
            b.update(add)
            rep[name] = b''.join(b[k] for k in sorted(b))
        report[name] = len(add)
    have = {struct.unpack_from('<Q', base['PlayerWeekly.bin'], i)[0] for i in range(0, len(base['PlayerWeekly.bin']), 16)}
    weekly = [z['PlayerWeekly.bin'][i:i + 16] for i in range(0, len(z['PlayerWeekly.bin']), 16)]
    weekly = [r for r in weekly if struct.unpack_from('<Q', r, 0)[0] in players and struct.unpack_from('<Q', r, 0)[0] not in have]
    if weekly:
        rep['PlayerWeekly.bin'] = base['PlayerWeekly.bin'] + b''.join(weekly)
    report['PlayerWeekly.bin'] = len(weekly)
    have = {struct.unpack_from('<Q', base['CoachVariationDetail.bin'], i)[0] for i in range(0, len(base['CoachVariationDetail.bin']), 160)}
    cv = [z['CoachVariationDetail.bin'][i:i + 160] for i in range(0, len(z['CoachVariationDetail.bin']), 160)]
    cv = [r for r in cv if struct.unpack_from('<Q', r, 0)[0] not in have]
    if cv:
        rep['CoachVariationDetail.bin'] = base['CoachVariationDetail.bin'] + b''.join(cv)
    report['CoachVariationDetail.bin'] = len(cv)
    conv = base['filenameConvTable.csv']
    before = {l.split(b',')[0] for l in conv.split(b'\r\n')}
    lines = [l for l in z['filenameConvTable.csv'].split(b'\r\n') if l and b',' in l and l.split(b',')[0] not in before]
    if lines:
        rep['filenameConvTable.csv'] = conv + b''.join(l + b'\r\n' for l in lines)
    report['filenameConvTable.csv'] = len(lines)
    if rep:
        replace = {key: wes(rep[key[1]]) for key in files if key[1] in rep}
        out = cpk_like_base.rebuild(base_bytes, replace)
    else:
        out = base_bytes
    _, check = _tables(out)
    for name, raw in rep.items():
        assert check[name] == raw, name
    for name, raw in base.items():
        if name not in rep:
            assert check[name] == raw, name
    source_files = read_cpk(ziru_bytes)[3]
    missing = NEW_UNIFORMS - set(files)
    if not missing <= set(source_files):
        raise ValueError('Ziru CPK thiếu file realUni mới')
    if missing:
        before_files = read_cpk(out)[3]
        out, _ = merge_cpk(out, ziru_bytes, include=missing)
        after_files = read_cpk(out)[3]
        if set(after_files) != set(before_files) | missing:
            raise ValueError('CPK thêm sai danh sách file')
        for key, (_, payload) in before_files.items():
            if after_files[key][1] != payload:
                raise ValueError('CPK đã đổi file cũ: ' + repr(key))
        for key in missing:
            if after_files[key][1] != source_files[key][1]:
                raise ValueError('CPK thêm sai realUni: ' + repr(key))
    report['realUni'] = len(missing)
    return out, report


if __name__ == '__main__':
    import hashlib, json
    a, b, o = sys.argv[1:4]
    out, report = merge(open(a, 'rb').read(), open(b, 'rb').read())
    open(o, 'wb').write(out)
    print(json.dumps(dict(report=report, size=len(out), sha256=hashlib.sha256(out).hexdigest())))
