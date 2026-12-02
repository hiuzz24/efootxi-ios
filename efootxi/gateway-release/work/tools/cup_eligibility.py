"""Pure cup eligibility checks; no inventory, season or card-data writes.

Callers supply the assigned affiliation projection and exact owned-instance
lookup. Country IDs and national Team IDs remain separate namespaces.
"""
from __future__ import annotations

import copy
from collections.abc import Mapping

from player_identity import PERSON_MASK, lineup_person_id

MODES = frozenset(('UCL', 'WORLD_CUP', 'EURO'))
NATIONAL_MODES = frozenset(('WORLD_CUP', 'EURO'))


class EligibilityError(ValueError):
    def __init__(self, code, *, slot=None):
        super().__init__(code)
        self.code = code
        self.slot = slot


def _id(value, *, zero=False, code='invalid_identity'):
    if (isinstance(value, str) and len(value) <= 19 and value.isascii()
            and value.isdecimal() and value == str(int(value))):
        value = int(value)
    if type(value) is not int or not (0 if zero else 1) <= value < 2**63:
        raise EligibilityError(code)
    return value


def _mode(mode):
    if mode not in MODES:
        raise EligibilityError('unsupported_cup_mode')


def _registry_team(mode, team_id, registry):
    row = registry.get(team_id)
    if not isinstance(row, Mapping):
        raise EligibilityError('unregistered_team')
    expected = 'national' if mode in NATIONAL_MODES else 'club'
    if row.get('kind') != expected:
        raise EligibilityError('wrong_team_kind')
    if mode in ('UCL', 'EURO') and row.get('confederation') != 'UEFA':
        raise EligibilityError('outside_cup_region')
    allowed = row.get('eligible_modes')
    if allowed is not None and (not isinstance(allowed, (list, tuple, set, frozenset))
                                or mode not in allowed):
        raise EligibilityError('outside_cup_registry_pool')
    return row


def validate_participants(mode, participant_ids, *, registry):
    """Return checked IDs; the caller enforces that edition's team count."""
    _mode(mode)
    if not isinstance(registry, Mapping) or not isinstance(participant_ids, (list, tuple)):
        raise EligibilityError('invalid_participant_registry')
    teams = [_id(value, code='invalid_team_identity') for value in participant_ids]
    if not teams or len(set(teams)) != len(teams):
        raise EligibilityError('duplicate_or_empty_participants')
    countries = set()
    for team in teams:
        row = _registry_team(mode, team, registry)
        # Native tables can contain several historical/kit variants for one
        # country. Different Team IDs do not create another national entrant.
        if mode in NATIONAL_MODES and row.get('country_id') is not None:
            country = _id(row['country_id'], code='unverified_target_country')
            if country in countries:
                raise EligibilityError('duplicate_participant_country')
            countries.add(country)
    return teams


def replace_team(mode, participant_ids, replace_team_id, new_team_id, *, registry,
                 played_matches=0, match_started=False):
    """Replace one pre-tournament seat and preserve every other seat's order.

    This function does not save changes. The caller must check these inputs
    inside the same transaction as saving and use its own request receipt for
    replay after a replacement has already been committed.
    """
    teams = validate_participants(mode, participant_ids, registry=registry)
    seat = _id(replace_team_id, code='invalid_team_identity')
    new = _id(new_team_id, code='invalid_team_identity')
    if type(played_matches) is not int or played_matches < 0 or type(match_started) is not bool:
        raise EligibilityError('invalid_tournament_progress')
    if played_matches or match_started:
        raise EligibilityError('replacement_after_first_match')
    if seat not in teams:
        raise EligibilityError('replacement_seat_missing')
    _registry_team(mode, new, registry)
    if seat == new:
        return teams
    if new in teams:
        raise EligibilityError('replacement_already_participates')
    teams[teams.index(seat)] = new
    return validate_participants(mode, teams, registry=registry)


def _eligible(mode, team, country, payload, national_team_ids,
              affiliation_resolver, country_resolver, country_by_team):
    affiliations = affiliation_resolver(payload)
    if not isinstance(affiliations, (list, tuple)) or len(affiliations) != 2:
        raise EligibilityError('invalid_projected_affiliation')
    club, national = (_id(value, zero=True, code='invalid_projected_affiliation')
                      for value in affiliations)
    if club in national_team_ids:
        club, national = 0, national or club
    if mode == 'UCL':
        # The club affiliation is authoritative even for a national-themed
        # card with a separate club field.
        if club != team:
            raise EligibilityError('card_belongs_to_another_club')
        return
    # Stock TEAM_NATIONAL compares Player Country with the selected Team's
    # Country. The exact card theme may represent another kit or edition.
    player_country = country_resolver(payload)
    if player_country not in (None, 0):
        if _id(player_country, code='unverified_card_country') != country:
            raise EligibilityError('card_belongs_to_another_country')
        return
    if national:
        if national not in national_team_ids:
            raise EligibilityError('unverified_national_team_identity')
        # Licensed or historical kit variants can represent the same country.
        if national != team and country_by_team.get(national) != country:
            raise EligibilityError('card_belongs_to_another_national_team')
    else:
        raise EligibilityError('unverified_card_country')


