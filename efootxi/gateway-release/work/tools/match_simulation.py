"""Original efootxi strength-based AI-vs-AI model, not an official formula.

Only the caller's actual, ordered XI is rated. This module neither selects cards
nor trains them, alters a game plan, interprets parameter 41 as a weekly grade,
or supplies a missing played-user result. Native ``native_overall.rating`` is
reused for the individual *current* 147-field snapshots; the aggregation,
modifiers, goal rates, discipline and shoot-outs below are project formulas.
They have mathematical checks, but no empirical match-database calibration.

Provenance belongs in code/internal configuration, never in player UI labels.
All functions are pure and all public return values are JSON serializable.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import random

import native_overall

SPRINT_POLICY = dict(id='efootxi_sprint_cohesion_poisson_v2', authority='project_original',
    calibrated=False, cohesion_difference_per_log_goal=2000., maximum_log_gap=1.5,
    home_log_advantage=.06,
    factors='displayed match cohesion is the primary input; venue is a small adjustment; no second strength multiplier')


def simulation_policy_id(mode):
    return SPRINT_POLICY['id'] if mode == 'SPRINT' else POLICY['id']


POLICY = {
    'schema': 1,
    'id': 'efootxi_strength_poisson_v1',
    'enabled': True,
    'authority': 'project_original',
    'calibrated': False,
    'scope': 'ai_v_ai_only',
    'provenance_display': 'code_and_internal_configuration_only',
    'line_weights': {'gk': .14, 'def': .30, 'mid': .26, 'att': .30},
    'attack_weights': {'att': .60, 'mid': .30, 'overall': .10},
    'defence_weights': {'def': .55, 'gk': .30, 'mid': .15},
    'depth_weight': .04,
    'depth_adjustment_limit': 1.,
    'condition_multipliers': {'E': .96, 'D': .98, 'C': 1., 'B': 1.02, 'A': 1.04},
    'fatigue_maximum_reduction': .12,
    'coach': {'neutral': 75., 'slope': .0008, 'minimum': -.03, 'maximum': .02},
    'spirit': {'neutral': 70., 'slope': .0008, 'minimum': -.035, 'maximum': .024},
    'goals': {'base': 1.25, 'attack_defence_slope': .025, 'overall_slope': .0125,
              'home_log_advantage': .105, 'minimum': .18, 'maximum': 4.5},
    'probability_tail_limit': 1.e-13,
    'extra_time_minutes': 30,
    'penalties': {'base_conversion': .75, 'attack_keeper_slope': .002,
                  'minimum_conversion': .65, 'maximum_conversion': .85,
                  'maximum_sudden_death_pairs': 100},
    'discipline': {'yellow_cost': 1, 'yellow_mean': 1.7,
                   'direct_red_cost': {'WORLD_CUP': 4, 'default': 3},
                   'direct_red_probability': .04},
    'parameter_semantics': {
        'snapshot': 'current canonical 147 fields; no maximum-level conversion',
        'order': 'first eleven are actual starters; remaining rows are actual bench',
        'roles': 'explicit tactical roles 0..12, otherwise card main position',
        'condition': 'independent A-E or native enum 0=E..4=A; never field 41',
        'stamina': 'independent current 0..100; not ability field 40',
        'coach_and_spirit': 'explicit normalized 0..100; absent is neutral',
    },
    'limitations': [
        'No official winning-probability formula is claimed.',
        'No empirical calibration or official difficulty/economy mapping is claimed.',
        'No invented default team strength, weekly condition, coach or spirit.',
        'Missing tactical lines or keeper are rejected instead of inventing a formation.',
        'This model does not change AI Division or other mode card selection.',
        'Discipline is an independent project simulation for AI tie-break costs.',
        'Played-user matches require observed scores and observed shoot-outs.',
    ],
}


def model_policy():
    """Return a copy for internal configuration/export, not player-facing UI."""
    return copy.deepcopy(POLICY)


def _clamp(value, lower, upper):
    return max(lower, min(upper, value))


def _number(value, name, lower, upper):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not lower <= value <= upper):
        raise ValueError('invalid_' + name)
    return float(value)


def _role_line(role):
    return 'gk' if role == 0 else 'def' if role <= 3 else 'mid' if role <= 8 else 'att'


def _optional_rows(values, count, name):
    if values is None:
        return [None] * count
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError('invalid_' + name + '_length')
    return values


def _grade(value):
    if value is None:
        return None
    if type(value) is int and 0 <= value <= 4:
        return 'EDCBA'[value]
    if isinstance(value, str) and value in POLICY['condition_multipliers']:
        return value
    raise ValueError('invalid_condition')


def _team_modifier(value, name):
    if value is None:
        return 1.
    value = _number(value, name, 0., 100.)
    settings = POLICY[name]
    return 1. + _clamp((value - settings['neutral']) * settings['slope'],
                       settings['minimum'], settings['maximum'])


def profile(parameters, *, starter_count=11, roles=None, conditions=None,
            stamina=None, coach_rating=None, spirit=None):
    """Rate the supplied actual XI and bench, without selecting or reordering.

    ``roles`` is an optional eleven-element sequence in actual starter order.
    Each optional condition/stamina list covers *all* supplied rows, with None
    for unknown entries. Absent modifiers are neutral and explicitly unused.
    The top-level line scores include known effects; ``raw`` excludes them.
    Missing lines are a data-readiness error, not a default strength of 70/80.
    """
    if type(starter_count) is not int or starter_count != 11:
        raise ValueError('eleven_actual_starters_required')
    if not isinstance(parameters, (list, tuple)) or len(parameters) < starter_count:
        raise ValueError('incomplete_simulation_squad')
    for row in parameters:
        if (not isinstance(row, (list, tuple)) or len(row) != 147
                or any(type(value) is not int for value in row)
                or not 0 <= row[0] <= 12):
            raise ValueError('invalid_simulation_parameters')
        if (not 100 <= row[47] <= 250
                or any(not 0 <= row[index] <= 150
                       for index in native_overall.PARAMETERS if index != 47)):
            raise ValueError('invalid_simulation_attributes')
    if roles is None:
        actual_roles = [row[0] for row in parameters[:starter_count]]
        role_source = 'card_primary_position'
    else:
        if (not isinstance(roles, (list, tuple)) or len(roles) != starter_count
                or any(type(role) is not int or not 0 <= role <= 12 for role in roles)):
            raise ValueError('invalid_actual_roles')
        actual_roles = list(roles)
        role_source = 'supplied_actual_tactical_roles'
    if sum(role == 0 for role in actual_roles) != 1:
        raise ValueError('one_actual_starting_keeper_required')
    known_conditions = [_grade(value) for value in
                        _optional_rows(conditions, len(parameters), 'conditions')]
    known_stamina = _optional_rows(stamina, len(parameters), 'stamina')
    fatigue = [None if value is None else _number(value, 'stamina', 0., 100.)
               for value in known_stamina]
    coach_factor = _team_modifier(coach_rating, 'coach')
    spirit_factor = _team_modifier(spirit, 'spirit')
    common_factor = coach_factor * spirit_factor
    raw_lines = {name: [] for name in POLICY['line_weights']}
    effective_lines = {name: [] for name in POLICY['line_weights']}
    bench_raw, bench_effective, starter_ratings = [], [], []
    for index, row in enumerate(parameters):
        role = actual_roles[index] if index < starter_count else row[0]
        raw_rating = native_overall.rating(row, position=role)
        modifier = (POLICY['condition_multipliers'][known_conditions[index]]
                    if known_conditions[index] is not None else 1.)
        if fatigue[index] is not None:
            modifier *= 1. - POLICY['fatigue_maximum_reduction'] * (1. - fatigue[index] / 100.)
        effective_rating = raw_rating * modifier * common_factor
        if index < starter_count:
            line = _role_line(role)
            raw_lines[line].append(raw_rating)
            effective_lines[line].append(effective_rating)
            starter_ratings.append(dict(index=index, role=role, line=line,
                                        raw=raw_rating, effective=round(effective_rating, 8)))
        else:
            bench_raw.append(raw_rating)
            bench_effective.append(effective_rating)
    if any(not values for values in raw_lines.values()):
        raise ValueError('missing_actual_simulation_line')
    raw = {name: sum(values) / len(values) for name, values in raw_lines.items()}
    effective = {name: sum(values) / len(values) for name, values in effective_lines.items()}
    for target, bench in ((raw, bench_raw), (effective, bench_effective)):
        xi_strength = sum(target[name] * weight for name, weight in POLICY['line_weights'].items())
        depth = sum(bench) / len(bench) if bench else None
        adjustment = (0. if depth is None else _clamp(POLICY['depth_weight'] * (depth-xi_strength),
                      -POLICY['depth_adjustment_limit'], POLICY['depth_adjustment_limit']))
        target.update(xi_overall=xi_strength, depth=depth, depth_adjustment=adjustment,
                      overall=xi_strength + adjustment)
    output = {name: (None if value is None else round(value, 8))
              for name, value in effective.items()}
    output.update(schema=1, model_id=POLICY['id'],
        raw={name: (None if value is None else round(value, 8)) for name, value in raw.items()},
        starter_count=starter_count, bench_count=len(parameters)-starter_count,
        line_counts={name: len(values) for name, values in raw_lines.items()},
        starter_ratings=starter_ratings,
        used_factors=dict(roles=role_source,
            conditions=sum(value is not None for value in known_conditions),
            stamina=sum(value is not None for value in fatigue),
            coach_rating=coach_rating is not None, spirit=spirit is not None,
            bench=bool(bench_effective)),
        modifiers=dict(coach=round(coach_factor, 8), spirit=round(spirit_factor, 8)))
    return output


def _strength(item):
    if not isinstance(item, dict):
        raise ValueError('invalid_simulation_profile')
    values = {key: _number(item.get(key), 'simulation_' + key, 1., 160.)
              for key in ('gk', 'def', 'mid', 'att', 'overall')}
    attack = sum(values[key] * weight for key, weight in POLICY['attack_weights'].items())
    defence = sum(values[key] * weight for key, weight in POLICY['defence_weights'].items())
    return values['overall'], attack, defence


def expected_goals(home, away, *, neutral=False, mode=None):
    """Return independent 90-minute goal means from current effective profiles."""
    if type(neutral) is not bool:
        raise ValueError('invalid_neutral_venue')
    hs, ha, hd = _strength(home)
    aws, aa, ad = _strength(away)
    goal = POLICY['goals']
    if mode == 'SPRINT':
        hc = _number(home.get('cohesion'), 'sprint_home_cohesion', 0, 2**31-1)
        ac = _number(away.get('cohesion'), 'sprint_away_cohesion', 0, 2**31-1)
        rules = SPRINT_POLICY
        gap = _clamp((hc-ac) / rules['cohesion_difference_per_log_goal'],
                     -rules['maximum_log_gap'], rules['maximum_log_gap'])
        advantage = 0. if neutral else rules['home_log_advantage']
        return tuple(_clamp(goal['base'] * math.exp(sign * (gap+advantage)),
                            goal['minimum'], goal['maximum']) for sign in (1., -1.))
    advantage = 0. if neutral else goal['home_log_advantage']
    def rate(attack, defence, strength_gap, venue):
        exponent = (goal['attack_defence_slope'] * (attack-defence)
                    + goal['overall_slope'] * strength_gap + venue)
        return _clamp(goal['base'] * math.exp(exponent), goal['minimum'], goal['maximum'])
    return rate(ha, ad, hs-aws, advantage), rate(aa, hd, aws-hs, -advantage)


def _poisson_distribution(rate):
    """Retain mass until the *bounded* omitted upper tail is <1e-13."""
    masses = [math.exp(-rate)]
    k = 0
    while True:
        # Beyond the mode, successive terms decrease geometrically. The next
        # term/(1-next ratio) bounds every as-yet omitted term, including it.
        next_mass = masses[-1] * rate / (k+1)
        ratio = rate / (k+2)
        if ratio < 1.:
            tail_bound = next_mass / (1.-ratio)
            if tail_bound <= POLICY['probability_tail_limit']:
                return masses, tail_bound
        k += 1
        masses.append(next_mass)
        if k > 128:
            raise ValueError('poisson_tail_did_not_converge')


def probabilities(home, away, *, neutral=False, mode=None):
    """Exact independent-Poisson 90-minute W/D/L up to a reported tail bound."""
    h_rate, a_rate = expected_goals(home, away, neutral=neutral, mode=mode)
    h_dist, h_tail = _poisson_distribution(h_rate)
    a_dist, a_tail = _poisson_distribution(a_rate)
    win, draw, lose = [], [], []
    for hg, hm in enumerate(h_dist):
        for ag, am in enumerate(a_dist):
            (win if hg > ag else draw if hg == ag else lose).append(hm * am)
    raw = [math.fsum(values) for values in (win, draw, lose)]
    mass = math.fsum(raw)
    return dict(home_win=raw[0] / mass, draw=raw[1] / mass, away_win=raw[2] / mass,
                home_expected_goals=h_rate, away_expected_goals=a_rate,
                omitted_mass_upper_bound=h_tail+a_tail, retained_mass=mass)


def _sample_poisson(rng, rate):
    threshold, product, count = math.exp(-rate), 1., 0
    while product > threshold:
        product *= rng.random()
        count += 1
    return max(0, count-1)


def _shootout(rng, home, away):
    settings = POLICY['penalties']
    conversions = [_clamp(settings['base_conversion'] + settings['attack_keeper_slope']
                          * (attack['att'] - defence['gk']),
                          settings['minimum_conversion'], settings['maximum_conversion'])
                   for attack, defence in ((home, away), (away, home))]
    scores, taken = [0, 0], [0, 0]
    first = rng.randrange(2)
    order = (first, 1-first)
    for _ in range(5):
        for side in order:
            taken[side] += 1
            scores[side] += int(rng.random() < conversions[side])
            if (scores[0] > scores[1] + (5-taken[1])
                    or scores[1] > scores[0] + (5-taken[0])):
                return scores
    if scores[0] != scores[1]:
        return scores
    for _ in range(settings['maximum_sudden_death_pairs']):
        for side in order:
            scores[side] += int(rng.random() < conversions[side])
        if scores[0] != scores[1]:
            return scores
    raise ValueError('ai_shootout_did_not_finish')


def _context(context):
    if not isinstance(context, dict) or not isinstance(context.get('id'), str) or not context['id']:
        raise ValueError('simulation_fixture_id_required')
    if any(context.get(key) for key in ('is_user_match', 'user_controlled', 'is_user_fixture')):
        raise ValueError('played_user_result_must_not_be_simulated')
    if str(context.get('result_source', '')).lower() in ('played_user', 'real_user', 'manual', 'user'):
        raise ValueError('played_user_result_must_not_be_simulated')
    if str(context.get('simulation_scope', 'ai_v_ai')).lower() != 'ai_v_ai':
        raise ValueError('only_ai_v_ai_may_be_simulated')
    if (context.get('user_team_id') is not None
            and str(context['user_team_id']) in
            (str(context.get('home_team_id')), str(context.get('away_team_id')))):
        raise ValueError('played_user_result_must_not_be_simulated')
    stage, deciding = context.get('stage'), context.get('needs_extra_time', False)
    leg, legs = context.get('leg', 1), context.get('legs', 1)
    if (not isinstance(stage, str) or not stage or type(deciding) is not bool
            or type(leg) is not int or type(legs) is not int or not 1 <= leg <= legs <= 2):
        raise ValueError('invalid_simulation_stage')
    if deciding and (stage in ('group', 'league') or leg != legs):
        raise ValueError('this_stage_must_allow_draws')
    aggregate = context.get('aggregate')
    if aggregate is None:
        prior = [0, 0]
    elif isinstance(aggregate, dict):
        prior = [aggregate.get(key) for key in ('home_goals', 'away_goals')]
        if any(type(value) is not int or not 0 <= value <= 200 for value in prior):
            raise ValueError('invalid_prior_aggregate')
    else:
        raise ValueError('invalid_prior_aggregate')
    if leg == 1 and any(prior):
        raise ValueError('first_leg_has_no_prior_aggregate')
    return deciding, prior


def group_penalties(seed, context, home, away):
    """Only sample the authorized EURO last-group AI shoot-out.

    Its ninety-minute result is already frozen by the competition service.
    A separate deterministic stream cannot reroll that score or discipline.
    The service checks UEFA 20.02; this function enforces AI-only boundaries.
    """
    _context(context)
    if (context.get('mode') != 'EURO' or context.get('stage') != 'group'
            or context.get('direct_group_penalties') is not True):
        raise ValueError('group_shootout_not_authorized')
    if type(seed) not in (str, int):
        raise ValueError('invalid_simulation_seed')
    expected_goals(home, away, neutral=True)  # Validate the same actual profiles.
    material = json.dumps([POLICY['id'], 'euro-group-penalties', seed, context['id']],
                          separators=(',', ':'), ensure_ascii=False)
    rng = random.Random(hashlib.sha256(material.encode('utf8')).digest())
    return _shootout(rng, home, away)


def simulate(seed, context, home, away, *, neutral=False):
    """Generate only AI results; aggregate is oriented to this match's H/A.

    Identical seed + fixture ID + inputs reproduce after JSON save/reload.
    Extra-time values are additional 30-minute goals, never another 90-minute
    result. No goal/PK winner is chosen from team identity or table position.
    """
    deciding, prior = _context(context)
    if type(seed) not in (str, int):
        raise ValueError('invalid_simulation_seed')
    rates = expected_goals(home, away, neutral=neutral, mode=context.get('mode'))
    material = json.dumps([simulation_policy_id(context.get('mode')), seed, context['id']],
                          separators=(',', ':'), ensure_ascii=False)
    rng = random.Random(hashlib.sha256(material.encode('utf8')).digest())
    normal = [_sample_poisson(rng, rate) for rate in rates]
    result = dict(home_goals=normal[0], away_goals=normal[1])
    total = [normal[0]+prior[0], normal[1]+prior[1]]
    if deciding and total[0] == total[1]:
        fraction = POLICY['extra_time_minutes'] / 90.
        extra = [_sample_poisson(rng, rate*fraction) for rate in rates]
        result['extra_time'] = extra
        if total[0]+extra[0] == total[1]+extra[1]:
            result['penalties'] = _shootout(rng, home, away)
    discipline = POLICY['discipline']
    red_cost = discipline['direct_red_cost'].get(context.get('mode'),
                                                discipline['direct_red_cost']['default'])
    result['discipline'] = [
        discipline['yellow_cost'] * _sample_poisson(rng, discipline['yellow_mean'])
        + red_cost * int(rng.random() < discipline['direct_red_probability'])
        for _ in (0, 1)]
    return result
