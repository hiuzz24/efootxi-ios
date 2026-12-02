"""Exact-card initial gifts, independent of the full GP/training catalogue.

An unclassified card is not proven to be outside the three special families.
Cleanup consumers must preserve ``unknown``; acquisition grants only ``retain``.
No account, card definition, receipt or inventory is changed by this module.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from pending_cards import UNREVIEWED_LEGACY_CARDS

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-inventory-policy.json'
MARKER = 'efootxi_initial_inventory_policy_v1'
BACKUP_REVISION = 'initial-inventory-v1'
POLICY = 'initial-bt-st-epic-messi-v1'
FAMILIES = frozenset(('BIG_TIME', 'SHOW_TIME', 'EPIC'))
MESSI_BASE_ID = 7511
MAX_BYTES = 256 * 1024
NATIVE_RETAIN = {'80': 'EPIC', '81': 'BIG_TIME', '97': 'SHOW_TIME'}
NATIVE_EXCLUDE = {'0': 'STANDARD', '16': 'LEGEND', '32': 'ICONIC',
                  '48': 'POTW', '49': 'POTW', '50': 'POTW', '51': 'POTW',
                  '64': 'PCFP', '96': 'HIGHLIGHT'}
KNOWN_KINDS = frozenset(('Standard', 'Legendary', 'Featured', 'Epic', 'Highlight', 'Trending'))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def revision(document):
    return hashlib.sha256(canonical({k: v for k, v in document.items() if k != 'revision'})
                          .encode('utf-8')).hexdigest()


def _id(value):
    return (isinstance(value, str) and value.isascii() and value.isdecimal()
            and str(int(value)) == value and 0 < int(value) < 2**63)


def validate_data(document):
    if (not isinstance(document, dict) or set(document) != {
            'schema', 'policy', 'messi_base_id', 'card_categories', 'messi_card_ids',
            'unavailable_messi_card_ids', 'native_classes', 'sources', 'revision'}
            or document.get('schema') != 1 or document.get('policy') != POLICY
            or document.get('messi_base_id') != MESSI_BASE_ID
            or document.get('revision') != revision(document)):
        raise ValueError('invalid initial inventory policy/integrity')
    categories = document.get('card_categories')
    if (not isinstance(categories, dict) or not categories or len(categories) > 20000
            or any(not _id(cid) or family not in FAMILIES for cid, family in categories.items())):
        raise ValueError('invalid exact special-family identities')
    for field in ('messi_card_ids', 'unavailable_messi_card_ids'):
        values = document.get(field)
        if (not isinstance(values, list) or len(values) > 1000 or len(set(values)) != len(values)
                or any(not _id(cid) or int(cid) & 0xfffffff != MESSI_BASE_ID for cid in values)):
            raise ValueError('invalid exact Lionel Messi identities')
    if (str(MESSI_BASE_ID) not in document['messi_card_ids']
            or set(document['messi_card_ids']) & set(document['unavailable_messi_card_ids'])):
        raise ValueError('invalid available Messi partition')
    native = document.get('native_classes')
    if (not isinstance(native, dict) or set(native) != {'retain', 'exclude', 'evidence'}
            or native['retain'] != NATIVE_RETAIN or native['exclude'] != NATIVE_EXCLUDE
            or not isinstance(native['evidence'], dict)
            or native['evidence'].get('primary_getter') != '0x3884e24'
            or native['evidence'].get('secondary_getter') != '0x6a483ac'):
        raise ValueError('unreviewed native card classification')
    sources = document.get('sources')
    if (not isinstance(sources, dict) or not sources
            or any(not isinstance(name, str) or not name
                   or not isinstance(value, str) or len(value) != 64
                   or any(ch not in '0123456789abcdef' for ch in value)
                   for name, value in sources.items())):
        raise ValueError('missing initial-inventory source identities')
    return document


@functools.lru_cache(maxsize=1)
def load_data():
    raw = DATA_FILE.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError('initial inventory policy size limit')
    return validate_data(json.loads(raw))


def _registered_messi(cid, definition):
    """Recognize a future version only after the normal registry admits it.

    A live/GP preview, a name match or a bare encoded ID is insufficient. The
    caller supplies the registered base payload and its validated card-policy
    row. Weekly registry imports can therefore admit new Messi versions without
    changing this module or adding an ID to the snapshot list.
    """
    if not isinstance(definition, dict) or definition.get('pending'):
        return False
    facts, payload = definition.get('policy'), definition.get('payload')
    kind = definition.get('card_type') or definition.get('kind')
    if (int(cid) & 0xfffffff != MESSI_BASE_ID or kind not in KNOWN_KINDS
            or not isinstance(facts, (list, tuple)) or len(facts) != 7
            or facts[0] != kind or type(facts[1]) is not int
            or any(type(value) is not int for value in facts[1:])
            or not 1 <= facts[1] <= 1000 or facts[2] not in (0, 1)
            or not 0 <= facts[3] <= 3 or not 0 <= facts[4] <= 3
            or not 0 <= facts[5] <= 35 or not 0 <= facts[6] <= 35
            or not isinstance(payload, dict)):
        return False
    gid, params, level = (payload.get('gameplayer_id'), payload.get('parameters'),
                          payload.get('level_info'))
    return (gid == {'id': int(cid), 'serial': 0}
            and isinstance(params, list) and len(params) == 147
            and all(type(value) is int for value in params)
            and isinstance(level, dict) and level.get('level') == 1
            and level.get('level_limit') == facts[1]
            and (kind != 'Trending' or facts[1] == 1)
            and str(int(cid) >> 40 & 255) in NATIVE_RETAIN.keys() | NATIVE_EXCLUDE.keys())


def decision(card_id, definition=None, *, document=None):
    """Return retain/exclude/unknown using IDs and trusted catalogue kind only.

    ``definition`` may be a managed_cards row projection with ``card_type`` or
    a reviewed catalogue row with ``kind``. A payload's generic ``type=NORMAL``
    is not a card family. Names and arithmetic-derived new card IDs are never
    used to synthesize a card. New Messi versions require a complete registered
    definition and its validated policy facts, beyond this snapshot's exact IDs.
    """
    data = load_data() if document is None else document
    cid = str(card_id) if type(card_id) in (int, str) else ''
    if not _id(cid):
        return {'action': 'unknown', 'reason': 'invalid_card_identity'}
    if cid in UNREVIEWED_LEGACY_CARDS:
        return {'action': 'unknown', 'reason': 'unreviewed_legacy_card_art_and_cap'}
    if cid in data['messi_card_ids']:
        return {'action': 'retain', 'reason': 'exact_lionel_messi_version'}
    if _registered_messi(cid, definition):
        return {'action': 'retain', 'reason': 'registered_lionel_messi_version'}
    family = data['card_categories'].get(cid)
    if family in FAMILIES:
        return {'action': 'retain', 'reason': 'exact_' + family.lower()}
    kind = (definition.get('card_type') or definition.get('kind')) if isinstance(definition, dict) else None
    if kind in KNOWN_KINDS:
        # Real UE4 getters take primary bits44..47 and secondary bits40..43.
        # Primary5 is Epic/BT; primary6 separates ordinary Highlight (0) from
        # Show Time (1). Unknown/future codes never become negative evidence.
        code = str(int(cid) >> 40 & 255)
        native = data['native_classes']
        if code in native['retain']:
            return {'action': 'retain', 'reason': 'native_' + native['retain'][code].lower()}
        if code in native['exclude']:
            return {'action': 'exclude', 'reason': 'native_non_target_' + native['exclude'][code].lower()}
    if kind in ('Standard', 'Trending'):
        return {'action': 'exclude', 'reason': 'verified_non_target_' + kind.lower()}
    return {'action': 'unknown', 'reason': 'special_subtype_not_exactly_verified'}


def eligible(card_id, definition=None, *, document=None):
    return decision(card_id, definition, document=document)['action'] == 'retain'


def pending(conn, document=None):
    data = load_data() if document is None else document
    row = conn.execute('SELECT value FROM meta WHERE key=?', (MARKER,)).fetchone()
    return row is None or row[0] != data['revision']