def validate_card(mode, target_team_id, payload, *, affiliation_resolver,
                  country_resolver, national_team_ids, country_by_team):
    """Check one server-resolved card for the cup replacement picker.

    Ownership and exact-copy lookup remain the caller's job. Match entry
    validates the entire squad, including substitutes and duplicate people.
    """
    _mode(mode)
    team = _id(target_team_id,code='invalid_team_identity')
    national_ids = frozenset(_id(value) for value in national_team_ids)
    if (team in national_ids) != (mode in NATIONAL_MODES):
        raise EligibilityError('wrong_team_kind')
    if not isinstance(payload,Mapping):
        raise EligibilityError('invalid_owned_reference')
    identity = payload.get('gameplayer_id')
    if not isinstance(identity,Mapping):
        raise EligibilityError('invalid_owned_reference')
    _id(identity.get('id'))
    country = (_id(country_by_team.get(team),code='unverified_target_country')
               if mode in NATIONAL_MODES else None)
    _eligible(mode,team,country,payload,national_ids,
              affiliation_resolver,country_resolver,country_by_team)


def validate_squad(mode, target_team_id, refs, *, resolve_owned,
                   affiliation_resolver, country_resolver,
                   national_team_ids, country_by_team, check_affiliation=True):
    """Validate every starter and substitute using exact owned instances.

    ``refs`` is the full saved player_list, with gameplayer_id wrappers. Empty
    substitute slots may use the native (0,0) pair; all eleven starters must
    exist. Returns private payload copies, with original slot numbers retained.
    No definition is trained, acquired, rewritten or replaced on lookup failure.
    """
    _mode(mode)
    team = _id(target_team_id, code='invalid_team_identity')
    if not isinstance(country_by_team, Mapping):
        raise EligibilityError('invalid_affiliation_registry')
    national_ids = frozenset(_id(value, code='invalid_team_identity') for value in national_team_ids)
    is_national = mode in NATIONAL_MODES
    if (team in national_ids) != is_national:
        raise EligibilityError('wrong_team_kind')
    country = (_id(country_by_team.get(team), code='unverified_target_country')
               if is_national else None)
    if not isinstance(refs, (list, tuple)) or not 11 <= len(refs) <= 40:
        raise EligibilityError('invalid_squad_size')
    checked, persons, instances = [], set(), set()
    for slot, ref in enumerate(refs):
        try:
            identity = ref.get('gameplayer_id') if isinstance(ref, Mapping) else None
            if not isinstance(identity, Mapping):
                raise EligibilityError('invalid_owned_reference')
            cid = _id(identity.get('id'), zero=True)
            serial = _id(identity.get('serial'), zero=True)
            if cid == serial == 0:
                if slot < 11:
                    raise EligibilityError('empty_starting_slot')
                continue
            if not cid or not serial:
                raise EligibilityError('invalid_owned_instance')
            if (cid, serial) in instances:
                raise EligibilityError('duplicate_owned_instance')
            person = lineup_person_id(cid)
            if not person or person in persons:
                raise EligibilityError('duplicate_or_invalid_person')
            payload = resolve_owned(cid, serial)
            if not isinstance(payload, Mapping):
                raise EligibilityError('owned_instance_missing')
            owned = payload.get('gameplayer_id')
            if (not isinstance(owned, Mapping)
                    or _id(owned.get('id')) != cid or _id(owned.get('serial')) != serial):
                raise EligibilityError('owned_instance_identity_mismatch')
            named_person = payload.get('_base_player_id')
            if named_person is not None and (type(named_person) is not int or named_person != (cid & PERSON_MASK)):
                raise EligibilityError('card_person_identity_conflict')
            if check_affiliation:
                _eligible(mode, team, country, payload, national_ids,
                          affiliation_resolver, country_resolver, country_by_team)
            checked.append(dict(slot=slot, gameplayer_id=dict(id=cid, serial=serial),
                                person_id=person, payload=copy.deepcopy(payload)))
            persons.add(person)
            instances.add((cid, serial))
        except EligibilityError as error:
            raise EligibilityError(error.code, slot=slot) from error
    return checked
