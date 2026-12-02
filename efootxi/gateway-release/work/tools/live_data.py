"""Optional weekly live-data overlay.

The weekly GitHub resource pack may install ``Download/live-data.json``.  The
embedded gateway reads that file next to ``embedded-gateway`` first, then the
small baseline shipped in ``outputs/reference/live-data.json``.  It deliberately
does not write saves or invent cards: every card payload is validated and only
ids absent from the local registry are exposed.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / 'outputs/reference/live-data.json'
# embedded-gateway/work/tools -> embedded-gateway -> filesDir
EXTERNAL = Path(__file__).resolve().parents[3] / 'Download' / 'live-data.json'
_CACHE: dict[str, Any] | None = None
_CACHE_KEY: tuple[str, int] | None = None


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('schema') != 1:
        return None
    cards = data.get('cards')
    if not isinstance(cards, dict):
        return None
    for card_id, payload in cards.items():
        if not str(card_id).isdigit() or not isinstance(payload, dict):
            return None
        gid = payload.get('gameplayer_id')
        if not isinstance(gid, dict) or str(gid.get('id')) != str(card_id):
            return None
    # Official weekly data has no authority to replace project-owned identities,
    # their innate skills or their fixed condition. Keep DIY imports separate.
    import diy_cards
    import selected_weekly
    for field in ('cards', 'skill_repairs', 'forms'):
        mapping = data.get(field) or {}
        if isinstance(mapping, dict) and any(diy_cards.is_reserved_id(cid) or selected_weekly.is_reserved_id(cid) for cid in mapping):
            logging.getLogger(__name__).error('Weekly data rejected: reviewed reserved identity in %s', field)
            return None
    return data


def load() -> dict[str, Any]:
    global _CACHE, _CACHE_KEY
    # Stat first, then parse: login asks for this per owned player, so the
    # cache must short-circuit before any JSON decode.
    key = []
    for path in (EXTERNAL, BASELINE):
        try:
            key.append((str(path), path.stat().st_mtime_ns, path.stat().st_size))
        except OSError:
            key.append((str(path), None, None))
    key = tuple(key)
    if _CACHE is not None and _CACHE_KEY == key:
        return _CACHE
    best = None
    for path in (EXTERNAL, BASELINE):
        if not path.is_file():
            continue
        data = _read(path)
        if data is None:
            continue
        if best is None or int(data.get('revision') or 0) > int(best.get('revision') or 0):
            best = data
    if best is None:
        best = {'schema': 1, 'revision': 0, 'cards': {}, 'skill_repairs': {}, 'forms': {}}
    _CACHE, _CACHE_KEY = best, key
    return best


def cards() -> dict[str, dict]:
    value = load().get('cards')
    return value if isinstance(value, dict) else {}


def revision() -> int:
    value = load().get('revision')
    return value if type(value) is int and value >= 0 else 0


def new_cards(existing_ids) -> list[dict]:
    known = {str(value) for value in existing_ids}
    result = []
    for card_id, payload in sorted(cards().items(), key=lambda item: int(item[0])):
        if card_id not in known:
            result.append(json.loads(json.dumps(payload, ensure_ascii=False)))
    return result


def weekly_condition(card_id) -> int | None:
    """Read a weekly A-E grade; it is not player parameter 41 (stability)."""
    forms = load().get('forms') or {}
    value = forms.get(str(card_id)) if isinstance(forms, dict) else None
    return value if type(value) is int and 0 <= value <= 4 else None


def apply_repairs(player: dict) -> dict:
    """Apply weekly skill repairs to an owned card copy.

    Only explicit, validated card-id entries are changed.  Existing nonzero
    parameters, learned skills and booster slots are preserved.
    """
    from official_player_defaults import VERIFIED_INITIAL
    if player.get(VERIFIED_INITIAL):
        return player
    gid = player.get('gameplayer_id') or {}
    card_id = str(gid.get('id')) if isinstance(gid, dict) else ''
    data = load()
    repairs = data.get('skill_repairs') or {}
    names = repairs.get(card_id) if isinstance(repairs, dict) else None
    if isinstance(names, list) and isinstance(player.get('parameters'), list):
        params = player['parameters']
        for name in names:
            index = _SKILL_FLAGS.get(str(name))
            if index is not None and 0 <= index < len(params) and params[index] == 0:
                params[index] = 1
        skills = player.get('_skills')
        if not isinstance(skills, list):
            player['_skills'] = list(dict.fromkeys(str(x) for x in names if isinstance(x, str)))
        else:
            for name in names:
                if isinstance(name, str) and name not in skills:
                    skills.append(name)
    # A-E live condition is read from PlayerWeekly by the native getter, while
    # parameters[41] is its independent two-bit stability. Never put a weekly
    # grade into this slot. Persistent user rules live in live_condition_policy.
    return player


# Kept local to avoid a dependency cycle with player_skills during early boot.
_SKILL_FLAGS = {
    'physicalTackle': 125, 'slidingTackle': 113,
    'interception': 106, 'blocker': 111, 'manMarking': 92,
    'headingSkill': 76, 'aerialForte': 112,
}
