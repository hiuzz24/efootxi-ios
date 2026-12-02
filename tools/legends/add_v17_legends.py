"""One-time import of the 6 new 73efootball V17 legends-v10 cards (adds only, never replaces).

Source: legends-v10 dt870_mobile_and.cpk from 73efootball-V17.apk (V17 ids 89136418985310..315,
card art ui/Data/Thumbnail/Player/9500014..9500019 in its pc3700).
Each card gets an id whose name resolves to a 3D face that exists in this build:
  KDB / Van Dijk / Modric / Di Maria: class 0x51 var 0x11b + base id -> SK_<base>ep01v0283_Face is missing,
    the game falls back to the base face SK_<base>_Face (same rule as Lewandowski V16).
  Maradona: 0x2_513e4_0020def -> SK_134639ep01v0996_Face (bits 48+ do not change the name; 0x513e40020def is
    already our v1.4.0 Maradona Big Time).
  Materazzi: 0x2_50101_000f884 -> SK_63620ep00v0257_Face (0x50101000f884 is the V17 Legendary card).
Writes sources/legend_rows.json, sources/v17_cards.json (ids, labels, art), legend_cards.json. Safe to run again.
Usage: python add_v17_legends.py <path to V17 legends-v10 dt870_mobile_and.cpk>"""
import json, struct, sys, os
from paths import *
from merge_cpk import read_cpk
from wes import unpack_wesys

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get('EFX_V17_DT870', TG / 'v17-pack' / 'dt870_mobile_and.cpk'))
HERE = Path(__file__).parent
NEW = {  # V17 id: (new id, label, art, club, national team)
    89136418985310: (0x5111b000ad5b, 'Kevin De Bruyne Big Time (V17)', '9500014', 173, 0),   # Man City art
    89136418985311: (0x5111b000af28, 'Virgil van Dijk Big Time (V17)', '9500015', 103, 0),   # Liverpool art
    89136418985312: (0x5111b0008532, 'Luka Modric Big Time (V17)', '9500016', 0, 24),         # Croatia art
    89136418985313: (0x5111b00090f2, 'Angel Di Maria Big Time (V17)', '9500017', 0, 50),      # Argentina art
    89136418985314: (0x2513e40020def, 'Diego Maradona Big Time (V17)', '9500018', 0, 50),     # Argentina art
    89136418985315: (0x250101000f884, 'Marco Materazzi Big Time (V17)', '9500019', 119, 0),   # Inter art
}
TEMPLATE = '89136409121480'   # R9 Big Time definition (kind Epic, league 119)
assert (0x5111b000ad5b & 0xFFFFFFF) == 44379 and (0x5111b000af28 & 0xFFFFFFF) == 44840
assert (0x5111b0008532 & 0xFFFFFFF) == 34098 and (0x5111b00090f2 & 0xFFFFFFF) == 37106
assert (0x2513e40020def & 0xFFFFFFF) == 134639 and (0x250101000f884 & 0xFFFFFFF) == 63620

def rekey(row, at, new): return row[:at] + struct.pack('<Q', new) + row[at + 8:]
F = read_cpk(SRC.read_bytes())[3]
def table(name):
    for (d, f), (row, p) in F.items():
        if f == name: return unpack_wesys(p) if p[3:8] == b'WESYS' else p
def rows(raw, n, ko): return {struct.unpack_from('<Q', raw, i + ko)[0]: raw[i:i + n] for i in range(0, len(raw), n)}
P = rows(table('Player.bin'), 400, 8); A = rows(table('PlayerAppearance.bin'), 64, 0)
VD = rows(table('PlayerVariationDetail.bin'), 168, 0)
base = read_cpk(BASE_DT870.read_bytes())[3]
def btable(name):
    for (d, f), (row, p) in base.items():
        if f == name: return unpack_wesys(p) if p[3:8] == b'WESYS' else p
BP = rows(btable('Player.bin'), 400, 8)

rows_path = HERE / 'sources' / 'legend_rows.json'; R = json.loads(rows_path.read_text())
added_rows = []
for cid, (to, label, art, club, nat) in NEW.items():
    assert cid in P and cid in A and cid in VD, hex(cid)
    assert to not in BP, ('id already in the game table', hex(to))
    if str(to) in R['Player']: continue
    R['Player'][str(to)] = rekey(P[cid], 8, to).hex(); R['Appearance'][str(to)] = rekey(A[cid], 0, to).hex()
    R['VariationDetail'][str(to)] = rekey(VD[cid], 0, to).hex(); added_rows.append(to)
R['note'] = R.get('note', '') + ' | +6 cards from 73efootball V17 legends-v10 (add_v17_legends.py).'
rows_path.write_text(json.dumps(R, indent=1))

meta = {str(to): dict(v17_id=cid, label=label, art=art, club=club, national=nat) for cid, (to, label, art, club, nat) in NEW.items()}
(HERE / 'sources' / 'v17_cards.json').write_text(json.dumps(meta, indent=1))

cards_path = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
cards = json.loads(cards_path.read_text(encoding='utf-8'))
added = []
for cid, (to, label, art, club, nat) in NEW.items():
    if str(to) in cards: continue
    card = json.loads(json.dumps(cards[TEMPLATE])); p = card['payload']
    card['kind'] = 'Legendary' if (to >> 40) & 0xff == 0x50 else 'Epic'; card['label'] = label
    p['gameplayer_id'] = {'id': to, 'serial': 0}; p['_league_id'] = 119
    p['_nation_id'] = (int.from_bytes(P[cid], 'little') >> 329) & 511
    p['initial_base_team_id'] = club; p['initial_base_national_team_id'] = nat
    cards[str(to)] = card; added.append(to)
cards_path.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps({'rows_added': len(added_rows), 'cards_added': len(added), 'cards_total': len(cards)}))
