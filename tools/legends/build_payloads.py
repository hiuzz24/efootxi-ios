"""Refresh legend_cards.json parameters from the built dt870 Player rows (template fields kept)."""
import json, struct, os
from paths import *
from merge_cpk import read_cpk
from wes import unpack_wesys
import player_codec as pc
from legend_teams import TEAMS, NATIONS
_diy = SOURCES / 'diy_built.json'
DIY = {int(v['id']) for v in json.loads(_diy.read_text(encoding='utf-8'))['cards'].values()} if _diy.exists() else set()
from v14_boosters import initial_for
SRCJ = MOD / 'ios' / 'efootxi' / 'legend_cards.json'
cards = json.loads(SRCJ.read_text(encoding='utf-8'))
F = read_cpk((LX / 'dt870_mobile_ios.cpk').read_bytes())[3]
raw = unpack_wesys(F[('common/etc/pesdb', 'Player.bin')][1])
P = {struct.unpack_from('<Q', raw, i + 8)[0]: raw[i:i + 400] for i in range(0, len(raw), 400)}
for cid, card in cards.items():
    if int(cid) not in P:
        continue
    a = pc.decode(P[int(cid)]); p = card['payload']
    initial = initial_for(cid, a[0])
    if initial is not None:
        p['initial_booster_id_list'] = initial
    a[144:146] = p.get('initial_booster_id_list', [0, 0, 0])[:2]
    p['parameters'] = a; p['play_style'] = a[61:63]
    p['_overall'] = pc.native_overall.rating(a)
    p['initial_base_team_id'] = TEAMS.get(int(cid), p.get('initial_base_team_id', 0))
    p['initial_base_national_team_id'] = NATIONS.get(int(cid), p.get('initial_base_national_team_id', 0) if int(cid) in DIY else 0)
    p['_skills'] = sorted(pc.SKILLS[i] for i in range(65, 136) if a[i] and pc.SKILLS.get(i))
    print(cid, card['label'], 'base overall', p['_overall'])
out = os.environ.get('EFX_CARDS_OUT', str(SRCJ))
open(out, 'w', encoding='utf-8').write(json.dumps(cards, ensure_ascii=False, indent=1))
