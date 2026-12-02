"""legend_cards_buffed.json = legend_cards.json stretched by the same rule the runtime applies to every other card
(efootxi_catalogue.power_card: max-level rating FLOOR 60 kept, best original 101 -> 122, linear between).
The bundle switch: legend_cards_buffed.json present -> buff build, removed -> original stats."""
import json, sys
from paths import *
sys.path.insert(0, str(EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools'))
sys.path.insert(0, str(MOD / 'ios' / 'efootxi'))
import native_overall, efootxi_catalogue as cat
src = MOD / 'ios' / 'efootxi' / 'legend_cards.json'; out = MOD / 'ios' / 'efootxi' / 'legend_cards_buffed.json'
cards = json.loads(src.read_text(encoding='utf-8')); res = {}
for cid, card in cards.items():
    c = json.loads(json.dumps(card)); p = cat.power_card(c['payload'], native_overall.rating)
    if p is not None:
        c['payload'] = p
    res[cid] = c
out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
def fin(p):
    return native_overall.rating(p['parameters']) + round(0.24 * max(0, (p.get('level_info') or {}).get('level_limit', 1) - 1))
rows = sorted(((fin(res[k]['payload']), fin(cards[k]['payload']), cards[k]['label']) for k in cards), reverse=True)
print('cards', len(res), 'top', rows[:5], 'bottom', rows[-3:])
