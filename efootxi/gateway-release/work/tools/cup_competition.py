"""JSON-only competition rules for EURO 2024, World Cup 2026 and UCL 2026/27.

This module owns no players, currency, network routes or AI Division state.
Teams and verified competition metadata come from the caller. Scores are the
90-minute scores; extra_time contains additional goals, never the final total.
All mutations are prepared on a copy so rejected results leave saves intact.
"""
from __future__ import annotations

import collections
import copy
import hashlib
import itertools
import json
from pathlib import Path
import random


MODES = {'EURO': ('2024', 24), 'WORLD_CUP': ('2026', 48), 'UCL': ('2026/27', 36)}
EURO_THIRDS = {
    'ABCD': 'ADBC', 'ABCE': 'AEBC', 'ABCF': 'AFBC', 'ABDE': 'DEAB',
    'ABDF': 'DFAB', 'ABEF': 'EFBA', 'ACDE': 'EDCA', 'ACDF': 'FDCA',
    'ACEF': 'EFCA', 'ADEF': 'EFDA', 'BCDE': 'EDBC', 'BCDF': 'FDCB',
    'BCEF': 'FECB', 'BDEF': 'FEDB', 'CDEF': 'FEDC',
}
WC_THIRD_SLOTS = {'E': 'ABCDF', 'I': 'CDFGH', 'A': 'CEFHI', 'L': 'EHIJK',
                  'D': 'BEFIJ', 'G': 'AEHIJ', 'B': 'EFGIJ', 'K': 'DEIJL'}
WC_KNOCKOUT_ORDER = {
    'round_of_32': [(74,77),(73,75),(76,78),(79,80),(83,84),(81,82),(86,88),(85,87)],
    'round_of_16': [(89,90),(93,94),(91,92),(95,96)],
    'quarter_finals': [(97,98),(99,100)],
}
WC_KNOCKOUT_NUMBERS = dict(round_of_32=range(73,89), round_of_16=range(89,97),
                           quarter_finals=range(97,101), semi_finals=range(101,103),
                           medal_matches=range(103,105))


class CupError(ValueError):
    pass


class MissingTieBreak(CupError):
    """Official rank/lot or a required group shoot-out was not supplied."""


