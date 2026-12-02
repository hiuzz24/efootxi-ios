"""Resolve explicitly chosen cup seats without borrowing native identities."""
from __future__ import annotations

import copy

from cup_eligibility import validate_participants
from cup_service import CupError


def roster_available(row):
    """Keep raw official coverage distinct from reviewed cup-only squads."""
    return row.get('match_roster_available',row.get('native_roster_available')) is True


def resolve(catalogue, mode, replacements=None):
    edition = copy.deepcopy(catalogue['editions'][mode])
    replacements = {} if replacements is None else replacements
    if not isinstance(replacements, dict):
        raise CupError('invalid_field_replacements')
    if not replacements:
        if edition.get('available') is not True:
            raise CupError('cup_native_resources_incomplete')
        return edition
    registry = {int(key): value for key, value in catalogue['registry'].items()}
    slots = {str(row.get('official_slot', i+1)): row for i, row in enumerate(edition['teams'])}
    if any(str(key) not in slots for key in replacements):
        raise CupError('unknown_competition_seat')
    selected, associations, names, identities = [], {}, {}, {}
    notes={row['slot']:copy.deepcopy(row)for row in edition.get('explicit_field_replacements',[])}
    old_draw_associations=edition['definition'].get('draw_associations',{})
    for number, old in slots.items():
        incoming = replacements.get(number, replacements.get(int(number)))
        row = copy.deepcopy(old)
        if incoming is not None:
            if type(incoming) is not int or incoming <= 0 or incoming not in registry:
                raise CupError('invalid_replacement_team')
            validate_participants(mode, [incoming], registry=registry)
            source = registry[incoming]
            if not roster_available(source):
                raise CupError('replacement_roster_not_ready')
            row = {**copy.deepcopy(source), 'id': incoming, 'official_slot': int(number)}
            for key in ('group', 'pot'):
                if key in old:
                    row[key] = old[key]
            previous=notes.get(int(number))
            note=dict(slot=int(number), original_team_id=old.get('id'),
                              original_team_name=old['name'], replacement_team_id=incoming,
                              original_association=old.get('association'),
                              replacement_association=row.get('association'), schedule_preserved=True)
            if previous:
                for key in ('original_team_id','original_team_name','original_association'):note[key]=previous[key]
            notes[int(number)]=note
        tid = row.get('id')
        if type(tid) is not int or tid not in registry:
            raise CupError('choose_a_team_for_each_unavailable_seat')
        if not roster_available(registry[tid]):
            raise CupError('choose_a_team_for_each_unavailable_roster')
        selected.append(row)
        names[old['name']] = tid
        if old.get('id')is not None:identities[old['id']]=tid
        if mode == 'UCL':
            associations[str(tid)] = old_draw_associations.get(str(old.get('id')),old['association'])
    ids = [row['id'] for row in selected]
    if len(ids) != len(set(ids)):
        raise CupError('replacement_already_participates')
    validate_participants(mode, ids, registry=registry)
    definition = edition['definition']
    if mode == 'UCL':
        definition['league_fixtures'] = [dict(round=row['round'],
            home_team_id=(names[row['home_name']]if 'home_name'in row else identities[row['home_team_id']]),
            away_team_id=(names[row['away_name']]if 'away_name'in row else identities[row['away_team_id']]))
            for row in definition['league_fixtures']]
        # These original associations certify the inherited *draw*. The
        # replacement club keeps its own association and coefficient in teams.
        definition['draw_associations'] = associations
    else:
        definition['groups'] = {}
        for row in selected:
            definition['groups'].setdefault(row['group'], []).append(row['id'])
    edition.update(teams=selected, available=True, explicit_field_replacements=[notes[k]for k in sorted(notes)])
    return edition
