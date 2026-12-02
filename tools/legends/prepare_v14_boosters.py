"""Prepare and audit a minimal booster update without rewriting other assets."""
import hashlib
import json
import struct
import zipfile
import zlib
from pathlib import Path
from paths import EF, MOD
from merge_cpk import read_cpk
from wes import unpack_wesys
from cpk_like_base import rebuild
import player_codec
from v14_boosters import initial_for, V14_IDS

REVIEW = EF / 'review/booster-v14-20261025'
OUT = REVIEW / 'prepared'
OUT.mkdir(exist_ok=True)
with zipfile.ZipFile(EF / 'out/Efootxi-China-Final.ipa') as z:
    catalog = json.loads(z.read('Payload/PESmobile.app/efootxi/gateway-release/outputs/reference/efootxi-booster-catalog.json'))['boosters']

cards_by_name = {}
assignments = []
positions = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
for name in ('legend_cards.json', 'legend_cards_buffed.json'):
    original = json.loads((REVIEW / name).read_bytes())
    cards = json.loads(json.dumps(original))
    for cid in sorted(V14_IDS, key=int):
        payload = cards[cid]['payload']
        initial = initial_for(cid, payload['parameters'][0])
        entry = catalog[str(initial[0])]
        assert initial[0] < 256 and entry['category'] == 0 and entry['strength'] == 2
        assert sum(bool(x) for x in entry['attributes']) == 4
        assert payload['initial_booster_id_list'] == [0, 0, 0]
        assert payload['parameters'][144:147] == [0, 0, 0]
        payload['initial_booster_id_list'] = initial
        payload['parameters'][144:147] = initial
        # Check that no stats, skills, clubs or progression facts were changed.
        check = json.loads(json.dumps(payload))
        check['initial_booster_id_list'] = [0, 0, 0]
        check['parameters'][144:147] = [0, 0, 0]
        assert check == original[cid]['payload'], cid
        if name == 'legend_cards.json':
            assignments.append(dict(id=cid, label=cards[cid]['label'],
                                    position=positions[payload['parameters'][0]],
                                    initial_booster_id_list=initial, strength=2,
                                    native_type=entry['type']))
    assert all(cards[cid] == original[cid] for cid in cards if cid not in V14_IDS)
    cards_by_name[name] = cards
    (OUT / name).write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding='utf-8')

def wes(raw):
    compressed = zlib.compress(raw, 9)
    payload = bytearray(compressed)
    x, y, z = 0xed5b2960, 0x4a523b4e, 0xf3a31bad
    w = (len(compressed) | len(raw) << 16) & 0xffffffff
    for pos in range(0, len(compressed) // 4 * 4, 4):
        t = (x ^ x << 11) & 0xffffffff
        x, y, z = y, z, w
        w = (w ^ w >> 19 ^ t ^ t >> 8) & 0xffffffff
        struct.pack_into('<I', payload, pos, struct.unpack_from('<I', payload, pos)[0] ^ w)
    result = b'\xff\x22\x83WESYS' + struct.pack('<II', len(compressed), len(raw)) + payload
    assert unpack_wesys(result) == raw
    return result

old_cpk = (REVIEW / 'dt870_mobile_ios.cpk').read_bytes()
files = read_cpk(old_cpk)[3]
key = next(key for key in files if key[1] == 'Player.bin')
raw = unpack_wesys(files[key][1])
patched = bytearray(raw)
changed = set()
mask = (255 << 308) | (511 << 288)
for offset in range(0, len(raw), 400):
    row = raw[offset:offset + 400]
    cid = str(struct.unpack_from('<Q', row, 8)[0])
    if cid not in V14_IDS:
        continue
    initial = cards_by_name['legend_cards.json'][cid]['payload']['initial_booster_id_list']
    row2 = player_codec.set_stat(row, 144, initial[0])
    row2 = player_codec.set_stat(row2, 145, initial[1])
    assert player_codec.decode(row2)[144:147] == initial
    assert (int.from_bytes(row, 'little') ^ int.from_bytes(row2, 'little')) & ~mask == 0
    patched[offset:offset + 400] = row2
    changed.add(cid)
assert changed == V14_IDS
new_cpk = rebuild(old_cpk, {key: wes(bytes(patched))})
after = read_cpk(new_cpk)[3]
assert list(files) == list(after)
for k in files:
    if k == key:
        assert unpack_wesys(after[k][1]) == patched
    else:
        assert after[k][1] == files[k][1], k
(OUT / 'dt870_mobile_ios.cpk').write_bytes(new_cpk)
manifest = json.loads((REVIEW / 'native-manifest.json').read_bytes())
record = next(r for r in manifest if r['name'] == 'dt870_mobile_ios.cpk')
record.update(size=len(new_cpk), sha256=hashlib.sha256(new_cpk).hexdigest())
(OUT / 'native-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
(OUT / 'booster-assignments.json').write_text(json.dumps(assignments, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(dict(prepared=str(OUT), cards=len(changed), native_strength=2,
                      changed_cpk_tables=['Player.bin'], cpk_bytes=len(new_cpk),
                      cpk_sha256=record['sha256']), indent=2))
