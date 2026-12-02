"""Resolve reviewed official identities and action fields for exact DIY cards."""
from functools import lru_cache
import json
from pathlib import Path
import re

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-diy-behaviors.json'
PERSON_MASK = (1 << 18) - 1


def _card_id(value):
    if (not isinstance(value, str) or not re.fullmatch('[1-9][0-9]{0,18}', value)
            or int(value) >= 2**63):
        raise ValueError('Invalid DIY behavior card identity')
    return int(value)


def _slots(row, name, size):
    values = row.get(name)
    if (not isinstance(values, list) or len(values) != size
            or any(type(value) is not int or not 0 <= value <= 255 for value in values)):
        raise ValueError('Invalid DIY behavior slots: ' + name)
    return tuple(values)


@lru_cache(maxsize=1)
def records():
    if not DATA_FILE.is_file():
        return {}
    data = json.loads(DATA_FILE.read_text(encoding='utf-8'))
    if (not isinstance(data, dict) or data.get('schema') != 1
            or not re.fullmatch('[0-9a-f]{64}', str(data.get('official_cpk_sha256')))
            or not isinstance(data.get('cards'), dict)):
        raise ValueError('Invalid DIY behavior registry')
    result = {}
    for cid, row in data['cards'].items():
        card = _card_id(cid)
        if not isinstance(row, dict):
            raise ValueError('Invalid DIY behavior row: ' + cid)
        source = _card_id(row.get('official_card_id'))
        person = source & PERSON_MASK
        if not person or card == source or row.get('canonical_person_id') != person:
            raise ValueError('Invalid DIY behavior source: ' + cid)
        result[card] = person, _slots(row, 'motion_51_60', 10), _slots(row, 'com_63_69', 7)
    return result


def apply(card, parameters):
    row = records().get(card)
    if row is None or not isinstance(parameters, list) or len(parameters) != 147:
        return parameters
    _, motions, com = row
    if tuple(parameters[51:61]) == motions and tuple(parameters[63:70]) == com:
        return parameters
    result = parameters.copy()
    result[51:61] = motions
    result[63:70] = com
    return result
