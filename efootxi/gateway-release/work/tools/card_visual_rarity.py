"""Project exact reviewed card IDs to the native card renderer's rarity code.

The Player.bin display field is LE64@0x40 bits54..56, not parameter 49
(bits60..62). The r1525 renderer accepts 0..4 and displays code+1 stars;
5..7 select NONE. This module only assigns a response field on a private
wire copy. Stored payloads, rarity buckets, parameters and card types stay
under their existing contracts. Assigning an exact code is idempotent.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-card-visual-rarity.json'
NOVEMBER_FILE = DATA_FILE.with_name('efootxi-diy-nov08-visual-rarity.json')
ENCODING = 'native-display-rarity-zero-based-v1'


def _card_id(value):
    value = str(value)
    return (value if value.isascii() and value.isdecimal()
            and str(int(value)) == value and 0 < int(value) < 2**63 else None)


def _code(value):
    if type(value) is not int or not 0 <= value <= 4:
        raise ValueError('unreviewed native display rarity code')
    return value


def _sha(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in '0123456789abcdef' for c in value))


def validate_data(document):
    if (not isinstance(document, dict) or document.get('schema') != 1
            or document.get('encoding') != ENCODING
            or not isinstance(document.get('cards'), dict)
            or not _sha(document.get('source_formal_cpk_sha256'))
            or not _sha(document.get('source_formal_Player_bin_sha256'))
            or not _sha(document.get('source_formal_selected_sha256'))):
        raise ValueError('invalid card visual rarity source')
    for cid, row in document['cards'].items():
        if not isinstance(cid, str) or _card_id(cid) != cid or not isinstance(row, dict):
            raise ValueError('invalid card visual rarity identity')
        _code(row.get('wire_code'))
        if not _sha(row.get('record_sha256')):
            raise ValueError('missing exact native display rarity record')
    return document


@functools.lru_cache(maxsize=1)
def load_codes():
    raw = DATA_FILE.read_bytes()
    if len(raw) > 64 * 1024:
        raise ValueError('card visual rarity source exceeds limit')
    doc = validate_data(json.loads(raw))
    return {cid: row['wire_code'] for cid, row in doc['cards'].items()}


@functools.lru_cache(maxsize=1)
def _weekly_codes():
    # This catalogue is supplied by the separate reviewed weekly importer.
    try:
        import weekly_card_catalog
    except ModuleNotFoundError as error:
        if error.name != 'weekly_card_catalog':
            raise
        return {}
    result = {}
    for document in weekly_card_catalog.documents():
        for cid, row in weekly_card_catalog.definitions(document).items():
            evidence = row['evidence']
            code = _code(evidence.get('sourceDisplayRarityCode'))
            if (_card_id(cid) != cid or evidence.get('exact_native_record') is not True
                    or not _sha(evidence.get('native_record_sha256'))):
                raise ValueError('missing exact weekly native display rarity source')
            result[cid] = code
    return result


def validate_november(document,pack):
    """Author native display bits, plus the user's exact Fan five-star choice."""
    if (document.get('schema')!='diy-nov08-display-rarity-v1'
            or document.get('encoding')!=ENCODING or not _sha(document.get('audit_sha256'))
            or document.get('pack_revision')!=pack['revision']
            or set(document.get('cards',{}))!=set(pack['cards'])):
        raise ValueError('invalid November display rarity source')
    result={}
    for cid,row in document['cards'].items():
        source=row.get('source',{})
        if (_card_id(cid)!=cid or row.get('wire_code')!=4 or type(row['wire_code'])is not int
                or not _sha(source.get('record_sha256')) or not _sha(source.get('table_sha256'))
                or not _sha(source.get('file_sha256'))):
            raise ValueError('missing exact November native display record')
        if cid=='90033789803313':
            if (source.get('wire_code')!=7 or row.get('authority')!='user_explicit_2026-11-08_5stars'):
                raise ValueError('Fan display repair requires exact user choice')
        elif source.get('wire_code')!=4 or row.get('authority')!='exact_author_native_record':
            raise ValueError('November display rarity disagrees with native source')
        result[cid]=4
    return result


@functools.lru_cache(maxsize=1)
def _november_codes():
    try:
        import diy_nov08
    except ModuleNotFoundError as error:
        if error.name!='diy_nov08':raise
        return {}
    pack=diy_nov08.load_data()
    if pack is None:return {}
    raw=NOVEMBER_FILE.read_bytes()
    if len(raw)>64*1024:raise ValueError('November display source exceeds limit')
    return validate_november(json.loads(raw),pack)


def apply_wire(player):
    """Assign the exact display code without decrementing or editing a save."""
    if not isinstance(player, dict) or 'default_rarity' not in player:
        return player
    ident = player.get('gameplayer_id')
    if not isinstance(ident, dict):
        return player
    cid = _card_id(ident.get('id'))
    codes = load_codes()
    code = codes.get(cid)
    for incoming in (_weekly_codes().get(cid),_november_codes().get(cid)):
        if incoming is None:continue
        if code is not None and incoming != code:
            raise ValueError('conflicting native display rarity sources: ' + cid)
        code = incoming
    if code is not None:
        player['default_rarity'] = code
    return player
