"""Cup-only club identities; never pass logical IDs to the native database.

Unlicensed clubs missing from Team.bin need a separate identity space. A native
generic carrier is an implementation detail, not a replacement participant or
an affiliation rewrite. This module does not activate incomplete supplements.
"""
from __future__ import annotations

import copy

from cup_service import CupError


LOGICAL_ID_BASE = 1_600_000_000
MAX_ID = 2**31-1
GENERIC_NAMES = {5807: 'myClub Default', 5985: 'Dream Team'}
PERSON_MASK = (1 << 18)-1


def logical_id(uefa_club_id):
    if (type(uefa_club_id) is not int or uefa_club_id <= 0
            or LOGICAL_ID_BASE+uefa_club_id > MAX_ID):
        raise CupError('invalid_cup_only_club_identity')
    return LOGICAL_ID_BASE+uefa_club_id


class CupTeamIdentities:
    def __init__(self, native_teams, supplements=()):
        """Require the exact reviewed current native registry as a dependency.

        ``native_teams`` maps integer native IDs to real names. Supplement
        rows remain inactive until roster, assets and native binding are
        independently verified. No SQLite or native table is changed.
        """
        if not isinstance(native_teams, dict) or any(
                type(tid) is not int or not 0 < tid <= MAX_ID or not isinstance(name,str) or not name
                for tid,name in native_teams.items()):
            raise CupError('invalid_cup_native_team_registry')
        self.native_teams = copy.deepcopy(native_teams)
        self.supplements = {}
        for source in supplements:
            if not isinstance(source, dict):
                raise CupError('invalid_cup_only_club_identity')
            row = copy.deepcopy(source)
            tid = logical_id(row.get('uefa_club_id'))
            if tid in self.native_teams or tid in self.supplements:
                raise CupError('cup_only_club_identity_collision')
            if row.get('id') != tid or type(row.get('id')) is not int:
                raise CupError('invalid_cup_only_club_identity')
            carrier = row.get('native_team_id')
            if (type(carrier) is not int or carrier not in GENERIC_NAMES
                    or self.native_teams.get(carrier) != GENERIC_NAMES[carrier]):
                raise CupError('cup_carrier_must_be_verified_generic_team')
            if (row.get('kind') != 'club' or row.get('confederation') != 'UEFA'
                    or any(not isinstance(row.get(key),str) or not row[key].strip()
                           for key in ('name','short_name','association'))):
                raise CupError('invalid_cup_only_club_metadata')
            self.supplements[tid] = row

    def row(self, team_id, *, require_ready=True):
        if type(team_id) is not int or team_id not in self.supplements:
            raise CupError('unknown_cup_only_club')
        row = self.supplements[team_id]
        if require_ready and any(row.get(key) is not True for key in (
                'roster_verified','assets_verified','native_binding_verified','enabled')):
            raise CupError('cup_only_club_not_ready')
        return copy.deepcopy(row)

    def native_id(self, team_id):
        """Call explicitly at native team fields, never recursively over IDs."""
        if type(team_id) is not int:
            raise CupError('invalid_cup_native_team_identity')
        if team_id in self.native_teams:
            return team_id
        return self.row(team_id)['native_team_id']

    def team_data(self, team_id, payload):
        """Private projection for the native team-data contract only."""
        if not isinstance(payload,dict):
            raise CupError('invalid_cup_team_data')
        result = copy.deepcopy(payload)
        result['base_team_id'] = self.native_id(team_id)
        if team_id in self.supplements:
            row = self.row(team_id)
            result.update(team_name=row['name'],team_name_short=row['short_name'])
        return result

    def uniform_data(self, team_id):
        """Only explicit, separately verified native uniform resource IDs."""
        row = self.row(team_id)
        ids = row.get('uniform_ids')
        if (not isinstance(ids,list) or len(ids)<2 or len(set(ids)) != len(ids)
                or any(type(uid) is not int or not 0 < uid <= MAX_ID for uid in ids)):
            raise CupError('cup_only_uniform_binding_not_ready')
        return dict(base_team_id=row['native_team_id'],uniform_list=copy.deepcopy(ids))

    def allows_affiliation_supplement(self, team_id, card_id, current_club, *, national_theme):
        """A reviewed membership may fill absent/generic club data privately.

        It never overrides another real club, changes an owned instance or
        makes a historical card of that club eligible automatically.
        """
        row = self.row(team_id)
        members = row.get('verified_person_ids',[])
        cards = row.get('verified_card_ids',[])
        return (national_theme is False
                and type(card_id) is int and 0 < card_id < 2**63
                and card_id in cards and card_id & PERSON_MASK in members
                and type(current_club) is int
                and (current_club == 0 or current_club in GENERIC_NAMES))
