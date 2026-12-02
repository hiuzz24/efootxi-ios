"""Pure-data player editor contract; no UI or invented native entry point.

Only exact owned-card identities, level ceiling, weak-foot accuracy/usage,
and trainable booster slots are editable. Numeric abilities, preferred foot,
skills and official fixed boosters are never accepted as edit requests.
"""
from __future__ import annotations

import copy
import json

import club_store as store
import player_boosters
import player_parameters
import player_skills

ABILITY_INDICES = frozenset(range(14, 33)) | frozenset(range(34, 41))
WEAK_FOOT_INDICES = (33, 45)
STYLE_INDICES = {'attack': 61, 'defence': 62}
BOOSTER_FIRST_INDEX = 144
TRAINABLE_BOOSTER_SLOTS = (0, 1, 2)
EMPTY_BOOSTERS = (0, 136)
ORIGINAL_EMPTY_BOOSTER = 136
ABSENT_BOOSTER = 0
MAX_BOOSTERS_PER_CARD = 2
ADDED_SLOTS_KEY = '_editor_added_slots'
INITIAL_SNAPSHOT_KEY = '_initial_card_snapshot'
LEVEL_CAP_BASELINE_KEY = '_editor_level_cap_baseline'
EDITOR_MODE_KEY = '_editor_mode'
EDITOR_LEVEL_CAP = 100
RESET_BASELINE_KEY = '_editor_reset_baseline'
APPEARANCE_BASELINE_KEY = '_editor_appearance_baseline'
INNATE_SKILL_INDICES = frozenset(player_skills.PARAMETER_BY_SKILL.values())


def _parameters(player):
    values = player.get('parameters')
    if not isinstance(values, list) or len(values) != 147:
        raise ValueError('player editor requires the native 147-parameter layout')
    return values


def _initial_boosters(player):
    values = player.get('initial_booster_id_list')
    if (not isinstance(values, list) or len(values) != 3
            or any(type(v) is not int or v < 0 for v in values)):
        raise ValueError('player editor requires a known booster layout')
    return values


def booster_state(player):
    """Shared with the game-training path; see player_boosters.slot_state."""
    return player_boosters.slot_state(player)


def _apply_abilities(player, changes):
    if changes is not None:
        raise ValueError('base ability editing is disabled; use native progression')


def _apply_weak_foot(player, changes):
    if changes is None:
        return
    if not isinstance(changes, dict):
        raise ValueError('weak foot must map 33/45 to 0..3')
    params = _parameters(player)
    for raw_index, value in changes.items():
        index = int(raw_index)
        if index not in WEAK_FOOT_INDICES:
            raise ValueError('weak-foot index must be 33 or 45')
        if type(value) is not int or not 0 <= value <= 3:
            raise ValueError('weak-foot value must be 0..3')
        params[index] = value


def _apply_style(player, changes):
    """Edit the two native AI playing-style ids (attack/defence)."""
    if changes is None:
        return
    if not isinstance(changes, dict) or not changes or set(changes) - set(STYLE_INDICES):
        raise ValueError('style must map attack/defence to 0..35')
    params = _parameters(player)
    for key, value in changes.items():
        if type(value) is not int or not 0 <= value <= 35:
            raise ValueError('playing-style value must be 0..35')
        params[STYLE_INDICES[key]] = value
    player['play_style'] = [params[61], params[62]]


def _apply_slots(player, slots, state):
    """Open trainable slots only; never choose a booster ID in the editor."""
    if slots is None:
        return
    if not isinstance(slots, (list, tuple)):
        raise ValueError('open_slots must be a list of slot numbers')
    current = list(player.get(ADDED_SLOTS_KEY) or [])
    for raw_slot in slots:
        slot = int(raw_slot)
        if slot not in TRAINABLE_BOOSTER_SLOTS:
            raise ValueError('invalid native booster slot')
        if slot in state['fixed']:
            raise ValueError('official fixed booster slot is not editable')
        if slot in state['original']:
            raise ValueError('slot is already part of the original card')
        if slot in state['legacy']:
            raise ValueError('legacy trained slot cannot be marked as editor-added')
        if slot in current:
            continue
        if state['capacity_left'] <= 0:
            raise ValueError('card already has two booster slots; no third slot')
        current.append(slot)
        state['added'].append(slot)
        state['capacity_left'] -= 1
        # 136 is the existing empty-slot marker already understood by the
        # client/training path; the official initial list is never edited.
        _parameters(player)[BOOSTER_FIRST_INDEX + slot] = ORIGINAL_EMPTY_BOOSTER
    if current:
        player[ADDED_SLOTS_KEY] = sorted(current)


