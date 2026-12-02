"""Reviewed native +2 booster choices for the v1.4 cards, by main position.

IDs are present in the shipped iOS PlayerBooster catalog (category 0,
strength 2, four nonzero attributes). These choices follow boosters already
used by official cards at these positions in the imported card library.
136 is the engine's empty crafting slot, not an additional stat booster.
"""
import json
from pathlib import Path

BY_POSITION = {
    0: 22,   # GK
    1: 71,   # CB
    2: 20,   # LB
    3: 19,   # RB
    4: 19,   # DMF
    5: 15,   # CMF
    6: 16,   # LMF
    7: 16,   # RMF
    8: 17,   # AMF
    9: 16,   # LWF
    10: 16,  # RWF
    11: 17,  # SS
    12: 12,  # CF
}
V14_IDS = frozenset(json.loads((Path(__file__).parent / 'sources/v14_rows.json').read_bytes())['Player'])


def initial_for(card_id, position):
    if str(card_id) not in V14_IDS:
        return None
    return [BY_POSITION[position], 136, 0]
