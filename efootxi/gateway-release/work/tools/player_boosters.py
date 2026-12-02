"""Craft real booster IDs for one owned card, preserving innate metadata."""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
import random

import club_store as store
import player_operations
from player_parameters import owned_parameters, repair_known_booster_slots
import ziru_data

CATALOG_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-booster-catalog.json'
BOOSTER_FIRST_INDEX = 144
NATIVE_BOOSTER_SLOTS = (0, 1, 2)
TRAINABLE_SLOTS = (0, 1, 2)
ORIGINAL_EMPTY = 136
ABSENT = 0
MAX_BOOSTERS = 2
ADDED_SLOTS_KEY = '_editor_added_slots'


def migrate_editor_layouts(conn):
    """Rebase only the old editor's proven zero-native-slot layout, once per copy."""
    from player_parameters import normalize_editor_booster_layout
    rows = conn.execute("select id,serial,json from gameplayers where json like '%_editor_added_slots%'").fetchall()
    changes = []
    for gid, serial, raw in rows:
        before = json.loads(raw)
        after = normalize_editor_booster_layout(before)
        if after is not before:
            changes.append((gid, serial, raw, after))
    if not changes:
        return {'migrated': 0}
    if conn.in_transaction:
        raise ValueError('finish the transaction before editor slot layout migration')
    conn.execute('BEGIN IMMEDIATE')
    try:
        for gid, serial, old_json, player in changes:
            updated = conn.execute('update gameplayers set json=? where id=? and serial=? and json=?',
                (json.dumps(player, ensure_ascii=False), gid, serial, old_json)).rowcount
            if updated != 1:
                raise ValueError('owned card changed during editor slot migration')
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {'migrated': len(changes)}


def slot_state(player):
    """Shared editor/training state; empty is 136, absent is 0, never nonzero ID."""
    player = repair_known_booster_slots(player)
    initial = player.get('initial_booster_id_list')
    raw = player.get('parameters')
    # Single-booster cards can still be stored in the older 145/149 layouts.
    # Normalize before reading 144+slot, otherwise a valid empty slot looks
    # like an unknown layout and the client only sees a generic training error.
    params = owned_parameters(player) if isinstance(raw, list) and len(raw) in (145, 149) else raw
    if (not isinstance(initial, list) or len(initial) != 3
            or not isinstance(params, list) or len(params) != 147):
        raise ValueError('unknown player booster layout')
    fixed = [i for i, value in enumerate(initial) if value not in (ABSENT, ORIGINAL_EMPTY)]
    # "Empty slot" is not the same as "fixed single booster".  Only trust an
    # explicit empty marker (136) or an editor-opened slot.  A bare 0 means
    # absent and must stay fixed-only; guessing here would turn fixed single
    # booster cards into a third/free training slot.
    added = [slot for slot in TRAINABLE_SLOTS
             if slot not in fixed and initial[slot] == ABSENT
             and slot in (player.get(ADDED_SLOTS_KEY) or [])]
    # Featured cards can have their sole original empty slot at raw index 0.
    # This is independent of the editor, which only adds indices 1 and 2.
    original = [slot for slot in NATIVE_BOOSTER_SLOTS
                if slot not in fixed and slot not in added and (
                    initial[slot] == ORIGINAL_EMPTY
                    or (slot in TRAINABLE_SLOTS and initial[slot] == ABSENT
                        and params[BOOSTER_FIRST_INDEX + slot] == ORIGINAL_EMPTY))]
    legacy = [slot for slot in (1, 2)
              if slot not in fixed and slot not in original and slot not in added
              and params[BOOSTER_FIRST_INDEX + slot] not in (ABSENT, ORIGINAL_EMPTY)]
    trained = [slot for slot in original + added
               if params[BOOSTER_FIRST_INDEX + slot] not in (ABSENT, ORIGINAL_EMPTY)]
    untracked = [0] if (initial[0] == ABSENT and 0 not in added
                        and params[144] not in (ABSENT, ORIGINAL_EMPTY)) else []
    count = len(fixed) + len(original) + len(added) + len(legacy) + len(untracked)
    return {'fixed': fixed, 'original': original, 'added': added,
            'legacy': legacy, 'trained': trained, 'count': count,
            'untracked': untracked,
            'capacity_left': max(0, MAX_BOOSTERS - count),
            'legacy_over_capacity': count > MAX_BOOSTERS}


@functools.lru_cache(maxsize=1)
def catalog():
    document = json.loads(CATALOG_FILE.read_text(encoding='utf8'))
    rows = document.get('boosters')
    if document.get('schema') != 2 or not isinstance(rows, dict) or not rows:
        raise ValueError('invalid booster catalog')
    for bid, row in rows.items():
        if (not bid.isdecimal() or not 0 < int(bid) <= 1023
                or not isinstance(row, dict) or row.get('category') not in (0, 1, 2, 3, 5)
                or type(row.get('type')) is not int or not 0 <= row['type'] < 64
                or type(row.get('strength')) is not int or not 1 <= row['strength'] <= 63
                or not isinstance(row.get('attributes'), list) or len(row['attributes']) != 26
                or not all(type(v) is int and 0 <= v <= 31 for v in row['attributes'])
                or not any(row['attributes']) or row.get('native_name_branch') not in (
                    'special-subtype', 'first-attribute', 'named-type')):
            raise ValueError('invalid booster catalog entry')
    return rows


