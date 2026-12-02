"""AI opponents get skills like the player's cards (25 Oct): in the BUFF build (legend_cards_buffed.json present in
the bundle) every opponent card is filled up to 10 card skills (the client's display limit) from a position list,
in fixed order (deterministic). The original build keeps the cards' own skills.  Usage: python patch_ai_skills.py <opponent_squad.py>..."""
import sys
OLD = """        wire["parameters"] = params + [0] * (OPPONENT_PARAM_LEN - len(params))
    wire["gameplayer_id"] ="""
NEW = """        wire["parameters"] = params + [0] * (OPPONENT_PARAM_LEN - len(params))
    _fill_ai_skills(wire["parameters"], wire.get("additional_skill_id"))
    wire["gameplayer_id"] ="""
FUNC = '''

# ---------------------------------------------------------------- AI skills (25 Oct)
AI_SKILL_MAX = 10   # the client lists at most 10 card skills (more empties the list)
AI_SKILLS = {       # player_skills ids, best first, per position group
    'GK': (50, 54, 53, 48, 46, 45, 69, 72, 32, 44, 37, 70),
    'DF': (58, 59, 60, 61, 56, 57, 65, 62, 64, 32, 72, 69, 66),
    'MF': (32, 33, 34, 41, 40, 39, 1, 23, 57, 58, 35, 11, 72, 42),
    'FW': (29, 23, 1, 27, 15, 12, 11, 0, 22, 18, 26, 32, 30, 24),
}
_BUFFED = None


def _ai_buffed():
    global _BUFFED
    if _BUFFED is None:
        here = Path(__file__).resolve()
        _BUFFED = any((p / 'legend_cards_buffed.json').is_file() for p in (here.parents[3], here.parents[3] / 'bridge'))
    return _BUFFED


def _fill_ai_skills(params, learned=None):
    if not _ai_buffed() or len(params) < 144 or type(params[0]) is not int:
        return
    import player_skills
    pos = params[0]
    group = 'GK' if pos == 0 else 'DF' if pos in (1, 2, 3) else 'MF' if pos in (4, 5, 6, 7, 8) else 'FW'
    have = player_skills.innate_skill_ids(params)
    taken = set(have) | {int(x) for x in (learned or []) if type(x) is int}
    for sid in AI_SKILLS[group]:
        if len(have) >= AI_SKILL_MAX:
            break
        idx = player_skills.PARAMETER_BY_SKILL.get(sid)
        if idx is None or sid not in player_skills.SELECTABLE_SKILL_IDS or sid in taken or idx >= len(params):
            continue
        params[idx] = 1
        have.add(sid); taken.add(sid)
'''
for path in sys.argv[1:]:
    s = open(path, encoding='utf-8').read()
    if '_fill_ai_skills' in s:
        print('da va roi', path); continue
    assert s.count(OLD) == 1, path
    s = s.replace(OLD, NEW) + FUNC
    if 'from pathlib import Path' not in s and '\nimport pathlib' not in s:
        s = s.replace('\nimport ', '\nfrom pathlib import Path\nimport ', 1)
    open(path, 'w', encoding='utf-8').write(s); print('patched', path)
