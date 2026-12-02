"""Draw full-strength AI Division opponents without editing owned cards."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
import random

import club_store
import cup_cpu_lineup
import cup_opponent_bindings
import cup_runtime
from cup_service import CupError
import developed_preview
import match_protocol
import native_overall
import native_team_power
import official_weekly
from player_identity import lineup_person_id

MIN_TEAM_POWER = 3300
CPU_USER_ID_BASE = 1_759_100_000
# Keep a broad pool of elite cards for each of the native positions.
MIN_PLAYER_RATING = 99
DEVELOPMENT_FIELDS = ('parameters', 'level_info', '_developed_preview')


@dataclass(frozen=True)
class Candidate:
    person: int
    rating: int
    card: dict


@dataclass(frozen=True)
class RankedRole:
    candidates: tuple[Candidate, ...]
    negative_ratings: tuple[int, ...]
    strongest: tuple[Candidate, ...]


def _ratings(params):
    adjusted = native_team_power.player_parameters(params)
    for role, index in enumerate(cup_cpu_lineup.APTITUDE_INDEX):
        if params[index] != 2 or (params[0] == 0) != (role == 0):
            continue
        rating = native_overall.rating(adjusted, position=role)
        if rating >= MIN_PLAYER_RATING:
            yield role, rating


def _candidates(cards):
    by_role = defaultdict(list)
    for cid, card in cards.items():
        if not cup_cpu_lineup._valid_card(card, cid):
            continue
        # Develop just the fields needed for rating before copying a candidate's
        # complete wire metadata.
        development = {key: card[key] for key in DEVELOPMENT_FIELDS if key in card}
        developed = developed_preview.developed(development)
        if next(_ratings(developed['parameters']), None) is None:
            continue
        # The reply projection can correct an obsolete booster ID. Calculate
        # eligibility from the same stats that will reach the client.
        player = club_store.wire_player(dict(card, **developed), 'list')
        person = lineup_person_id(cid)
        for role, rating in _ratings(player['parameters']):
            by_role[role].append(Candidate(person, rating, player))
    return by_role


def _ranked_role(rows):
    ranked = tuple(sorted(rows, key=lambda row: -row.rating))
    strongest = {}
    for row in ranked:
        strongest.setdefault(row.person, row)
        # At most 22 other slots can occupy these people. Keeping the best
        # 23 distinct people per slot preserves the maximum-weight assignment.
        if len(strongest) == native_team_power.PLAYER_COUNT:
            break
    return RankedRole(ranked, tuple(-row.rating for row in ranked), tuple(strongest.values()))


def _strongest_fixed_roles(options):
    """Find a valid starting point with one card per person across all slots."""
    best = [{row.person: row for row in role.strongest} for role in options]
    people = sorted(set().union(*best))
    if len(people) < len(options):
        return None
    matrix = [[rows.get(person) for person in people] for rows in best]
    assignment = cup_cpu_lineup._maximum_assignment(
        [[row.rating if row else -1000 for row in slot] for slot in matrix])
    selected = [slot[column] for slot, column in zip(matrix, assignment)]
    return selected if all(selected) else None


def _randomize(strongest, options, rng):
    selected = list(strongest)
    ratings = [row.rating for row in selected]
    used = {row.person for row in selected}
    slots = list(range(len(selected)))
    rng.shuffle(slots)
    for index in slots:
        original = selected[index]
        used.remove(original.person)
        floor, ceiling = MIN_PLAYER_RATING, original.rating
        while floor < ceiling:
            middle = (floor + ceiling) // 2
            ratings[index] = middle
            if native_team_power.score(ratings) >= MIN_TEAM_POWER:
                ceiling = middle
            else:
                floor = middle + 1
        role = options[index]
        within_power = bisect_right(role.negative_ratings, -floor)
        selected[index] = rng.choice([row for row in role.candidates[:within_power] if row.person not in used])
        ratings[index] = selected[index].rating
        used.add(selected[index].person)
    return [row.card for row in selected]


def _payload_score(payload):
    """Recheck projected wire stats, including roster repair/projection."""
    formation = cup_cpu_lineup._geometry(payload)
    players = payload['player_list']
    ratings = []
    for index, player in enumerate(players):
        params = player['parameters']
        role = formation[index]['role'] if index < 11 else params[0]
        if (index < 11 and params[cup_cpu_lineup.APTITUDE_INDEX[role]] != 2):
            raise cup_opponent_bindings.BindingError('ai_starter_position_not_fully_proficient')
        ratings.append(native_team_power.player_rating(params, role))
    return native_team_power.score(ratings)


class DivisionOpponents:
    """Cache eligible definitions, not match rolls or any owned player copy."""

    def __init__(self, conn, *, get_card_pool=None):
        self.get_card_pool = get_card_pool or (lambda: cup_runtime._cpu_pool(conn))
        self.card_pool = None
        self.signature = None
        self.by_role = None
        self.ranked_roles = {}
        self.formation_plans = {}

    def _available(self):
        if self.card_pool is None:
            self.card_pool = self.get_card_pool()
            self.get_card_pool = None
        observed, cards = self.card_pool.snapshot()
        if self.signature != observed:
            self.by_role = _candidates(cards)
            self.signature = observed
            self.ranked_roles.clear()
            self.formation_plans.clear()
        return self.by_role

    def _role_options(self, by_role, role, *, reserve=False):
        key = (role, reserve)
        if key not in self.ranked_roles:
            rows = by_role.get(role, ())
            if reserve:
                # A substitute's native Team Power uses his own position.
                rows = (row for row in rows if row.card['parameters'][0] == role)
            self.ranked_roles[key] = _ranked_role(rows)
        return self.ranked_roles[key]

    def _formation_plan(self, roles, by_role):
        if roles not in self.formation_plans:
            starters = [self._role_options(by_role, role) for role in roles]
            reserves = [self._role_options(by_role, role, reserve=True) for role in cup_cpu_lineup.RESERVE_ROLES]
            options = starters + reserves
            strongest = _strongest_fixed_roles(options)
            can_play = strongest and native_team_power.score(row.rating for row in strongest) >= MIN_TEAM_POWER
            self.formation_plans[roles] = (tuple(strongest), options) if can_play else None
        return self.formation_plans[roles]

    def build(self, *, rng=None, division=None):
        rng = rng or random.Random()
        # x37: real club / national rosters first (417 official teams), so every division
        # opponent is a different real team with its own players. The elite mixed pool is
        # only the fallback when no real roster can be built.
        try:
            real = self._build_real(rng, division)
            if real is not None:
                return real
        except Exception:
            pass
        try:
            return self._build(rng)
        except (CupError, cup_opponent_bindings.BindingError, official_weekly.WeeklyDataError) as error:
            raise match_protocol.MatchError('ai_opponent_roster_unavailable') from error

    # Division band -> (min, max) team power of a real opponent (D10 easiest ... D1 hardest).
    REAL_BANDS = {10: (0, 2800), 9: (0, 2900), 8: (2200, 3000), 7: (2400, 3100), 6: (2500, 3200),
                  5: (2600, 9999), 4: (2700, 9999), 3: (2800, 9999), 2: (2900, 9999), 1: (3000, 9999)}
    REAL_TRIES = 8

    def _build_real(self, rng, division):
        teams = cup_runtime._official_bindings()['teams']
        ready = [int(key) for key, row in teams.items() if row.get('match_binding_ready')]
        if not ready:
            return None
        if self.card_pool is None:
            self.card_pool = self.get_card_pool()
            self.get_card_pool = None
        lo, hi = self.REAL_BANDS.get(division, (0, 9999)) if type(division) is int else (0, 9999)
        cache = self.__dict__.setdefault('real_powers', {})
        last = self.__dict__.get('real_last')
        fits = lambda power: power is not None and lo <= power <= hi
        known = [t for t in ready if fits(cache.get(t)) and t != last]
        unknown = [t for t in ready if t not in cache]
        rng.shuffle(known); rng.shuffle(unknown)
        candidates = known[:self.REAL_TRIES] + unknown[:self.REAL_TRIES]
        rng.shuffle(candidates)
        best = None
        for team in candidates:
            row = teams[str(team)]
            modes = row.get('allowed_modes') or []
            mode = 'UCL' if 'UCL' in modes else (modes[0] if modes else None)
            if mode is None:
                cache[team] = -1
                continue
            try:
                payload = cup_runtime._cpu_payload(mode, team, rng.getrandbits(64), pool=self.card_pool)
                power = _payload_score(payload)
            except Exception:
                cache[team] = -1
                continue
            cache[team] = power
            if fits(power):
                best = (payload, power, team, 0)
                break
            gap = lo - power if power < lo else power - hi
            if best is None or gap < best[3]:
                best = (payload, power, team, gap)
        if best is None:
            return None
        payload, power, team = best[:3]
        self.real_last = team
        payload['user_info'] = [dict(user_id=CPU_USER_ID_BASE + team,
                                     user_name=payload['team_data']['team_name'][:20],
                                     is_deleted='NO', platform='ANDROID')]
        return payload, power

    def _build(self, rng):
        teams = cup_runtime._official_bindings()['teams']
        base_teams = [int(key) for key, row in teams.items() if row['match_binding_ready']]
        if not base_teams:
            raise cup_opponent_bindings.BindingError('ai_opponent_base_teams_unavailable')
        team = rng.choice(base_teams)
        template = cup_runtime._cup_cpu_coach(None, team, teams[str(team)]['opponent'],
                                             rng.randrange(cup_runtime.CPU_STYLE_COUNT), new_lineup=True)

        by_role = self._available()
        geometries = list(cup_cpu_lineup.presets())
        rng.shuffle(geometries)
        for geometry in geometries:
            # Different layouts can require the same positions. Solve once in
            # position order, then put the starters back into native slot order.
            slot_order = sorted(range(len(geometry)), key=lambda slot: geometry[slot]['role'])
            roles = tuple(geometry[slot]['role'] for slot in slot_order)
            plan = self._formation_plan(roles, by_role)
            if plan is None:
                continue
            selected = _randomize(*plan, rng)
            for slot, card in zip(slot_order, selected[:len(geometry)]):
                selected[slot] = card
            payload = cup_cpu_lineup.project_squad(template, selected, team, geometry)
            power = _payload_score(payload)
            if power < MIN_TEAM_POWER:
                raise cup_opponent_bindings.BindingError('ai_opponent_below_minimum_team_power')
            # The stock division PREPARE uses the offline CPU user_info shape.
            payload['user_info'] = [dict(user_id=CPU_USER_ID_BASE + team,
                                         user_name=payload['team_data']['team_name'][:20],
                                         is_deleted='NO', platform='ANDROID')]
            return payload, power
        raise cup_opponent_bindings.BindingError('ai_opponent_below_minimum_team_power')