def train(conn, req):
    refs, items = req.get('gameplayer_id_list'), req.get('item_list')
    if (not isinstance(refs, list) or len(refs) != 1
            or not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict)):
        raise ValueError('one exact player and one booster item required')
    player = player_operations.exact_player(conn, refs[0])
    item = items[0].get('item')
    if not isinstance(item, dict) or item.get('item_type') not in (
            'ABILITY_TRAINING_SELECT', 'ABILITY_TRAINING_RANDOM'):
        raise ValueError('invalid booster item')
    # effect identifies inventory. ability_id is the separate native full-ID
    # selection; a zero inventory effect must never replace that selection.
    if type(item.get('effect', 0)) is not int or item.get('effect', 0) < 0:
        raise ValueError('invalid booster inventory effect')
    count = items[0].get('present_num', items[0].get('use_num'))
    if type(count) is not int or not 1 <= count <= 999:
        raise ValueError('invalid booster item quantity')
    slot = req.get('training_index', 1)
    if type(slot) is not int or slot not in NATIVE_BOOSTER_SLOTS:
        raise ValueError('invalid booster slot')
    initial = player.get('initial_booster_id_list')
    if (not isinstance(initial, list) or len(initial) != 3
            or type(initial[slot]) is not int):
        raise ValueError('innate booster slots cannot be trained')
    state = slot_state(player)
    # Client slot indices and the returned snapshot must refer to the same
    # parameter row. Rewriting a request from zero to one makes the client
    # update both rows and creates a phantom third slot.
    if slot in state['fixed']:
        raise ValueError('innate booster slots cannot be trained')
    if (initial[slot] == ABSENT and slot not in state['added']
            and slot not in state['legacy'] and slot not in state['original']):
        raise ValueError('trainable booster slot is not opened')
    params = owned_parameters(player)
    if len(params) != 147:
        raise ValueError('unknown owned booster parameter layout')
    # The native rows retain their raw slot indices, including holes. Each
    # opened slot is independently trainable: an empty earlier slot is not a
    # prerequisite for crafting this one. Eligibility above still rejects
    # absent slots and every fixed booster.
    limit = 1023
    known = catalog()
    if item['item_type'] == 'ABILITY_TRAINING_SELECT':
        ability = req.get('ability_id')
        if (type(ability) is not int or str(ability) not in known or ability > limit
                or known[str(ability)].get('selectable') is False):
            raise ValueError('selected booster is absent or exceeds slot width')
    else:
        pool = [bid for bid in ziru_data.random_boosters()['ability_ids']
                if type(bid) is int and str(bid) in known and bid <= limit
                and known[str(bid)].get('selectable') is not False]
        if not pool:
            raise ValueError('no real random booster candidates')
        ability = random.choice(pool)
    before = params[144 + slot]
    params[144 + slot] = ability
    player['parameters'] = params
    # Do not restore Ziru's initial_booster_id_list: that is card-specific
    # innate metadata, while this action updates one active crafted slot.
    store.upsert_player(conn, player)
    store.log_event(conn, 'booster_training', dict(id=refs[0]['id'], serial=refs[0]['serial'],
        slot=slot, before=before, ability_id=ability, item_type=item['item_type'],
        actual_strength=known[str(ability)]['strength']))
    return dict(ability_training_result={'ability_Id': ability, 'is_success': 'YES'},
                gameplayer_list=[store.wire_player(player)])


def transact(conn, req):
    # The native request counter can restart in a new login. Same-session
    # transport retries return the first draw; later sessions can craft again.
    # Include the raw slot in the receipt namespace: the editor can open a
    # second/third slot and the client may reuse the same rqid for the next
    # slot's craft. Without the slot, that legitimate second craft looks like
    # "same request id, different operation" and the client shows a generic
    # network error.
    session = json.dumps(req.get('session_id'), sort_keys=True).encode()
    slot_hint = req.get('training_index')
    kind = 'booster@%s@%s' % (hashlib.sha256(session).hexdigest(), slot_hint)
    reply = player_operations.transact(conn, kind, req, lambda: train(conn, req))
    # A delayed retry after a newer craft must not send an old booster back to
    # the live native model. Keep the recorded operation, project current data.
    current = repair_known_booster_slots(player_operations.exact_player(conn, req['gameplayer_id_list'][0]))
    slot = req.get('training_index', 1)
    params = owned_parameters(current)
    out = dict(reply)
    out['gameplayer_list'] = [store.wire_player(current)]
    out['ability_training_result'] = {'ability_Id': params[144 + slot], 'is_success': 'YES'}
    return out
