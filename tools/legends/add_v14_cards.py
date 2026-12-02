"""Add the 76 cards from v1.4.0 into legend_cards.json (idempotent)."""
import json, struct, os
from paths import *
from v14_boosters import initial_for
from player_codec import decode

HERE = Path(__file__).parent
V14_ROWS_PATH = HERE / 'sources' / 'v14_rows.json'
cards_path = MOD / 'ios' / 'efootxi' / 'legend_cards.json'

cards = json.loads(cards_path.read_text(encoding='utf-8'))
v14_rows = json.loads(V14_ROWS_PATH.read_text())

DIY_11 = {
    89064468641700: (119, 'Big Time Ronaldo 1997/98'),
    89138019701162: (109, 'Big Time Cristiano Ronaldo 3 Apr 2018'),
    89138019736642: (127, 'Big Time Lewandowski 22 Sep 2015'),
    89138019956641: (109, 'Big Time Zidane 15 May 2002'),
    89138019956642: (101, 'Big Time Henry 21 Feb 2006'),
    89138019956741: (0,   'Big Time Yashin 23 Oct 1963'),
    89138019956841: (108, 'Big Time Messi 1 May 2019'),
    89138019957041: (109, 'Big Time Di Stefano 18 March 1959'),
    89327535389177: (1247,'Big Time Internacional 14 Dec 1975'),
    89327803698671: (327, 'Big Time Maradona 22 Jun 1986'),
    90133915245911: (108, 'Big Time Messi 27 Apr 2011')
}

# Template to clone
template = cards['89136409121480']

records_path = MOD / 'ziru-extra' / 'responses' / 'ZIRU_PLAYER_RECORDS.json'
base_records = {}
if records_path.exists():
    records = json.loads(records_path.read_text(encoding='utf-8'))
    for rid, data in records.items():
        gp = data.get('gameplayer') or {}
        base_records[int(rid)] = gp
        low28 = int(rid) & 0xfffffff
        base_records[low28] = gp

added = []
for sid, rhex in v14_rows['Player'].items():
    cid = int(sid)
    if sid in cards:
        continue
    row = bytes.fromhex(rhex)
    nation = (int.from_bytes(row, 'little') >> 329) & 511
    low28 = cid & 0xfffffff
    match = base_records.get(cid) or base_records.get(low28)
    
    if cid in DIY_11:
        team, label = DIY_11[cid]
        kind = 'Epic'
    else:
        team = match.get('initial_base_team_id', 0) if match else 0
        label = f'Special Player {low28}'
        kind = 'Highlight'
    
    card = json.loads(json.dumps(template))
    p = card['payload']
    card['kind'] = kind
    card['label'] = label
    p['gameplayer_id'] = {'id': cid, 'serial': 0}
    p['_nation_id'] = nation
    p['initial_base_team_id'] = team
    p['initial_base_national_team_id'] = 0
    p['initial_booster_id_list'] = initial_for(cid, decode(row)[0])
    cards[str(cid)] = card
    added.append(cid)

cards_path.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding='utf-8')
print(f'Added {len(added)} cards to legend_cards.json. Total cards: {len(cards)}')