def _apply_level_cap(player, level_cap):
    """Raise only the level ceiling; training raises the level in-game."""
    if level_cap is None:
        return
    if type(level_cap) is not int or level_cap != EDITOR_LEVEL_CAP:
        raise ValueError('editor level cap must be 100')
    info = dict(player.get('level_info') or {})
    if info.get('level_limit') == level_cap and info.get('level_limit_max') == level_cap:
        return
    if not isinstance(player.get(LEVEL_CAP_BASELINE_KEY), dict):
        base = player.get('_careerplan_base_parameters')
        player[LEVEL_CAP_BASELINE_KEY] = {
            'level_info': copy.deepcopy(info),
            'base_parameters': copy.deepcopy(base) if isinstance(base, list) and len(base) == 147 else None,
        }
    info['level_limit'] = level_cap
    info['level_limit_max'] = level_cap
    player['level_info'] = info
    player[EDITOR_MODE_KEY] = 'level_cap'


def set_level_cap_100(conn, identity):
    """One-click editor action: raise this owned card's cap to 100."""
    return apply(conn, identity, level_cap=EDITOR_LEVEL_CAP)


def preview(player, *, level_cap=None, abilities=None, weak_foot=None, style=None,
            open_slots=None, boosters=None, appearance=None):
    """Return before/after copies and a change summary; never mutate the input."""
    if boosters is not None:
        raise ValueError('editor opens slots; booster IDs are trained by the game')
    if appearance is not None:
        raise ValueError('appearance editing is disabled')
    original = copy.deepcopy(player)
    current = copy.deepcopy(player)
    _parameters(current)
    state = booster_state(current)
    before_boosters = copy.deepcopy(state)
    _apply_level_cap(current, level_cap)
    _apply_abilities(current, abilities)
    _apply_weak_foot(current, weak_foot)
    _apply_style(current, style)
    _apply_slots(current, open_slots, state)
    after_boosters = booster_state(current)
    return {
        'before': original,
        'after': current,
        'before_boosters': before_boosters,
        'after_boosters': after_boosters,
        'changed': current != original,
        'warnings': ['legacy card already exceeds two boosters; no third slot will be added']
                    if after_boosters['legacy_over_capacity'] else [],
    }


def _base(player):
    base = player.get('_careerplan_base_parameters')
    return base if isinstance(base, list) and len(base) == 147 else None


def _record_edits(before, after, baseline, abilities, weak_foot, style=None):
    """Record only fields this editor actually changed, with first/last values."""
    fields = baseline.setdefault('fields', {})
    before_params, after_params = _parameters(before), _parameters(after)
    before_base, after_base = _base(before), _base(after)
    for raw_index in (abilities or {}):
        index = int(raw_index)
        key = 'ability:' + str(index)
        b_base = before_base[index] if before_base is not None else None
        a_base = after_base[index] if after_base is not None else None
        if before_params[index] == after_params[index] and b_base == a_base:
            continue
        entry = fields.get(key)
        if entry is None:
            fields[key] = {'kind': 'ability', 'index': index,
                           'before_params': before_params[index], 'before_base': b_base}
            entry = fields[key]
        entry['last_params'] = after_params[index]
        entry['last_base'] = a_base
    for raw_index in (weak_foot or {}):
        index = int(raw_index)
        key = 'weak:' + str(index)
        if before_params[index] == after_params[index]:
            continue
        entry = fields.setdefault(key, {'kind': 'weak', 'index': index,
                                        'before': before_params[index]})
        entry['last'] = after_params[index]
    if style:
        before_style = [before_params[61], before_params[62]]
        after_style = [after_params[61], after_params[62]]
        if before_style != after_style:
            entry = fields.setdefault('style', {'kind': 'style', 'before': before_style})
            entry['last'] = after_style


