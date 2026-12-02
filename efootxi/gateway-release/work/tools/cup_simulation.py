"""Seeded scores for other cups' AI fixtures; not KONAMI's win-rate formula.

The attack/defence and overall terms follow the inspected 73 cup simulation.
Only AI-vs-AI fixtures use this model. A played match always uses real scores.
"""
from __future__ import annotations

import hashlib
import math
import random


def profile(parameters):
    import native_overall
    if len(parameters) < 11:
        raise ValueError('incomplete_simulation_squad')
    lines = {'gk': [], 'def': [], 'mid': [], 'att': []}
    for row in parameters:
        if (not isinstance(row, list) or len(row) != 147
                or any(type(value) is not int for value in row) or not 0 <= row[0] <= 12):
            raise ValueError('invalid_simulation_parameters')
        line = 'gk' if row[0] == 0 else 'def' if row[0] <= 3 else 'mid' if row[0] <= 8 else 'att'
        lines[line].append(native_overall.rating(row))
    if any(not values for values in lines.values()):
        raise ValueError('missing_simulation_line')
    counts = {'gk': 1, 'def': 4, 'mid': 3, 'att': 3}
    # A strength estimate only: this neither picks a game starting eleven nor
    # moves any actual player's position or grants proficiency.
    result = {key: sum(sorted(values, reverse=True)[:counts[key]])/min(counts[key], len(values))
              for key, values in lines.items()}
    result['overall'] = sum(result[key]*weight for key, weight in
                            (('gk', .14), ('def', .30), ('mid', .26), ('att', .30)))
    return {key: round(value, 4) for key, value in result.items()}


def expected_goals(home, away):
    for item in (home, away):
        if any(type(item.get(key)) not in (int, float) or not math.isfinite(item[key])
               or not 0 < item[key] <= 150 for key in ('overall', 'att', 'def')):
            raise ValueError('unverified_simulation_strength')
    gap = max(-25., min(25., home['overall']-away['overall']))
    return (min(6., 1.3*math.exp(.08*gap+.03*(home['att']-away['def']-2.))),
            min(6., 1.3*math.exp(-.08*gap+.03*(away['att']-home['def']-2.))))


def simulate(seed, context, home, away):
    rng = random.Random(hashlib.sha256((str(seed)+':'+context['id']).encode()).digest())
    rates = expected_goals(home, away)
    def goals(rate):
        threshold, product, count = math.exp(-rate), 1., 0
        while product > threshold:
            product *= rng.random(); count += 1
        return max(0, count-1)
    normal = [goals(rate) for rate in rates]
    result = dict(home_goals=normal[0], away_goals=normal[1], discipline=[0, 0])
    prior = context.get('aggregate') or dict(home_goals=0, away_goals=0)
    total = [normal[0]+prior['home_goals'], normal[1]+prior['away_goals']]
    if context['needs_extra_time'] and total[0] == total[1]:
        extra = [goals(rate/3) for rate in rates]
        result['extra_time'] = extra
        if total[0]+extra[0] == total[1]+extra[1]:
            penalties = [0, 0]
            for _ in range(5):
                for side in (0, 1): penalties[side] += int(rng.random() < .75)
            # This is an AI shoot-out simulation only. Never use it to fill
            # in a player's absent/ambiguous real shoot-out result.
            for _ in range(100):
                if penalties[0] != penalties[1]: break
                for side in (0, 1): penalties[side] += int(rng.random() < .75)
            if penalties[0] == penalties[1]:
                raise ValueError('ai_shootout_did_not_finish')
            result['penalties'] = penalties
    return result
