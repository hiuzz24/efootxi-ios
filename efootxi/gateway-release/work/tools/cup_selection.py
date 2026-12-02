"""One read-only eligibility/seat contract for native and cup-centre pickers.

Opening or cancelling a picker never enters a competition. An outside team
requires an explicit eligible seat; list order is presentation, not a default.
"""
from __future__ import annotations

import copy
import math

import cup_competition as rules
import cup_eligibility as eligibility
import cup_field
from cup_service import CupError, MODES, fingerprint


def _registry(service):
    return {int(key): row for key, row in service.catalogue['registry'].items()}


def _mode(service, mode):
    if mode not in MODES or mode not in service.catalogue['editions']:
        raise CupError('unsupported_cup')


def validate_team(service, mode, team_id):
    """Apply the same kind, region, reviewed identity and readiness rules."""
    _mode(service, mode)
    if type(team_id) is not int or not 0 < team_id < 2**63:
        raise CupError('invalid_identity')
    registry = _registry(service)
    eligibility.validate_participants(mode, [team_id], registry=registry)
    row = registry[team_id]
    ready = getattr(service, 'available_team_ids', None)
    if not cup_field.roster_available(row) or (ready is not None and team_id not in ready):
        raise CupError('cup_team_match_data_not_ready')
    if mode == 'UCL':
        names = getattr(service, 'ucl_display_names', None)
        if names is not None and team_id not in names:
            raise CupError('cup_team_identity_not_reviewed')
        coefficient = row.get('coefficient')
        if type(coefficient) not in (int, float) or not math.isfinite(coefficient):
            raise CupError('cup_team_coefficient_not_ready')
    return row


def eligible_team_ids(service, mode):
    _mode(service, mode)
    result = []
    for team_id in sorted(_registry(service)):
        try:
            validate_team(service, mode, team_id)
        except ValueError:
            continue
        result.append(team_id)
    return result


def teams(service, mode):
    registry = _registry(service)
    names = getattr(service, 'ucl_display_names', {}) if mode == 'UCL' else {}
    return sorted((dict(id=tid, name=names.get(tid) or registry[tid].get('name') or str(tid))
                   for tid in eligible_team_ids(service, mode)),
                  key=lambda row: (row['name'].casefold(), row['id']))


def participants(service, mode, *, state=None, edition=None):
    """Report the frozen entered field; do not show the catalogue over a save."""
    _mode(service, mode)
    edition = edition or service.catalogue['editions'][mode]
    source = edition['teams']
    original_slots = {row.get('id'): row.get('official_slot', i+1) for i, row in enumerate(source)}
    if state is not None:
        source = list(state['teams'].values())
        # Old national saves did not retain official_slot after replacing a
        # team. Group order is frozen and recovers that original seat exactly.
        for group, ids in state.get('groups', {}).items():
            slots = [row.get('official_slot', i+1) for i, row in enumerate(edition['teams'])
                     if row.get('group') == group]
            if len(slots) == len(ids):
                original_slots.update(zip(ids, slots))
    ready = set(eligible_team_ids(service, mode))
    rows = []
    for index, row in enumerate(source):
        tid = row.get('id')
        slot = row.get('official_slot') or original_slots.get(row.get('original_template_team_id', tid), index+1)
        rows.append(dict(slot=slot, team_id=tid, name=row.get('name') or str(tid),
                         group=row.get('group'), pot=row.get('pot'), available=tid in ready))
    return sorted(rows, key=lambda row: row['slot'])


def options(service, mode, team_id, field_replacements=None):
    """Return valid user-selectable seats and a stale-view guard; never save."""
    _mode(service, mode)
    if type(team_id) is not int or not 0 < team_id < 2**63:
        raise CupError('invalid_identity')
    saved = service.state(mode)
    if saved is not None and not rules.can_restart(saved):
        if saved['user_team_id'] != team_id:
            raise CupError('explicit_restart_required_to_change_entered_cup')
        receipt = saved.get('entry_selection') or {}
        return dict(mode=mode, team_id=team_id, entered=True, frozen=True,
                    instance=saved['_instance'], requires_replacement=False,
                    replacement_options=[], participants=participants(service, mode, state=saved),
                    selection_revision=receipt.get('selection_revision'))
    selected = validate_team(service, mode, team_id)
    if field_replacements is not None:
        if not isinstance(field_replacements, dict):
            raise CupError('invalid_field_replacements')
        for replacement in field_replacements.values():
            validate_team(service, mode, replacement)
    edition = cup_field.resolve(service.catalogue, mode, field_replacements)
    ids = [row['id'] for row in edition['teams']]
    registry = _registry(service)
    eligibility.validate_participants(mode, ids, registry=registry)
    seats = participants(service, mode, edition=edition)
    outside = team_id not in ids
    replacement_options = []
    if outside:
        for row in seats:
            try:
                eligibility.replace_team(mode, ids, row['team_id'], team_id, registry=registry)
            except ValueError:
                continue
            replacement_options.append(copy.deepcopy(row))
        if not replacement_options:
            raise CupError('no_eligible_replacement_seat')
    revision = fingerprint(dict(mode=mode, team_id=team_id, team=selected,
                                edition=edition, participants=seats))
    choice = dict(mode=mode, team_id=team_id, entered=False, frozen=False,
                  requires_replacement=outside, replacement_options=replacement_options,
                  participants=seats, selection_revision=revision)
    if saved is not None:
        choice['restart_instance'] = saved['_instance']
    return choice


def check_revision(actual, expected):
    if expected is not None and (not isinstance(expected, str) or expected != actual):
        raise CupError('cup_selection_changed')