def _restore(player):
    baseline = player.get('_editor_baseline')
    if not isinstance(baseline, dict) or not isinstance(baseline.get('fields'), dict):
        return False, []
    params = _parameters(player)
    base = _base(player)
    fields = baseline['fields']
    restored = 0
    conflicts = []
    for key, entry in list(fields.items()):
        kind = entry.get('kind')
        if kind == 'ability':
            index = entry['index']
            current_base = base[index] if base is not None else None
            if (params[index] != entry.get('last_params')
                    or current_base != entry.get('last_base')):
                conflicts.append(key)
                continue
            params[index] = entry['before_params']
            if base is not None and entry.get('before_base') is not None:
                base[index] = entry['before_base']
        elif kind == 'weak':
            index = entry['index']
            if params[index] != entry.get('last'):
                conflicts.append(key)
                continue
            params[index] = entry['before']
        elif kind == 'style':
            if [params[61], params[62]] != entry.get('last'):
                conflicts.append(key)
                continue
            params[61], params[62] = entry['before']
            player['play_style'] = [params[61], params[62]]
        else:
            conflicts.append(key)
            continue
        fields.pop(key, None)
        restored += 1
    added = player.pop(ADDED_SLOTS_KEY, [])
    if isinstance(added, list):
        for slot in added:
            if slot in TRAINABLE_BOOSTER_SLOTS:
                params[BOOSTER_FIRST_INDEX + slot] = ABSENT_BOOSTER
                restored += 1
    if fields:
        baseline['fields'] = fields
        player['_editor_baseline'] = baseline
    else:
        player.pop('_editor_baseline', None)
    return bool(restored), conflicts


def apply(conn, identity, *, level_cap=None, abilities=None, weak_foot=None, style=None,
          open_slots=None, boosters=None, appearance=None):
    """Atomically validate and save one exact owned instance; no UI/command."""
    if boosters is not None:
        raise ValueError('editor opens slots; booster IDs are trained by the game')
    _apply_abilities(None, abilities)
    if not isinstance(identity, dict):
        raise ValueError('exact (id, serial) identity required')
    gid, serial = identity.get('id'), identity.get('serial')
    if type(gid) is not int or type(serial) is not int or gid <= 0 or serial <= 0:
        raise ValueError('exact (id, serial) identity required')
    own_transaction = not conn.in_transaction
    if own_transaction:
        conn.execute('BEGIN IMMEDIATE')
    try:
        player = store.player_by_key(conn, gid, serial)
        if player is None:
            raise ValueError('owned player not found')
        snapshot = _ensure_initial_snapshot(conn, player)
        _ensure_reset_baseline(player, snapshot)
        result = preview(player, level_cap=level_cap, abilities=abilities,
                         weak_foot=weak_foot, style=style,
                         open_slots=open_slots, appearance=appearance)
        if result['changed']:
            baseline = copy.deepcopy(player.get('_editor_baseline'))
            if not isinstance(baseline, dict) or not isinstance(baseline.get('fields'), dict):
                baseline = {'schema': 1, 'fields': {}}
            _record_edits(player, result['after'], baseline, abilities, weak_foot, style)
            if baseline['fields'] or result['after'].get(ADDED_SLOTS_KEY):
                result['after']['_editor_baseline'] = baseline
            store.upsert_player(conn, result['after'], source='player-editor')
        if own_transaction:
            conn.commit()
        return result
    except Exception:
        if own_transaction:
            conn.rollback()
        raise


