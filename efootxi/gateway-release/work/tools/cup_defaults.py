"""Freeze cup-only default players and coach without granting owned inventory.

The ledger belongs to one saved competition instance, mode and team. Its
payloads are server snapshots; requests select exact references, never define
loan skills, parameters or progression. No store writes occur in this module.
"""
from __future__ import annotations

import copy
import hashlib
import json

from cup_service import CupError, MODES

SCHEMA = 1
LOAN_SERIAL_BASE = 4_000_000_000_000_000_000
SQUAD_IDS = {'UCL': 1_610_001_001, 'WORLD_CUP': 1_610_001_002, 'EURO': 1_610_001_003}
PERSON_MASK = (1 << 18)-1


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def identity(value, key='gameplayer_id'):
    ref = value.get(key) if isinstance(value, dict) else None
    if (not isinstance(ref, dict) or set(ref) != {'id', 'serial'}
            or any(type(ref[item]) is not int or not 0 < ref[item] < 2**63
                   for item in ('id', 'serial'))):
        raise CupError('invalid_cup_loan_identity')
    return ref['id'], ref['serial']


def freeze(mode, team, instance, opponent, *, country_id=None, source=None):
    """Create aligned full-payload ledger and native plan from a checked binding."""
    if (mode not in MODES or type(team) is not int or team <= 0
            or not isinstance(instance, str) or not instance):
        raise CupError('invalid_cup_loan_context')
    if mode != 'UCL' and (type(country_id) is not int or country_id <= 0):
        raise CupError('unverified_target_country')
    try:
        players = copy.deepcopy(opponent['player_list'])
        coach = copy.deepcopy(opponent['coach_data'])
        squad = copy.deepcopy(opponent['squad_data'])
    except (KeyError, TypeError) as error:
        raise CupError('cup_default_squad_not_ready') from error
    if (not isinstance(players, list) or not 11 <= len(players) <= 40
            or not isinstance(squad, dict) or not isinstance(squad.get('squad_gameplan'), dict)
            or not isinstance(squad.get('player_list'), list)
            or len(squad['player_list']) != len(players)):
        raise CupError('cup_default_squad_not_ready')
    # Hash is a stable namespace, not an authorization token. Only exact refs
    # present in this saved ledger can resolve, and every use checks context.
    namespace = int(_digest([instance, mode, team])[:12], 16)*64
    people = set()
    for slot, (player, ref) in enumerate(zip(players, squad['player_list'])):
        cid, serial = identity(player)
        if identity(ref) != (cid, serial) or not cid & PERSON_MASK or cid & PERSON_MASK in people:
            raise CupError('cup_default_reference_mismatch')
        if (not isinstance(player.get('parameters'), list) or len(player['parameters']) != 147
                or any(type(value) is not int for value in player['parameters'])):
            raise CupError('cup_default_parameters_not_ready')
        people.add(cid & PERSON_MASK)
        frozen_ref = dict(id=cid, serial=LOAN_SERIAL_BASE+namespace+slot+1)
        player['gameplayer_id'] = copy.deepcopy(frozen_ref)
        ref['gameplayer_id'] = copy.deepcopy(frozen_ref)
    coach_id, _ = identity(coach, 'coach_id')
    coach['coach_id'] = dict(id=coach_id, serial=LOAN_SERIAL_BASE+namespace+63)
    squad['coach'] = copy.deepcopy(coach)
    plan = dict(squad_id=SQUAD_IDS[mode], squad_data=squad)
    bundle = dict(schema=SCHEMA, instance=instance, mode=mode, team_id=team,
                  players=players, coach=coach, country_id=country_id,
                  default_plan=copy.deepcopy(plan),
                  source=copy.deepcopy(source or {}))
    bundle['fingerprint'] = _digest(bundle)
    return dict(default_loan_squad=bundle, user_plan=plan)


def checked_bundle(state, mode, team):
    """Return only a correctly bound, intact server-side ledger."""
    if not isinstance(state, dict) or state.get('default_loan_squad') is None:
        return None
    bundle = state['default_loan_squad']
    if (not isinstance(bundle, dict) or bundle.get('schema') != SCHEMA
            or bundle.get('instance') != state.get('_instance') or bundle.get('mode') != mode
            or state.get('mode') != mode or bundle.get('team_id') != team
            or state.get('user_team_id') != team):
        raise CupError('cup_loan_context_mismatch')
    unsigned = {key:value for key,value in bundle.items() if key != 'fingerprint'}
    if bundle.get('fingerprint') != _digest(unsigned):
        raise CupError('cup_loan_snapshot_changed')
    return bundle


def default_plan(bundle):
    """Restore the complete original plan; never rebuild it from weekly data.

    Early candidate ledgers did not freeze their formation. They can still
    resolve exact loan references, but cannot safely restore a whole plan.
    """
    if not isinstance(bundle, dict) or bundle.get('schema') != SCHEMA or bundle.get('mode') not in MODES:
        raise CupError('invalid_cup_loan_context')
    unsigned = {key:value for key,value in bundle.items() if key != 'fingerprint'}
    if bundle.get('fingerprint') != _digest(unsigned):
        raise CupError('cup_loan_snapshot_changed')
    plan = bundle.get('default_plan')
    if (not isinstance(plan, dict) or plan.get('squad_id') != SQUAD_IDS[bundle['mode']]
            or not isinstance(plan.get('squad_data'), dict)):
        raise CupError('cup_default_plan_snapshot_unavailable')
    squad = plan['squad_data']
    players, refs = bundle.get('players'), squad.get('player_list')
    if (not isinstance(players, list) or not isinstance(refs, list) or len(players) != len(refs)
            or [identity(row) for row in refs] != [identity(row) for row in players]
            or squad.get('coach') != bundle.get('coach')):
        raise CupError('cup_default_reference_mismatch')
    import myleague_plan
    myleague_plan.gameplan_for_entries(squad, players)
    return copy.deepcopy(plan)


def loan_player(bundle, cid, serial):
    if not bundle:
        return None
    for player in bundle['players']:
        if identity(player) == (cid, serial):
            return copy.deepcopy(player)
    return None


def coach_selection(selection):
    if isinstance(selection, list):
        if len(selection) != 1:
            raise CupError('invalid_cup_coach_selection')
        selection = selection[0]
    identity(selection, 'coach_id')
    return selection


def check_selection(selection, frozen, key='gameplayer_id'):
    """Allow native reference wrappers or unchanged full payloads only.

    Shirt number is a lineup setting. All other extra client fields must match
    the saved full object; unknown extensions cannot become mutable loan data.
    """
    if identity(selection, key) != identity(frozen, key):
        raise CupError('invalid_cup_loan_identity')
    for name, value in selection.items():
        if name in (key, 'uniform_number'):
            continue
        if name not in frozen or value != frozen[name]:
            raise CupError('cup_loan_payload_is_read_only')


def is_loan_serial(serial):
    return type(serial) is int and LOAN_SERIAL_BASE < serial < LOAN_SERIAL_BASE+2**54
