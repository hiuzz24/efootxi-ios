"""Exact-card balance adjustments reviewed for the 1.6 feedback build."""

from __future__ import annotations

CHANGES = {
    '88932666699424': {33: (2, 3), 45: (2, 3)},  # Argentina 2022 Álvarez
    '89037893318839': {20: (85, 84)},  # Kane
    '89038161711530': {14: (82, 81), 20: (83, 82), 23: (81, 80)},  # Portugal commemorative Ronaldo
}


def definition(document):
    """Apply the release changes after validating the original author document."""
    if document is None:
        return None
    from diy_cards import revision

    cards = dict(document['cards'])
    for card_id in cards.keys() & CHANGES.keys():
        row = cards[card_id]
        params = list(row['payload']['parameters'])
        policy = list(row['policy'])
        for index, (before, after) in CHANGES[card_id].items():
            if params[index] != before:
                raise ValueError('unexpected balance source value: ' + card_id)
            params[index] = after
            if index in (33, 45):
                policy[3 if index == 33 else 4] = after
        cards[card_id] = dict(row, payload=dict(row['payload'], parameters=params), policy=policy)
    updated = dict(document, cards=cards)
    updated['revision'] = revision(updated)
    return updated


def rebase_owned(player, card_id):
    """Keep the earned ability deltas and preserve explicit per-copy edits."""
    params = player.get('parameters')
    base = player.get('_careerplan_base_parameters')
    if not isinstance(params, list) or len(params) != 147:
        return False
    if not isinstance(base, list) or len(base) != 147:
        if (player.get('level_info') or {}).get('level') != 1:
            return False
        base = None
    fields = (player.get('_editor_baseline') or {}).get('fields') or {}
    edited = {entry.get('index') for entry in fields.values() if isinstance(entry, dict)}
    snapshots = (
        (player.get('_initial_card_snapshot') or {}).get('parameters'),
        (player.get('_editor_level_cap_baseline') or {}).get('base_parameters'),
        (player.get('_editor_reset_baseline') or {}).get('base_parameters'),
    )
    changed = False
    for index, (before, after) in CHANGES[card_id].items():
        for snapshot in snapshots:
            if isinstance(snapshot, list) and len(snapshot) == 147 and snapshot[index] == before:
                snapshot[index] = after
                changed = True
        original = base[index] if base is not None else params[index]
        if index in edited or original != before or type(params[index]) is not int:
            continue
        if index in (33, 45) and params[index] != before:
            continue
        value = params[index] + after - before
        if 0 <= value <= 127:
            params[index] = value
            if base is not None:
                base[index] = after
            changed = True
    return changed