def _initial_definition(conn, card_id):
    row = conn.execute('select payload from managed_cards where card_id=?',
                       (str(card_id),)).fetchone()
    if row is not None:
        definition = copy.deepcopy(json.loads(row[0]))
    else:
        # The GP shop also serves reviewed catalog/weekly definitions which
        # need not have a managed_cards row. Resolve that same exact ID for
        # the immutable initial snapshot; never substitute the trained copy.
        import pending_cards
        if str(card_id) in pending_cards.ids(conn):
            raise ValueError('initial card definition is still pending review')
        import player_catalog
        import selected_weekly
        import live_data
        catalog = player_catalog.load_data() or {}
        weekly = selected_weekly.load_data() or {}
        definition = ((catalog.get('cards', {}).get(str(card_id)) or {}).get('payload')
                      or (weekly.get('cards', {}).get(str(card_id)) or {}).get('payload')
                      or live_data.cards().get(str(card_id)))
        if not isinstance(definition, dict):
            raise ValueError('initial card definition unavailable; refusing to guess reset values')
        definition = copy.deepcopy(definition)
    if str((definition.get('gameplayer_id') or {}).get('id')) != str(card_id):
        raise ValueError('initial card definition identity mismatch')
    params = definition.get('parameters')
    if not isinstance(params, list) or len(params) != 147:
        raise ValueError('initial card definition has an unknown parameter layout')
    return definition


def _snapshot_from_definition(definition):
    params = definition.get('parameters')
    base = definition.get('_careerplan_base_parameters')
    info = definition.get('level_info') or {}
    source = None
    if isinstance(base, list) and len(base) == 147:
        source = 'catalog_initial_base'
        initial = list(base)
    elif type(info.get('level')) is int and info['level'] == 1 and isinstance(params, list) and len(params) == 147:
        source = 'catalog_level1_parameters'
        initial = list(params)
    else:
        raise ValueError('initial card definition has no trusted initial ability base')
    if any(type(initial[i]) is not int or not 0 <= initial[i] <= 127 for i in ABILITY_INDICES):
        raise ValueError('initial card ability base is invalid')
    for index in WEAK_FOOT_INDICES:
        if type(initial[index]) is not int or not 0 <= initial[index] <= 3:
            raise ValueError('initial card weak-foot values are invalid')
    normalized = player_parameters.owned_parameters(copy.deepcopy(definition))
    skill_flags = {str(i): normalized[i] for i in INNATE_SKILL_INDICES}
    if any(type(value) is not int or value not in (0, 1) for value in skill_flags.values()):
        raise ValueError('initial card skill flags are invalid')
    return {
        'schema': 2,
        'source': source,
        'parameters': initial,
        'level_info': copy.deepcopy(info),
        'innate_skill_flags': skill_flags,
        'skill_names': copy.deepcopy(definition.get('_skills')),
    }


def _migrate_initial_snapshot(snapshot):
    """Validate snapshot provenance and migrate schema 1 without changing its values."""
    if not isinstance(snapshot, dict):
        raise ValueError('initial card snapshot is invalid; reset refused')
    source = snapshot.get('source')
    info = snapshot.get('level_info')
    initial_source = (
        source == 'catalog_initial_base'
        or (source == 'catalog_level1_parameters'
            and isinstance(info, dict) and type(info.get('level')) is int
            and info['level'] == 1)
    )
    if not initial_source:
        raise ValueError('initial card snapshot has no trusted initial source; reset refused')
    initial = snapshot.get('parameters')
    if not isinstance(initial, list) or len(initial) != 147:
        raise ValueError('initial card snapshot has no valid initial ability base; reset refused')
    if any(type(initial[i]) is not int or not 0 <= initial[i] <= 127 for i in ABILITY_INDICES):
        raise ValueError('initial card snapshot ability base is invalid; reset refused')
    for index in WEAK_FOOT_INDICES:
        if type(initial[index]) is not int or not 0 <= initial[index] <= 3:
            raise ValueError('initial card snapshot weak-foot values are invalid; reset refused')
    schema = snapshot.get('schema')
    if schema == 2:
        return snapshot
    if schema != 1:
        raise ValueError('initial card snapshot has an unsupported schema; reset refused')
    migrated = copy.deepcopy(snapshot)
    migrated['schema'] = 2
    migrated['parameters'] = list(initial)
    return migrated


