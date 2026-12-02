"""One-time import of the 9 V16 legends-v10 cards (adds only, never replaces).

Sources: D:\\Telegram\\v16-pack\\dt870_mobile_and.cpk (73efootball V16, legends-v10).
Writes:  sources/legend_rows.json   + Player/Appearance/VariationDetail rows of the new ids
         sources/legend_conv.json   card-art aliases of the new ids (V16's own lines)
         legend_cards.json          + one card definition per new id (parameters refreshed by build_payloads.py)
Cards that already exist (R9, Zidane, our CR7/Pogba/Henry) are left untouched. Safe to run again.
"""
import json, struct, sys, os
from paths import *
from merge_cpk import read_cpk
from wes import unpack_wesys

V16 = Path(os.environ.get('EFX_V16', TG / 'v16-pack' / 'dt870_mobile_and.cpk'))
HERE = Path(__file__).parent
# V16 id -> id used here. The game loads the 3D face SK_<id & 0xFFFFFFF>_Face, so each card gets an id whose low
# part is a face that exists (V16's own 56322..56326 faces, or the player's base face); V16's 99013xx ids have none.
# Wu Lei has no real face anywhere and keeps his id.
REMAP = {88046312750111: 89136409140225,   # Henry      -> face 56321 (pc9295)
         89136418985302: 89136409140226,   # CR7 A      -> face 56322 (pc9297, Man Utd)
         89136418985303: 89136409140227,   # CR7 B      -> face 56323 (pc9297, Real Madrid)
         89136418985304: 89136409140229,   # Pogba      -> face 56325 (pc9297)
         89136418985305: 89136409140230,   # Robben     -> face 56326 (pc9297)
         89136418985306: 89136409123906,   # Lewandowski-> base face 40002
         89136418985307: 580542676376992,  # Neymar     -> SK_40352lg00v0002_Face (white hair, PSG 19-20)
         89136418985308: 89136409091233,   # Ramos      -> base face 7329
         89136418985309: 89136418985309}   # Wu Lei     (no face exists)
# The face variant is part of the id too: bits 40-47 class (0x10 lg00, 0x50 ep00, 0x51 ep01), bits 28-39 the
# variation, low 28 bits the face -> SK_<face><class>v<variation>_Face, falling back to SK_<face>_Face.
# Bits 48+ do not change the name (base PSG 19-20 Neymar is 0x110002...), so 0x210002_0009da0 is a new id.
EARLIER = {89136409124256: 580542676376992}   # Neymar, first move (0x5111b...: no variant -> black-haired base face)
NEW = {  # V16 id: (kind, league, label, template id)
    88046312750111: ('Legendary', 113, 'Henry Epic (V16)', '88046292753409'),
    89136418985302: ('Epic', 119, 'C. Ronaldo Big Time (V16 A)', '89136409088426'),
    89136418985303: ('Epic', 119, 'C. Ronaldo Big Time (V16 B)', '89136409088426'),
    89136418985304: ('Epic', 119, 'Paul Pogba Big Time (V16)', '89136409128927'),
    89136418985305: ('Epic', 119, 'Arjen Robben Big Time', '89136409121480'),
    89136418985306: ('Epic', 119, 'Robert Lewandowski Big Time', '89136409121480'),
    89136418985307: ('Epic', 119, 'Neymar Jr Big Time', '89136409121480'),
    89136418985308: ('Epic', 119, 'Sergio Ramos Big Time', '89136409121480'),
    89136418985309: ('Epic', 119, 'Wu Lei Big Time', '89136409121480'),
}
def rekey(row, at, new):
    return row[:at] + struct.pack('<Q', new) + row[at + 8:]

F = read_cpk(V16.read_bytes())[3]
def table(name):
    for (d, f), (row, p) in F.items():
        if f == name: return unpack_wesys(p) if p[3:8] == b'WESYS' else p
def rows(raw, n, ko): return {struct.unpack_from('<Q', raw, i + ko)[0]: raw[i:i + n] for i in range(0, len(raw), n)}
P = rows(table('Player.bin'), 400, 8); A = rows(table('PlayerAppearance.bin'), 64, 0)
VD = rows(table('PlayerVariationDetail.bin'), 168, 0)
conv = [l.decode() for l in table('filenameConvTable.csv').split(b'\r\n') if l]

rows_path = HERE / 'sources' / 'legend_rows.json'
R = json.loads(rows_path.read_text())
added_rows = []
for cid in NEW:
    assert cid in P and cid in A and cid in VD, hex(cid)
    to = REMAP[cid]
    for t in ('Player', 'Appearance', 'VariationDetail'):
        if to != cid: R[t].pop(str(cid), None)            # earlier import under the V16 id
        for e, n in EARLIER.items():
            if n == to: R[t].pop(str(e), None)
    if str(to) in R['Player']:
        continue
    R['Player'][str(to)] = rekey(P[cid], 8, to).hex(); R['Appearance'][str(to)] = rekey(A[cid], 0, to).hex()
    R['VariationDetail'][str(to)] = rekey(VD[cid], 0, to).hex()
    added_rows.append(to)
R['note'] = ('Rows of the legend cards (sources: Gemini BT rows = base R9/Zidane, Android legends-v10 V14; '
             '9 cards from 73efootball V16 legends-v10). Abilities are rewritten by legend_profiles.py on every build.')
rows_path.write_text(json.dumps(R, indent=1))

conv_path = HERE / 'sources' / 'legend_conv.json'
C = json.loads(conv_path.read_text()) if conv_path.exists() else []
# no aliases: every imported card has its own Variation2022 art in pc9297 (an alias would hide it)
conv_path.write_text(json.dumps(C, indent=1))

cards_path = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
cards = json.loads(cards_path.read_text(encoding='utf-8'))
added_cards = []
for cid, (kind, league, label, tpl) in NEW.items():
    to = REMAP[cid]
    for e, n in EARLIER.items():
        if n == to and str(e) in cards:
            card = cards.pop(str(e)); card['payload']['gameplayer_id'] = {'id': to, 'serial': 0}
            cards[str(to)] = card
    if to != cid and str(cid) in cards:
        card = cards.pop(str(cid)); card['payload']['gameplayer_id'] = {'id': to, 'serial': 0}
        cards[str(to)] = card; added_cards.append(to); continue
    if str(to) in cards:
        continue
    card = json.loads(json.dumps(cards[tpl]))
    p = card['payload']; card['kind'] = kind; card['label'] = label
    p['gameplayer_id'] = {'id': to, 'serial': 0}; p['_league_id'] = league
    p['_nation_id'] = (int.from_bytes(P[cid], 'little') >> 329) & 511
    cards[str(to)] = card; added_cards.append(to)
cards_path.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps({'rows_added': len(added_rows), 'conv_lines': len(C), 'cards_added': len(added_cards),
                  'cards_total': len(cards)}))
