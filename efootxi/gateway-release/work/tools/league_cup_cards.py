"""Choose existing card versions for My League/UCL/WC/EURO roster slots.

No training, level-cap lookup, card acquisition, save mutation or AI Division
entry point. Original official slots remain the fallback and keep their order.
"""
from __future__ import annotations

import collections
import copy
from dataclasses import dataclass

import native_overall

MODES = frozenset(('MYLEAGUE', 'UCL', 'WORLD_CUP', 'EURO'))
NATIONAL_MODES = frozenset(('WORLD_CUP', 'EURO'))
SPECIAL_KINDS = frozenset(('Legendary', 'Trending', 'Featured', 'Epic', 'Highlight'))
PERSON_MASK = (1 << 18)-1


def exact_id(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and value == str(int(value)):
        value = int(value)
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError('Invalid complete card/team identity')
    return value


@dataclass(frozen=True)
class Candidate:
    card_id: int
    person: int
    kind: str
    subtype: str | None
    club: int
    national: int
    country: int | None
    national_theme: bool
    overall: int
    score_source: str
    payload: dict


class Selector:
    def __init__(self, rows, *, native_card_ids, national_team_ids,
                 blocked_ids=(), native_national_cards=(),
                 affiliation_resolver=None, country_resolver=None):
        if affiliation_resolver is None or country_resolver is None:
            # This task depends on the reviewed 1.6 affiliation correction.
            # Do not silently substitute an older country/team-number scheme.
            from player_teams import card_base_teams, card_country_id
            affiliation_resolver = affiliation_resolver or card_base_teams
            country_resolver = country_resolver or card_country_id
        native_ids = {exact_id(value) for value in native_card_ids}
        self.national_team_ids = frozenset(exact_id(value) for value in national_team_ids)
        blocked = {exact_id(value) for value in blocked_ids}
        national_cards = {exact_id(value) for value in native_national_cards}
        self.by_person = collections.defaultdict(list)
        self.review_counts = collections.Counter()
        seen = set()
        for row in rows:
            cid = exact_id(row['card_id'])
            if cid in seen:
                raise ValueError('Duplicate complete card definition')
            seen.add(cid)
            if cid in blocked:
                self.review_counts['pending_or_blocked'] += 1
                continue
            if cid not in native_ids:
                self.review_counts['absent_from_official_table'] += 1
                continue
            kind = row['kind']
            if kind == 'Standard':
                self.review_counts['standard_kept_as_original_fallback'] += 1
                continue
            if kind not in SPECIAL_KINDS:
                self.review_counts['unknown_kind'] += 1
                continue
            payload = row['payload']
            parameters = payload.get('parameters') if isinstance(payload, dict) else None
            if (not isinstance(parameters, list) or len(parameters) != 147
                    or any(type(value) is not int for value in parameters)
                    or not 0 <= parameters[0] <= 12
                    or not any(value >= 40 for value in parameters[14:41])
                    or (payload.get('gameplayer_id') or {}).get('id') != cid):
                self.review_counts['invalid_definition'] += 1
                continue
            person = cid & PERSON_MASK
            named_person = payload.get('_base_player_id')
            if not person or named_person is not None and named_person != person:
                self.review_counts['person_identity_conflict'] += 1
                continue
            club, national = affiliation_resolver(payload)
            if any(type(value) is not int or value < 0 for value in (club, national)):
                self.review_counts['invalid_affiliation'] += 1
                continue
            if club in self.national_team_ids:
                club, national = 0, national or club
            country = country_resolver(payload)
            if country is not None and (type(country) is not int or country <= 0):
                country = None
            score = payload.get('_overall')
            source = 'catalogue_overall'
            if type(score) is not int or not 40 <= score <= 150:
                score = native_overall.rating(parameters)
                source = 'native_rating_of_existing_parameters'
            candidate = Candidate(cid, person, kind, row.get('subtype'), club, national, country,
                                  cid in national_cards, score, source, payload)
            self.by_person[person].append(candidate)
            self.review_counts['eligible_definitions'] += 1
        for cards in self.by_person.values():
            # All nonstandard categories compete together. Equal scores use
            # the complete numeric ID, independently of input iteration order.
            cards.sort(key=lambda card: (-card.overall, card.card_id))

    def choose(self, mode, team_id, original_card_id, *, country_id=None):
        if mode not in MODES:
            raise ValueError('Mode is outside My League and the three cups')
        team, original = exact_id(team_id), exact_id(original_card_id)
        if country_id is not None and (type(country_id) is not int or country_id <= 0):
            raise ValueError('Invalid verified country identity')
        national_mode = mode in NATIONAL_MODES
        if (team in self.national_team_ids) != national_mode:
            raise ValueError('Club/national-team scope does not match the mode')
        for card in self.by_person.get(original & PERSON_MASK, ()):
            if card.card_id == original:
                continue
            if national_mode:
                # Explicit national-card affiliation wins. A club card with
                # no national field may qualify through a verified Country
                # -> national Team mapping, never by comparing raw number spaces.
                eligible = (card.national == team
                            and (country_id is None or card.country is None or card.country == country_id) if card.national
                            else country_id is not None and card.country == country_id)
            else:
                eligible = card.club == team and not card.national_theme
            if eligible:
                return dict(original_card_id=str(original), person_id=original & PERSON_MASK,
                            card_id=str(card.card_id), choice='other_card', kind=card.kind,
                            subtype=card.subtype, overall=card.overall, score_source=card.score_source)
        return dict(original_card_id=str(original), person_id=original & PERSON_MASK,
                    card_id=str(original), choice='original_standard', kind='Standard',
                    subtype=None, overall=None, score_source='official_original_roster')

    def plan(self, mode, team_id, original_cards, *, country_id=None):
        originals = [exact_id(value) for value in original_cards]
        if not 11 <= len(originals) <= 40 or len(set(originals)) != len(originals):
            raise ValueError('Official roster must have 11..40 unique original slots')
        if len({value & PERSON_MASK for value in originals}) != len(originals):
            raise ValueError('Official roster repeats a person')
        return [dict(slot=index, **self.choose(mode, team_id, original, country_id=country_id))
                for index, original in enumerate(originals)]

    def selected_payload(self, card_id):
        """Return a private existing definition; do not train or invent levels."""
        cid = exact_id(card_id)
        for candidate in self.by_person.get(cid & PERSON_MASK, ()):
            if candidate.card_id == cid:
                return copy.deepcopy(candidate.payload)
        raise ValueError('No approved alternate-card payload for this identity')