def _ensure_initial_snapshot(conn, player):
    """Capture once, or validate/migrate an existing immutable initial snapshot."""
    snapshot = player.get(INITIAL_SNAPSHOT_KEY)
    if snapshot is not None:
        snapshot = _migrate_initial_snapshot(snapshot)
        player[INITIAL_SNAPSHOT_KEY] = snapshot
        return snapshot
    snapshot = _snapshot_from_definition(_initial_definition(conn, player['gameplayer_id']['id']))
    player[INITIAL_SNAPSHOT_KEY] = snapshot
    return snapshot


def _ensure_reset_baseline(player, snapshot):
    """Capture the first editor session, never a later training result."""
    saved = player.get(RESET_BASELINE_KEY)
    if saved is not None:
        if (not isinstance(saved, dict) or saved.get('schema') != 1
                or not isinstance(saved.get('level_info'), dict)
                or not isinstance(saved.get('base_parameters'), list)
                or len(saved['base_parameters']) != 147):
            raise ValueError('invalid editor reset baseline')
        if (type(saved['level_info'].get('level')) is not int
                or saved['level_info']['level'] < 1
                or any(type(saved['base_parameters'][i]) is not int
                       or not 0 <= saved['base_parameters'][i] <= 127 for i in ABILITY_INDICES)):
            raise ValueError('invalid editor reset baseline values')
        return saved
    legacy = player.get(LEVEL_CAP_BASELINE_KEY)
    legacy = legacy if isinstance(legacy, dict) else {}
    info = legacy.get('level_info', player.get('level_info'))
    if not isinstance(info, dict) or type(info.get('level')) is not int or info['level'] < 1:
        raise ValueError('editor requires a valid before-edit level')
    base = legacy.get('base_parameters')
    if not isinstance(base, list) or len(base) != 147:
        base = _base(player)
    if base is None:
        base = snapshot['parameters']
    if any(type(base[i]) is not int or not 0 <= base[i] <= 127 for i in ABILITY_INDICES):
        raise ValueError('editor reset ability base is invalid')
    base = list(base)
    # Older builds permitted numeric edits. Their current progression base may
    # still contain those edited values; do not freeze them as the new baseline
    # and then discard the only saved before-value during reset.
    legacy_edits = player.get('_editor_baseline')
    fields = legacy_edits.get('fields') if isinstance(legacy_edits, dict) else None
    for entry in (fields or {}).values():
        if not isinstance(entry, dict) or entry.get('kind') != 'ability':
            continue
        index = entry.get('index')
        if type(index) is not int or index not in ABILITY_INDICES:
            raise ValueError('invalid legacy editor ability baseline')
        original = entry.get('before_base')
        if original is None:
            # No trusted pre-edit progression ledger existed. Use the pinned
            # initial base rather than a previously allocated/current value.
            original = snapshot['parameters'][index]
        elif base[index] not in (original, entry.get('last_base')):
            raise ValueError('conflicting legacy editor ability baseline')
        if type(original) is not int or not 0 <= original <= 127:
            raise ValueError('invalid legacy editor ability baseline')
        base[index] = original
    saved = {'schema': 1, 'level_info': copy.deepcopy(info),
             'base_parameters': base}
    player[RESET_BASELINE_KEY] = saved
    return saved


