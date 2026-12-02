"""Versioned projection for native per-card motion and COM traits.

Reviewed DIY bindings project all 17 verified action and COM fields. The
original policy only fills zero fields with the exact native value for the
same full card id. Nonzero values (manual edits, trained or special variants)
are never overwritten. Slots 49/50, 59/60, 61/62, skills, boosters, training
and identity are outside this policy.

Source: audit/rootcause/all-native-motion-cards.csv (51-58, all 46,686
Player.bin records, 35,975 with nonzero motion) and
audit/rootcause/com-native-all.json (63-69, constructor 0x82aa124 over the same
records, 26,105 with nonzero COM). Both are derived from the exact Player.bin of
the delivered 1.4.1/r1428 APK.

DIY/new cards may set `motion_template_card_id`, or use the policy `templates`
map, to reuse a real player's native profile without changing identity or name.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

import diy_behaviors
from official_player_defaults import VERIFIED_INITIAL

POLICY_FILE = Path(__file__).resolve().with_name('motion-policy.json')
MOTION_SLOTS = tuple(range(51, 59))
COM_SLOTS = tuple(range(63, 70))


@functools.lru_cache(maxsize=1)
def policy() -> dict:
    document = json.loads(POLICY_FILE.read_text(encoding='utf-8'))
    if (not isinstance(document, dict) or document.get('schema') != 1
            or not isinstance(document.get('cards'), dict)):
        raise ValueError('invalid motion policy')
    for card_id, entry in document['cards'].items():
        if not str(card_id).isdigit():
            raise ValueError('invalid motion card id: %r' % (card_id,))
        if 'm' in entry and (not isinstance(entry['m'], list) or len(entry['m']) != 8):
            raise ValueError('invalid motion entry: %r' % (card_id,))
        if 'c' in entry and (not isinstance(entry['c'], list) or len(entry['c']) != 7):
            raise ValueError('invalid COM entry: %r' % (card_id,))
    return document


def card_id(player: dict) -> str:
    gameplayer = player.get('gameplayer_id')
    if not isinstance(gameplayer, dict):
        return ''
    value = gameplayer.get('id')
    return str(value) if value is not None else ''


def entry_for(player: dict):
    """Resolve the native entry: explicit template, DIY template, then own card."""
    document = policy()
    cards = document['cards']
    templates = document.get('templates') or {}
    candidates = []
    explicit = player.get('motion_template_card_id')
    if explicit is not None:
        candidates.append(str(explicit))
    cid = card_id(player)
    if cid in templates:
        candidates.append(str(templates[cid]))
    candidates.append(cid)
    for candidate in candidates:
        entry = cards.get(candidate)
        if entry:
            return entry
    return None


def apply(player: dict, parameters: list) -> list:
    """Return a projected copy; callers must pass an already-normalized 147 list."""
    if not isinstance(parameters, list) or len(parameters) != 147:
        return parameters
    gameplayer = player.get('gameplayer_id')
    identity = gameplayer.get('id') if isinstance(gameplayer, dict) else None
    if type(identity) is int and identity in diy_behaviors.records():
        return diy_behaviors.apply(identity, parameters)
    if player.get(VERIFIED_INITIAL):
        return parameters
    entry = entry_for(player)
    if not entry:
        return parameters
    result = list(parameters)
    for offset, slot in enumerate(MOTION_SLOTS):
        native = entry.get('m', [0] * 8)[offset]
        if native and result[slot] == 0:
            result[slot] = native
    for offset, slot in enumerate(COM_SLOTS):
        native = entry.get('c', [0] * 7)[offset]
        if native and result[slot] == 0:
            result[slot] = native
    return result