def _id(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and str(int(value)) == value:
        value = int(value)
    if type(value) is not int or value <= 0:
        raise CupError('invalid_team_identity')
    return value


def _rng(seed, context):
    return random.Random(hashlib.sha256(f'{seed}:{context}'.encode()).digest())


def _team_map(teams):
    out = {}
    for entry in teams:
        row = copy.deepcopy(entry) if isinstance(entry, dict) else {'id': entry}
        tid = _id(row.get('id'))
        if str(tid) in out:
            raise CupError('duplicate_team')
        row['id'] = tid
        out[str(tid)] = row
    return out


def validate_third_allocations(mode, matrix):
    """Validate all official combination slots, not merely a greedy matching."""
    if mode not in ('EURO', 'WORLD_CUP'):
        raise CupError('mode_has_no_best_third_place_allocation')
    letters, count = ('ABCDEF', 4) if mode == 'EURO' else ('ABCDEFGHIJKL', 8)
    slots = {'B': 'ADEF', 'C': 'DEF', 'E': 'ABCD', 'F': 'ABC'} if mode == 'EURO' else WC_THIRD_SLOTS
    expected = {''.join(c) for c in itertools.combinations(letters, count)}
    if not isinstance(matrix, dict) or set(matrix) != expected:
        raise CupError('incomplete_official_third_place_matrix')
    for key, assignment in matrix.items():
        if not isinstance(assignment, dict) or set(assignment) != set(slots):
            raise CupError('invalid_third_place_matrix_slots')
        if set(assignment.values()) != set(key) or len(set(assignment.values())) != count:
            raise CupError('third_place_matrix_repeats_or_loses_a_group')
        if any(group not in slots[winner] for winner, group in assignment.items()):
            raise CupError('third_place_matrix_forbidden_group')
    return copy.deepcopy(matrix)


def _default_thirds(mode):
    if mode == 'EURO':
        return {key: dict(zip('BCEF', values)) for key, values in EURO_THIRDS.items()}
    path = Path(__file__).resolve().parents[2]/'outputs/reference/cup-formats.json'
    if not path.is_file():
        raise CupError('missing_verified_world_cup_annex_c')
    data = json.loads(path.read_text('utf8'))
    return data.get('WORLD_CUP', {}).get('third_place_allocations', {})


def _match(state, *, stage, round, home, away, group=None, leg=1, legs=1,
           tie_id=None, first_leg_id=None, number=None, path_seed=None):
    mid = f'{stage}:{number}' if number is not None else f'{stage}:{round}:{len(state["matches"])+1}'
    out = dict(id=mid, stage=stage, round=round, home_team_id=_id(home), away_team_id=_id(away),
               group=group, leg=leg, legs=legs, tie_id=tie_id or mid,
               first_leg_id=first_leg_id, result=None,
               needs_extra_time=stage not in ('group', 'league') and leg == legs,
               aggregate=None, path_seed=path_seed)
    state['matches'].append(out)
    return out


def _groups(definition, teams, mode):
    groups = definition.get('groups')
    if groups is None:
        groups = collections.defaultdict(list)
        for row in teams.values():
            groups[row.get('group')].append(row['id'])
    expected = 'ABCDEF' if mode == 'EURO' else 'ABCDEFGHIJKL'
    if set(groups) != set(expected):
        raise CupError('wrong_group_count_or_identity')
    groups = {key: [_id(tid) for tid in groups[key]] for key in expected}
    flat = [tid for roster in groups.values() for tid in roster]
    if any(len(roster) != 4 for roster in groups.values()) or len(set(flat)) != len(flat):
        raise CupError('groups_require_four_distinct_teams_each')
    if set(map(str, flat)) != set(teams):
        raise CupError('group_membership_differs_from_participants')
    return groups


def validate_ucl_fixtures(teams, fixtures, *, draw_associations=None):
    """2026/27 Article 16/17 constraints, with no implicit association waiver."""
    teams = teams if isinstance(teams, dict) else _team_map(teams)
    if len(teams) != 36 or len(fixtures) != 144:
        raise CupError('ucl_requires_36_teams_144_league_matches')
    pots = collections.Counter(row.get('pot') for row in teams.values())
    if pots != {1: 9, 2: 9, 3: 9, 4: 9}:
        raise CupError('ucl_requires_four_pots_of_nine')
    if any(not row.get('association') for row in teams.values()):
        raise CupError('missing_club_association')
    if draw_associations is not None and (
            not isinstance(draw_associations, dict) or set(draw_associations) != set(teams)
            or any(not isinstance(value, str) or not value for value in draw_associations.values())):
        raise CupError('invalid_inherited_draw_associations')
    associations = draw_associations or {key: row['association'] for key, row in teams.items()}
    encounters = set()
    opponents = collections.defaultdict(set)
    homes = collections.Counter()
    by_pot = collections.defaultdict(collections.Counter)
    by_association = collections.defaultdict(collections.Counter)
    rounds = collections.defaultdict(list)
    normalized = []
    for row in fixtures:
        day = row.get('round')
        if type(day) is not int or not 1 <= day <= 8:
            raise CupError('invalid_ucl_matchday')
        home, away = _id(row.get('home_team_id')), _id(row.get('away_team_id'))
        if str(home) not in teams or str(away) not in teams or home == away:
            raise CupError('invalid_ucl_opponents')
        pair = frozenset((home, away))
        if pair in encounters:
            raise CupError('ucl_repeated_opponent')
        encounters.add(pair)
        rounds[day].extend((home, away))
        for own, other, side in ((home, away, 'home'), (away, home, 'away')):
            opponents[own].add(other)
            by_pot[own][(teams[str(other)]['pot'], side)] += 1
            association = associations[str(other)]
            if association == associations[str(own)]:
                raise CupError('ucl_same_association_opponent')
            by_association[own][association] += 1
        homes[home] += 1
        normalized.append(dict(round=day, home_team_id=home, away_team_id=away))
    required = {(pot, side): 1 for pot in range(1, 5) for side in ('home', 'away')}
    if set(rounds) != set(range(1, 9)) or any(len(ids) != 36 or len(set(ids)) != 36 for ids in rounds.values()):
        raise CupError('ucl_matchday_must_use_each_team_once')
    for key in teams:
        tid = int(key)
        if len(opponents[tid]) != 8 or homes[tid] != 4 or by_pot[tid] != required:
            raise CupError('ucl_opponent_pot_or_venue_quota')
        if max(by_association[tid].values(), default=0) > 2:
            raise CupError('ucl_excess_opponents_from_one_association')
    return sorted(normalized, key=lambda row: (row['round'], row['home_team_id'], row['away_team_id']))


def generate_ucl_draw(teams, seed=0, *, attempts=300):
    """Deterministic pot/association-compliant draw and eight full matchdays.

    Draw authority is the game's local draw, not UEFA's actual season draw.
    Article 17.02 venue-sequence preferences are reported separately; the draw
    never silently waives the mandatory opponent/pot/association constraints.
    """
    teams = _team_map(teams)
    pots = [[row['id'] for row in teams.values() if row.get('pot') == pot] for pot in range(1, 5)]
    if len(teams) != 36 or any(len(pot) != 9 for pot in pots):
        raise CupError('ucl_requires_four_pots_of_nine')
    if any(not row.get('association') for row in teams.values()):
        raise CupError('missing_club_association')
    if type(attempts) is not int or not 1 <= attempts <= 1000:
        raise CupError('invalid_draw_attempt_budget')
    rng = _rng(seed, 'league_draw')
    remaining_nodes = 250000
    for _ in range(attempts):
        if remaining_nodes <= 0:
            break
        edges = []
        associations = collections.defaultdict(collections.Counter)
        used = set()
        tasks = [(i, i) for i in range(4)] + [(i, j) for i in range(4) for j in range(4) if i != j]
        rng.shuffle(tasks)
        failed = False
        for p, q in tasks:
            pending = list(pots[p]); available = set(pots[q]); assignment = []

            def options(home):
                return [away for away in sorted(available) if home != away
                        and frozenset((home, away)) not in used
                        and teams[str(home)]['association'] != teams[str(away)]['association']
                        and associations[home][teams[str(away)]['association']] < 2
                        and associations[away][teams[str(home)]['association']] < 2]

            def match_pot():
                nonlocal remaining_nodes
                remaining_nodes -= 1
                if remaining_nodes <= 0:
                    return False
                if not pending:
                    return True
                home = min(pending, key=lambda tid: (len(options(tid)), tid))
                choices = options(home); rng.shuffle(choices); pending.remove(home)
                for away in choices:
                    pair = frozenset((home, away)); used.add(pair); available.remove(away)
                    associations[home][teams[str(away)]['association']] += 1
                    associations[away][teams[str(home)]['association']] += 1
                    assignment.append((home, away))
                    if match_pot():
                        return True
                    assignment.pop(); available.add(away); used.remove(pair)
                    associations[home][teams[str(away)]['association']] -= 1
                    associations[away][teams[str(home)]['association']] -= 1
                pending.append(home)
                return False

            if not match_pot():
                failed = True; break
            edges.extend(assignment)
        if failed:
            continue
        # Color the 8-regular undirected graph by finding perfect matchings.
        # The final 2-regular remainder is usable iff each cycle has even length.
        adjacency = collections.defaultdict(set)
        for home, away in edges:
            adjacency[home].add(away); adjacency[away].add(home)
        for _schedule_attempt in range(100):
            if remaining_nodes <= 0:
                break
            remaining = {tid: set(neighbors) for tid, neighbors in adjacency.items()}
            schedule = []
            for day in range(1, 7):
                pending = set(remaining); pairs = []

                def matching():
                    nonlocal remaining_nodes
                    remaining_nodes -= 1
                    if remaining_nodes <= 0:
                        return False
                    if not pending:
                        return True
                    own = min(pending, key=lambda tid: (len(remaining[tid] & pending), tid))
                    choices = sorted(remaining[own] & pending); rng.shuffle(choices)
                    pending.remove(own)
                    for other in choices:
                        if other not in pending:
                            continue
                        pending.remove(other); pairs.append((own, other))
                        if matching():
                            return True
                        pairs.pop(); pending.add(other)
                    pending.add(own)
                    return False

                if not matching():
                    break
                for own, other in pairs:
                    remaining[own].remove(other); remaining[other].remove(own)
                schedule.append(pairs)
            if len(schedule) != 6:
                continue
            last = [[], []]; seen = set(); valid = True
            for start in sorted(remaining):
                if start in seen:
                    continue
                cycle = [start]; previous = None; current = start
                while True:
                    choices = sorted(remaining[current] - ({previous} if previous is not None else set()))
                    following = choices[0]
                    if following == start:
                        break
                    cycle.append(following); previous, current = current, following
                seen.update(cycle)
                if len(cycle) % 2:
                    valid = False; break
                for index, own in enumerate(cycle):
                    last[index % 2].append((own, cycle[(index+1) % len(cycle)]))
            if not valid:
                continue
            directed = {frozenset(pair): pair for pair in edges}
            out = []
            for day, pairs in enumerate(schedule+last, 1):
                for pair in pairs:
                    home, away = directed[frozenset(pair)]
                    out.append(dict(round=day, home_team_id=home, away_team_id=away))
            return validate_ucl_fixtures(teams, out)
    raise CupError('no_compliant_ucl_draw_found_within_budget')


def create(definition, teams, user_team_id, seed=0):
    definition = copy.deepcopy(definition)
    mode = definition.get('mode')
    if mode not in MODES:
        raise CupError('unknown_competition_mode')
    edition, count = MODES[mode]
    if definition.get('edition', edition) != edition:
        raise CupError('unsupported_competition_edition')
    team_map = _team_map(teams)
    user_team_id = _id(user_team_id)
    if len(team_map) != count or str(user_team_id) not in team_map:
        raise CupError('incorrect_participant_count_or_user_team')
    state = dict(schema=1, mode=mode, edition=edition, teams=team_map,
                 user_team_id=user_team_id, seed=str(seed), matches=[], phase='league' if mode == 'UCL' else 'group',
                 definition=definition, receipts={}, champion_team_id=None,
                 runner_up_team_id=None, champion_claimed=False, lot_draws={})
    if mode == 'UCL':
        fixtures = definition.get('league_fixtures')
        if fixtures is None:
            fixtures = generate_ucl_draw(list(team_map.values()), seed)
        fixtures = validate_ucl_fixtures(team_map, fixtures, draw_associations=definition.get('draw_associations'))
        state['definition']['league_fixtures'] = fixtures
        state['venue_sequence_derogation_required'] = _venue_sequence_derogation(fixtures)
        for index, row in enumerate(fixtures, 1):
            _match(state, stage='league', round=row['round'], home=row['home_team_id'], away=row['away_team_id'], number=index)
    else:
        state['groups'] = _groups(definition, team_map, mode)
        matrix = definition.get('third_place_allocations')
        state['third_place_allocations'] = validate_third_allocations(mode, matrix if matrix is not None else _default_thirds(mode))
        pairs = [((0, 1), (2, 3)), ((0, 2), (3, 1)), ((3, 0), (1, 2))]
        for day, games in enumerate(pairs, 1):
            for group, ids in state['groups'].items():
                for a, b in games:
                    _match(state, stage='group', round=day, home=ids[a], away=ids[b], group=group)
    return state


def _venue_sequence_derogation(fixtures):
    sides = collections.defaultdict(dict)
    for row in fixtures:
        sides[row['home_team_id']][row['round']] = 'H'
        sides[row['away_team_id']][row['round']] = 'A'
    return any((pattern := ''.join(days[index] for index in range(1, 9)))[:2] in ('HH', 'AA')
               or pattern[-2:] in ('HH', 'AA') or 'HHH' in pattern or 'AAA' in pattern
               for days in sides.values())


def replace_team(state, target_team_id, replacement, *, eligible_team_ids):
    """Replace one pre-entry seat; the caller supplies the verified region pool."""
    target = _id(target_team_id)
    candidate = copy.deepcopy(replacement) if isinstance(replacement, dict) else {'id': replacement}
    incoming = _id(candidate.get('id'))
    if str(target) not in state['teams'] or incoming not in {_id(tid) for tid in eligible_team_ids}:
        raise CupError('replacement_outside_verified_competition_pool')
    if incoming != target and str(incoming) in state['teams']:
        raise CupError('replacement_already_participates')
    if any(match['result'] is not None for match in state['matches']):
        raise CupError('cannot_replace_after_competition_started')
    if incoming == target:
        return state
    trial = copy.deepcopy(state)
    old = trial['teams'].pop(str(target))
    candidate['id'] = incoming
    for key in ('pot', 'group'):
        if key in old:
            candidate[key] = old[key]
    trial['teams'][str(incoming)] = candidate
    if trial['definition'].get('draw_associations') is not None:
        draw = trial['definition']['draw_associations']
        draw[str(incoming)] = draw.pop(str(target))
    for match in trial['matches']:
        for key in ('home_team_id', 'away_team_id'):
            if match[key] == target:
                match[key] = incoming
    if trial['user_team_id'] == target:
        trial['user_team_id'] = incoming
    if trial['mode'] == 'UCL':
        fixtures = [{key: match[key] for key in ('round', 'home_team_id', 'away_team_id')} for match in trial['matches']]
        # The user's custom replacement inherits one exact seat and schedule.
        # Its new association can conflict with the *original* official draw;
        # record that explicit exception instead of redrawing everybody else.
        try:
            validate_ucl_fixtures(trial['teams'], fixtures)
        except CupError as exc:
            if str(exc) not in ('ucl_same_association_opponent', 'ucl_excess_opponents_from_one_association'):
                raise
            exception = dict(original_team_id=old.get('original_template_team_id', target),
                             original_association=old.get('original_template_association', old.get('association')),
                             replacement_team_id=incoming, replacement_association=candidate.get('association'),
                             reason=str(exc), schedule_preserved=True)
            trial['replacement_draw_exception'] = exception
            trial.setdefault('replacement_draw_exceptions', []).append(exception)
        candidate['original_template_team_id'] = old.get('original_template_team_id', target)
        candidate['original_template_association'] = old.get('original_template_association', old.get('association'))
        trial['definition']['league_fixtures'] = fixtures
        trial['venue_sequence_derogation_required'] = _venue_sequence_derogation(fixtures)
    else:
        for key, ids in trial['groups'].items():
            trial['groups'][key] = [incoming if tid == target else tid for tid in ids]
        trial['definition']['groups'] = copy.deepcopy(trial['groups'])
    state.clear(); state.update(trial)
    return state


def fixture_points(match):
    """Return home/away table points for a settled league or group fixture."""
    result = match['result']
    if result is None or match['stage'] not in ('group', 'league'):
        return None
    home, away = result['home_goals'], result['away_goals']
    return (3, 0) if home > away else (0, 3) if away > home else (1, 1)


def _statistics(state, ids, matches=None):
    rows = {tid: dict(team_id=tid, played=0, points=0, goals_for=0, goals_against=0,
                     goal_difference=0, wins=0, away_goals=0, away_wins=0, discipline_points=0) for tid in ids}
    for match in matches if matches is not None else state['matches']:
        points = fixture_points(match)
        if points is None:
            continue
        home, away = match['home_team_id'], match['away_team_id']
        if home not in rows or away not in rows:
            continue
        result = match['result']; a, b = result['home_goals'], result['away_goals']
        for index, (tid, gf, ga) in enumerate(((home, a, b), (away, b, a))):
            row = rows[tid]; row['played'] += 1; row['goals_for'] += gf; row['goals_against'] += ga
            row['goal_difference'] += gf-ga; row['discipline_points'] += result['discipline'][index]
            row['points'] += points[index]
            row['wins'] += int(gf > ga)
        rows[away]['away_goals'] += b; rows[away]['away_wins'] += int(b > a)
    return rows


def _partition(ids, key):
    buckets = collections.defaultdict(list)
    for tid in ids:
        buckets[key(tid)].append(tid)
    return [buckets[value] for value in sorted(buckets)]


def _metadata_key(state, tid, *, third=False):
    row = state['teams'][str(tid)]
    mode = state['mode']
    if mode == 'WORLD_CUP':
        history = row.get('fifa_rank_history')
        if not isinstance(history, list) or not history or any(type(value) is not int or value <= 0 for value in history):
            raise MissingTieBreak('missing_official_fifa_ranking_history')
        return tuple(history)
    if mode == 'UCL':
        coefficient = row.get('coefficient')
        if type(coefficient) not in (int, float):
            raise MissingTieBreak('missing_official_club_coefficient')
        history = row.get('coefficient_history') or []
        rank = row.get('coefficient_rank')
        return (-coefficient, *(-value for value in history), rank if type(rank) is int else 2**31)
    rank = row.get('qualifying_rank')
    if type(rank) is not int or rank <= 0:
        raise MissingTieBreak('missing_official_euro_qualifying_rank')
    return (rank,)


def _rank_last(state, tied, *, context, strict):
    if len(tied) < 2:
        return tied
    if state['mode'] == 'EURO' and any(state['teams'][str(tid)].get('host') is True for tid in tied):
        # Article 20.01(h): Germany has no qualifying rank. A persisted seed
        # reproduces the local drawing of lots, never a team-ID winner.
        result = list(tied); _rng(state['seed'], 'lot:'+context).shuffle(result)
        return result
    try:
        parts = _partition(tied, lambda tid: _metadata_key(state, tid))
    except MissingTieBreak:
        if strict:
            raise
        return tied
    if strict and any(len(part) > 1 for part in parts):
        raise MissingTieBreak('official_ranking_still_equal')
    return [tid for part in parts for tid in part]


def _rank_group(state, group, *, strict):
    ids = state['groups'][group]
    matches = [match for match in state['matches'] if match['stage'] == 'group' and match['group'] == group]
    stats = _statistics(state, ids, matches)

    def fallback(tied):
        # EURO Article 20.02 requires a shoot-out in this specific last-round
        # two-team tie, before the disciplinary/qualifying-rank fallback.
        if state['mode'] == 'EURO' and len(tied) == 2 and all(stats[tid]['played'] == 3 for tid in ids):
            a, b = tied
            final = next((m for m in matches if m['round'] == 3 and {m['home_team_id'], m['away_team_id']} == set(tied)), None)
            same = all(stats[a][key] == stats[b][key] for key in ('points', 'goals_for', 'goals_against'))
            no_other = all(stats[tid]['points'] != stats[a]['points'] for tid in ids if tid not in tied)
            if final and same and no_other and final['result']['home_goals'] == final['result']['away_goals']:
                penalties = final['result'].get('penalties')
                if not penalties:
                    if strict:
                        raise MissingTieBreak('euro_last_group_match_requires_penalties:'+final['id'])
                else:
                    winner = final['home_team_id'] if penalties[0] > penalties[1] else final['away_team_id']
                    return [winner, b if winner == a else a]
        parts = _partition(tied, lambda tid: (-stats[tid]['goal_difference'], -stats[tid]['goals_for'], stats[tid]['discipline_points']))
        return [tid for part in parts for tid in _rank_last(state, part, context='group:'+group, strict=strict)]

    def mini_rank(tied):
        if len(tied) < 2:
            return tied
        mini = _statistics(state, tied, matches)
        parts = _partition(tied, lambda tid: (-mini[tid]['points'], -mini[tid]['goal_difference'], -mini[tid]['goals_for']))
        if len(parts) == 1:
            return fallback(tied)
        # EURO 20.01(d) expressly repeats the mini-table for a remaining
        # subset. FIFA's 2026 published step-one/step-two procedure moves
        # remaining ties to the overall group criteria instead.
        return [tid for part in parts for tid in
                (mini_rank(part) if state['mode'] == 'EURO' and len(part) > 1 else fallback(part))]

    parts = _partition(ids, lambda tid: -stats[tid]['points'])
    order = [tid for part in parts for tid in mini_rank(part)]
    return [dict(rank=index+1, ranking_provisional=not strict, **stats[tid]) for index, tid in enumerate(order)]


def standings(state, group=None, *, strict=False):
    if state['mode'] != 'UCL':
        if group is not None:
            if group not in state['groups']:
                raise CupError('unknown_group')
            return _rank_group(state, group, strict=strict)
        return {key: _rank_group(state, key, strict=strict) for key in state['groups']}
    if group is not None:
        raise CupError('ucl_has_one_league_ranking')
    ids = [row['id'] for row in state['teams'].values()]
    stats = _statistics(state, ids)
    opponents = collections.defaultdict(list)
    for match in state['matches']:
        if match['stage'] == 'league':
            opponents[match['home_team_id']].append(match['away_team_id'])
            opponents[match['away_team_id']].append(match['home_team_id'])

    def key(tid):
        row = stats[tid]; other = [stats[oid] for oid in opponents[tid]]
        return (-row['points'], -row['goal_difference'], -row['goals_for'], -row['away_goals'],
                -row['wins'], -row['away_wins'], -sum(item['points'] for item in other),
                -sum(item['goal_difference'] for item in other), -sum(item['goals_for'] for item in other),
                row['discipline_points'])
    parts = _partition(ids, key)
    order = [tid for part in parts for tid in _rank_last(state, part, context='league', strict=strict)]
    return [dict(rank=index+1, ranking_provisional=not strict, **stats[tid]) for index, tid in enumerate(order)]


def third_place_standings(state, *, strict=False):
    if state['mode'] == 'UCL':
        raise CupError('ucl_has_no_group_thirds')
    thirds = [(group, _rank_group(state, group, strict=strict)[2]) for group in state['groups']]
    by_id = {row['team_id']: (group, row) for group, row in thirds}
    ids = list(by_id)

    def key(tid):
        row = by_id[tid][1]
        values = (-row['points'], -row['goal_difference'], -row['goals_for'])
        if state['mode'] == 'EURO':
            values += (-row['wins'],)
        return values+(row['discipline_points'],)
    parts = _partition(ids, key)
    order = [tid for part in parts for tid in _rank_last(state, part, context='best_thirds', strict=strict)]
    return [dict(by_id[tid][1], third_rank=index+1, group=by_id[tid][0]) for index, tid in enumerate(order)]


def _tie(state, stage, index, home_first, home_second, *, seed=None):
    first = _match(state, stage=stage, round=1, home=home_first, away=home_second,
                   leg=1, legs=2, tie_id=f'{stage}:tie:{index}', number=f'{index}:1', path_seed=seed)
    _match(state, stage=stage, round=2, home=home_second, away=home_first,
           leg=2, legs=2, tie_id=first['tie_id'], first_leg_id=first['id'], number=f'{index}:2', path_seed=seed)


def group_knockout_slots(mode, allocation=None):
    """Return group finish positions in the official first-round bracket order.

    An unallocated third-place position has an empty group suffix.
    """
    def third(opponent_group):
        return '3'+allocation[opponent_group] if allocation is not None else '3'

    if mode == 'EURO':
        return [('1B', third('B')), ('1A', '2C'), ('1F', third('F')), ('2D', '2E'),
                ('1E', third('E')), ('1D', '2F'), ('1C', third('C')), ('2A', '2B')]
    return [('2A', '2B'), ('1E', third('E')), ('1F', '2C'), ('1C', '2F'),
            ('1I', third('I')), ('2E', '2I'), ('1A', third('A')), ('1L', third('L')),
            ('1D', third('D')), ('1G', third('G')), ('2K', '2L'), ('1H', '2J'),
            ('1B', third('B')), ('1J', '2H'), ('1K', third('K')), ('2D', '2G')]


def _group_knockout(state):
    table = standings(state, strict=True)
    euro = state['mode'] == 'EURO'
    thirds = third_place_standings(state, strict=True)[:4 if euro else 8]
    combination = ''.join(sorted(row['group'] for row in thirds))
    allocation = state['third_place_allocations'][combination]
    pairs = group_knockout_slots(state['mode'], allocation)
    stage = 'round_of_16' if euro else 'round_of_32'
    numbers = range(1, 9) if euro else WC_KNOCKOUT_NUMBERS[stage]

    def slot(value):
        return table[value[1]][int(value[0])-1]['team_id']

    state['qualification'] = dict(group_rankings=table, third_place_rankings=thirds,
                                  third_place_combination=combination, third_place_assignment=allocation)
    state['phase'] = stage
    for number, (a, b) in zip(numbers, pairs):
        _match(state, stage=stage, round=1, home=slot(a), away=slot(b), number=number)


def _ucl_playoffs(state):
    ranked = [row['team_id'] for row in standings(state, strict=True)]
    state['league_ranking'] = ranked
    rng = _rng(state['seed'], 'knockout_draw')
    paths = {}
    for seeds, lower, destination in (((9, 10), (23, 24), (7, 8)), ((11, 12), (21, 22), (5, 6)),
                                       ((13, 14), (19, 20), (3, 4)), ((15, 16), (17, 18), (1, 2))):
        seeded = [ranked[i-1] for i in seeds]
        unseeded = [ranked[i-1] for i in lower]; rng.shuffle(unseeded)
        top = list(destination); rng.shuffle(top)
        for own, other, path in zip(seeded, unseeded, top):
            index = len(paths)+1
            paths[str(index)] = path
            _tie(state, 'playoffs', index, other, own, seed=path)
    state['playoff_paths'] = paths
    state['phase'] = 'playoffs'


def _completed_stage(state):
    return [match for match in state['matches'] if match['stage'] == state['phase']]


def _winners(state):
    matches = _completed_stage(state)
    return [match for match in matches if match['leg'] == match['legs']]


def _advance(state):
    current = _completed_stage(state)
    if not current or any(match['result'] is None for match in current):
        return
    phase, mode = state['phase'], state['mode']
    if phase == 'group':
        _group_knockout(state); return
    if phase == 'league':
        _ucl_playoffs(state); return
    winners = _winners(state)
    if phase == 'playoffs':
        ranking = state['league_ranking']
        entrants = {match['path_seed']: match['result']['winner_team_id'] for match in winners}
        rng = _rng(state['seed'], 'round_of_16_draw')
        seed_pairs = [[1, 2], [7, 8], [3, 4], [5, 6]]
        for pair in seed_pairs:
            rng.shuffle(pair)
        lanes = [pair[0] for pair in seed_pairs]+[pair[1] for pair in seed_pairs]
        state['round_of_16_lanes'] = lanes
        for index, rank in enumerate(lanes, 1):
            _tie(state, 'round_of_16', index, entrants[rank], ranking[rank-1], seed=rank)
        state['phase'] = 'round_of_16'; return
    if phase == 'final':
        final = winners[0]
        state['champion_team_id'] = final['result']['winner_team_id']
        state['runner_up_team_id'] = final['away_team_id'] if state['champion_team_id'] == final['home_team_id'] else final['home_team_id']
        state['phase'] = 'complete'; return
    if phase == 'third_place':
        # The final and third-place match share one terminal stage, so this
        # branch is only for a deliberately explicit caller migration.
        raise CupError('unexpected_separate_third_place_stage')
    if phase == 'medal_matches':
        final = next(match for match in winners if match['id'] == 'medal_matches:104')
        bronze = next(match for match in winners if match['id'] == 'medal_matches:103')
        state['champion_team_id'] = final['result']['winner_team_id']
        state['runner_up_team_id'] = final['away_team_id'] if state['champion_team_id'] == final['home_team_id'] else final['home_team_id']
        state['third_place_team_id'] = bronze['result']['winner_team_id']
        state['phase'] = 'complete'; return
    following = {'round_of_32': 'round_of_16', 'round_of_16': 'quarter_finals',
                 'quarter_finals': 'semi_finals', 'semi_finals': 'final'}[phase]
    pairs = [(winners[i], winners[i+1]) for i in range(0, len(winners), 2)]
    numbers = None
    if mode == 'WORLD_CUP':
        by_number = {int(match['id'].split(':')[-1]): match for match in winners}
        if phase in WC_KNOCKOUT_ORDER:
            pairs = [(by_number[a], by_number[b]) for a, b in WC_KNOCKOUT_ORDER[phase]]
        numbers = WC_KNOCKOUT_NUMBERS.get(following)
        if phase == 'semi_finals':
            first, second = winners
            def loser(match):
                return match['away_team_id'] if match['result']['winner_team_id'] == match['home_team_id'] else match['home_team_id']
            state['phase'] = 'medal_matches'
            _match(state, stage='medal_matches', round=1, home=loser(first), away=loser(second), number=103)
            _match(state, stage='medal_matches', round=1, home=first['result']['winner_team_id'], away=second['result']['winner_team_id'], number=104)
            return
    for index, (first, second) in enumerate(pairs, 1):
        a, b = first['result']['winner_team_id'], second['result']['winner_team_id']
        if mode == 'UCL' and following != 'final':
            # Higher seeded bracket path keeps second-leg home advantage,
            # including when an earlier upset replaces the original seed.
            first_seed, second_seed = first['path_seed'], second['path_seed']
            home_second, home_first = (a, b) if first_seed < second_seed else (b, a)
            _tie(state, following, index, home_first, home_second, seed=min(first_seed, second_seed))
        else:
            _match(state, stage=following, round=1, home=a, away=b,
                   number=(list(numbers)[index-1] if numbers is not None else index))
    state['phase'] = following


def resume_completed_stage(state):
    """Resume a saved stage whose scores were stored before its next draw."""
    phase = state['phase']
    matches = state['matches']
    if (phase == 'complete' or not matches or matches[-1]['stage'] != phase
            or any(row['stage'] == phase and row['result'] is None for row in matches)):
        return
    trial = dict(state, matches=list(matches))
    _advance(trial)
    state.update(trial)


def _find(state, match_id):
    match = next((item for item in state['matches'] if item['id'] == match_id), None)
    if match is None:
        raise CupError('unknown_competition_match')
    return match


def group_penalty_context(state, match_id):
    """Whether a drawn EURO last group fixture must go directly to penalties.

    Only frozen AI regulation scores may stand in for the other last-round
    fixture before it is submitted. The user's result is never projected.
    """
    target = _find(state, match_id)
    if state['mode'] != 'EURO' or target['stage'] != 'group' or target['round'] != 3:
        return False
    ids = state['groups'][target['group']]
    pair = {target['home_team_id'], target['away_team_id']}
    matches = []
    frozen = state.get('_frozen_ai_results', {})
    for item in state['matches']:
        if item['stage'] != 'group' or item['group'] != target['group'] or item['id'] == match_id:
            continue
        row = copy.deepcopy(item)
        if row['result'] is None and row['id'] in frozen and state['user_team_id'] not in (
                row['home_team_id'], row['away_team_id']):
            row['result'] = dict(frozen[row['id']], discipline=frozen[row['id']].get('discipline', [0, 0]))
        matches.append(row)
    stats = _statistics(state, ids, matches)
    home, away = (stats[tid] for tid in (target['home_team_id'], target['away_team_id']))
    if (home['played'] != 2 or away['played'] != 2
            or any(stats[tid]['played'] != 3 for tid in ids if tid not in pair)
            or any(home[key] != away[key] for key in ('points', 'goals_for', 'goals_against'))):
        return False
    drawn_points = home['points']+1
    return all(stats[tid]['points'] != drawn_points for tid in ids if tid not in pair)


def match_context(state, match_id):
    match = copy.deepcopy(_find(state, match_id))
    if match['first_leg_id']:
        first = _find(state, match['first_leg_id'])
        if first['result'] is not None:
            match['aggregate'] = dict(home_goals=first['result']['away_goals'], away_goals=first['result']['home_goals'])
    match['direct_group_penalties'] = group_penalty_context(state, match_id)
    return match


def next_match(state, team_id=None):
    if state['phase'] == 'complete':
        return None
    pending = [match for match in _completed_stage(state) if match['result'] is None]
    if not pending:
        return None
    day = min(match['round'] for match in pending)
    eligible = [match for match in pending if match['round'] == day]
    if team_id is not None:
        tid = _id(team_id)
        eligible = [match for match in eligible if tid in (match['home_team_id'], match['away_team_id'])]
    return match_context(state, eligible[0]['id']) if eligible else None


def knockout_elimination(state):
    """Find the deciding loss that ended the user's knockout run."""
    if not state:
        return None
    team = state['user_team_id']
    for match in reversed(state['matches']):
        stage = match['stage']
        if stage in ('group', 'league') or (stage == 'semi_finals' and state['mode'] == 'WORLD_CUP'):
            continue
        if team not in (match['home_team_id'], match['away_team_id']) or match['leg'] != match['legs']:
            continue
        winner = (match['result'] or {}).get('winner_team_id')
        if winner is not None and winner != team:
            return match
    return None


def qualified_for_knockout(state):
    """Return None until the first-stage rankings and draw are final."""
    team = state['user_team_id']
    if state.get('mode') == 'UCL':
        ranking = state.get('league_ranking')
        return team in ranking[:24] if ranking else None
    qualification = state.get('qualification')
    if not qualification:
        return None
    return (any(team == row['team_id'] for table in qualification['group_rankings'].values()
                for row in table[:2])
            or any(team == row['team_id'] for row in qualification['third_place_rankings']))


def elimination_fixture(state):
    """Identify the last user fixture of a run that cannot progress further."""
    if not state:
        return None
    if qualified_for_knockout(state) is False:
        team = state['user_team_id']
        return next((match for match in reversed(state['matches'])
                     if match['stage'] in ('group', 'league') and match['result'] is not None
                     and team in (match['home_team_id'], match['away_team_id'])), None)
    return knockout_elimination(state)


def can_restart(state):
    return bool(state and (state['phase'] == 'complete' or elimination_fixture(state)))


def _pair(value, name, *, tied=False):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 2 or any(type(x) is not int or x < 0 or x > 100 for x in value):
        raise CupError('invalid_'+name)
    if not tied and value[0] == value[1]:
        raise CupError(name+'_cannot_be_tied')
    return list(value)


def submit_result(state, match_id, home_goals, away_goals, *, extra_time=None,
                  penalties=None, discipline=(0, 0), receipt=None):
    goals = _pair((home_goals, away_goals), 'regulation_score', tied=True)
    extra = _pair(extra_time, 'extra_time_score', tied=True)
    penalty = _pair(penalties, 'penalties')
    costs = _pair(discipline, 'discipline', tied=True)
    if costs is None:
        raise CupError('invalid_discipline')
    if receipt is not None and (not isinstance(receipt, str) or not receipt or len(receipt) > 256):
        raise CupError('invalid_result_receipt')
    result = dict(home_goals=goals[0], away_goals=goals[1], extra_time=extra, penalties=penalty, discipline=costs)
    identity = json.dumps([match_id, result], sort_keys=True, separators=(',', ':'))
    if receipt is not None and receipt in state['receipts'] and state['receipts'][receipt] != identity:
        raise CupError('result_receipt_conflict')
    match = _find(state, match_id)
    if match['result'] is not None:
        old = {key: match['result'][key] for key in result}
        if old != result:
            raise CupError('completed_match_result_conflict')
        if receipt is not None and receipt not in state['receipts']:
            state['receipts'][receipt] = identity
        return copy.deepcopy(match['result'])
    if match['stage'] != state['phase']:
        raise CupError('match_is_not_in_active_stage')
    earliest = min(item['round'] for item in _completed_stage(state) if item['result'] is None)
    if match['round'] != earliest:
        raise CupError('cannot_skip_a_matchday_or_first_leg')
    # Ranking and advancement only read existing rows and append newly drawn
    # fixtures. Stage the changed row and receipt without copying all rosters
    # and prior statistics for every automatic fixture.
    target = dict(match)
    matches = [target if row is match else row for row in state['matches']]
    trial = dict(state, matches=matches, receipts=dict(state['receipts']))
    if target['stage'] in ('group', 'league'):
        direct = group_penalty_context(trial, match_id) and goals[0] == goals[1]
        if extra is not None or penalty is not None and not direct:
            raise CupError('group_or_league_cannot_have_extra_time_or_knockout_penalties')
        if direct and penalty is None:
            raise CupError('euro_last_group_match_requires_penalties:'+match_id)
        result['winner_team_id'] = target['home_team_id'] if goals[0] > goals[1] else target['away_team_id'] if goals[1] > goals[0] else None
    else:
        totals = list(goals)
        if target['legs'] == 2 and target['leg'] == 1:
            if extra is not None or penalty is not None:
                raise CupError('first_leg_cannot_decide_aggregate_tie')
            result['winner_team_id'] = None
        else:
            if target['first_leg_id']:
                first = _find(trial, target['first_leg_id'])
                if first['result'] is None:
                    raise CupError('missing_first_leg_result')
                totals[0] += first['result']['away_goals']; totals[1] += first['result']['home_goals']
            if totals[0] != totals[1]:
                if extra is not None or penalty is not None:
                    raise CupError('extra_time_or_penalties_without_tied_aggregate')
            else:
                if extra is None:
                    raise CupError('tied_knockout_requires_extra_time_score')
                totals = [totals[index]+extra[index] for index in (0, 1)]
                if totals[0] == totals[1] and penalty is None:
                    raise CupError('tied_extra_time_requires_penalties')
                if totals[0] != totals[1] and penalty is not None:
                    raise CupError('penalties_without_tied_extra_time')
            winner_home = totals[0] > totals[1] if totals[0] != totals[1] else penalty[0] > penalty[1]
            result['winner_team_id'] = target['home_team_id'] if winner_home else target['away_team_id']
            result['aggregate'] = dict(home_goals=totals[0], away_goals=totals[1])
    target['result'] = result
    if receipt is not None:
        trial['receipts'][receipt] = identity
    _advance(trial)
    state.clear(); state.update(trial)
    return copy.deepcopy(result)


def claim_champion(state):
    """One-shot settlement marker; the adapter applies its own rewards atomically."""
    if state['phase'] != 'complete' or state['champion_team_id'] is None:
        raise CupError('competition_not_finished')
    if state['champion_claimed']:
        return None
    state['champion_claimed'] = True
    return dict(mode=state['mode'], edition=state['edition'], champion_team_id=state['champion_team_id'],
                runner_up_team_id=state['runner_up_team_id'], user_won=state['user_team_id'] == state['champion_team_id'])