def reset(conn, identity):
    """Restore one card's pre-editor progression and original skills/weak foot.

    Learned skills, preferred foot, original booster slots and other copies are
    outside the reset whitelist. Added booster slots and their contents close.
    """
    if not isinstance(identity, dict):
        raise ValueError('exact (id, serial) identity required')
    gid, serial = identity.get('id'), identity.get('serial')
    if type(gid) is not int or type(serial) is not int or gid <= 0 or serial <= 0:
        raise ValueError('exact (id, serial) identity required')
    own_transaction = not conn.in_transaction
    if own_transaction:
        conn.execute('BEGIN IMMEDIATE')
    try:
        player = store.player_by_key(conn, gid, serial)
        if player is None:
            raise ValueError('owned player not found')
        before = copy.deepcopy(player)
        snapshot = _ensure_initial_snapshot(conn, player)
        baseline = _ensure_reset_baseline(player, snapshot)
        source_info = baseline['level_info']
        params = _parameters(player)
        base = baseline['base_parameters']
        flags = snapshot.get('innate_skill_flags')
        if flags is None:
            # Older trusted ability snapshots did not store the skill names.
            # Resolve this exact card definition without replacing their base.
            native = _snapshot_from_definition(_initial_definition(conn, gid))
            flags = native['innate_skill_flags']
            snapshot['innate_skill_flags'] = copy.deepcopy(flags)
            snapshot['skill_names'] = native['skill_names']
        if (not isinstance(flags, dict) or set(flags) != {str(i) for i in INNATE_SKILL_INDICES}
                or any(type(v) is not int or v not in (0, 1) for v in flags.values())):
            raise ValueError('initial card skill snapshot is invalid')
        saved_names = snapshot.get('skill_names')
        if saved_names is not None and (not isinstance(saved_names, list)
                                        or any(not isinstance(v, str) for v in saved_names)):
            raise ValueError('initial card skill names are invalid')
        for index in ABILITY_INDICES:
            params[index] = base[index]
        for index in WEAK_FOOT_INDICES:
            params[index] = snapshot['parameters'][index]
        editor_fields = (player.get('_editor_baseline') or {}).get('fields') or {}
        style_entry = editor_fields.get('style')
        style_indices = set()
        if isinstance(style_entry, dict) and isinstance(style_entry.get('before'), list):
            params[61], params[62] = style_entry['before']
            player['play_style'] = [params[61], params[62]]
            style_indices = {61, 62}
        for index in INNATE_SKILL_INDICES:
            params[index] = flags[str(index)]
        appearance_base = player.pop(APPEARANCE_BASELINE_KEY, None)
        appearance_indices = set()
        if appearance_base is not None:
            if (not isinstance(appearance_base, dict) or set(appearance_base) != {'goal_performance'}
                    or type(appearance_base['goal_performance']) is not int
                    or not 0 <= appearance_base['goal_performance'] <= 511):
                raise ValueError('invalid original owned appearance baseline')
            params[59] = appearance_base['goal_performance']
            appearance_indices.add(59)
        if saved_names is None:
            player.pop('_skills', None)
        else:
            player['_skills'] = copy.deepcopy(saved_names)
        current_base = list(_base(player) or params)
        for index in ABILITY_INDICES | set(WEAK_FOOT_INDICES) | INNATE_SKILL_INDICES | appearance_indices | style_indices:
            current_base[index] = params[index]
        player['_careerplan_base_parameters'] = current_base
        info = copy.deepcopy(source_info)
        info['customize_point'] = 2 * max(0, info['level'] - 1)
        player['level_info'] = info
        player.pop('_training_auto_allocation', None)
        # A cached curve for the raised ceiling is no longer compatible.
        player.pop('_level_training_curve', None)
        added = player.pop(ADDED_SLOTS_KEY, []) or []
        if (not isinstance(added, list) or any(type(slot) is not int
                or slot not in TRAINABLE_BOOSTER_SLOTS
                or _initial_boosters(player)[slot] != ABSENT_BOOSTER for slot in added)):
            raise ValueError('invalid editor-added booster slots; reset refused')
        for slot in added:
            if slot in TRAINABLE_BOOSTER_SLOTS:
                params[BOOSTER_FIRST_INDEX + slot] = ABSENT_BOOSTER
        for key in (RESET_BASELINE_KEY, LEVEL_CAP_BASELINE_KEY, EDITOR_MODE_KEY, '_editor_baseline'):
            player.pop(key, None)
        conn.execute('delete from careerplan where id=? and serial=?', (gid, serial))
        store.upsert_player(conn, player, source='player-editor-reset')
        if own_transaction:
            conn.commit()
        return {'before': before, 'after': copy.deepcopy(player),
                'changed': player != before, 'conflicts': []}
    except Exception:
        if own_transaction:
            conn.rollback()
        raise

