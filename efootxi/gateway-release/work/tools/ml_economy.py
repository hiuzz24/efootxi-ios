"""Original Sprint point economy; provenance is code/internal config only.

source='project_original'; official_formula_verified=False. Native ML market
responses transport a server-supplied price; no reusable formula for this
project's Sprint ruleset has been verified. GP/coins are different currencies
and are never relabelled as Sprint points. Existing balances and bought items
are not migrated or repriced. Transaction/receipt ownership stays in ml_event.
"""
from __future__ import annotations

import copy
import math

import coach_catalog
import native_overall


POLICY = {
    'schema': 1, 'id': 'efootxi_sprint_economy_v2',
    'source': 'project_original', 'official_formula_verified': False,
    'calibrated': False, 'provenance_display': 'code_and_internal_configuration_only',
    'currency': 'ML_EVENT_POINT',
    # r1606 adds 20% to new match rewards; historical receipts and balances
    # keep their settled amounts, and market prices retain the existing policy.
    'win_points': {'VERYEASY': 108, 'EASY': 156, 'NORMAL': 216, 'HARD': 300,
                   'VERYHARD': 408, 'HARDEST': 540, 'LEGEND': 696},
    'result_factors': {'WIN': 1., 'DRAW': .45, 'LOSE': .20},
    'forfeit_points': 0,
    'season_end_points': {'champion': 5000, 'top_three': 3000, 'completed': 1500},
    'strength_bonus': {'scale': 35., 'minimum': .75, 'maximum': 1.4},
    'player': {'base': 250., 'neutral_overall': 70., 'scale': 10.,
               'round_to': 50, 'minimum': 100, 'maximum': 8000,
               'card_type_multipliers': {'STANDARD': 1., 'FEATURED': 1.05,
                   'POTW': 1.08, 'TRENDING': 1.08, 'LEGENDARY': 1.10,
                   'HIGHLIGHT': 1.10, 'BIG_TIME': 1.15,
                   'EPIC': 1.20, 'SHOW_TIME': 1.20}},
    'coach': {'base': 600., 'neutral_rating': 70., 'scale': 12.,
              'nonzero_ability_slot_factor': .08, 'round_to': 50,
              'minimum': 200, 'maximum': 8000},
    'legacy_balance_policy': 'keep all historical balances and purchased/sell prices',
    'official_evidence_boundary': {
        'native_sha256': native_overall.SOURCE_SHA256,
        'ml_proceed_request': '0x783e894..0x783ed08 is_skip_match',
        'ml_proceed_response': '0x783ee64..0x783f104 auto_match_result_list / skip_match_result',
        'interpretation': 'Response readers establish server data transport, not a recovered pricing or reward formula.',
        'no_exhaustive_absence_claim': True,
    },
}


def model_policy():
    return copy.deepcopy(POLICY)


def _number(value, name, lower, upper):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not lower <= value <= upper):
        raise ValueError('invalid_economy_' + name)
    return float(value)


def reward(level, result, own_strength, opponent_strength, *, forfeit=False):
    """Integer points for one newly settled fixture, never historical totals."""
    if level not in POLICY['win_points'] or result not in POLICY['result_factors']:
        raise ValueError('invalid_economy_difficulty_or_result')
    if type(forfeit) is not bool:
        raise ValueError('invalid_economy_forfeit')
    if forfeit:
        return POLICY['forfeit_points']
    own = _number(own_strength, 'own_strength', 1., 160.)
    opponent = _number(opponent_strength, 'opponent_strength', 1., 160.)
    settings = POLICY['strength_bonus']
    bonus = max(settings['minimum'], min(settings['maximum'],
                    math.exp((opponent-own) / settings['scale'])))
    return round(POLICY['win_points'][level] * POLICY['result_factors'][result] * bonus)


def season_reward(rank, team_count):
    """One newly completed season; eligibility and receipt belong to ml_event."""
    if (type(rank) is not int or type(team_count) is not int
            or not 2 <= team_count <= 128 or not 1 <= rank <= team_count):
        raise ValueError('invalid_economy_season_rank')
    tier = 'champion' if rank == 1 else 'top_three' if rank <= 3 else 'completed'
    return POLICY['season_end_points'][tier]


def _rounded_price(value, settings):
    rounded = int(math.floor(value / settings['round_to'] + .5)) * settings['round_to']
    return max(settings['minimum'], min(settings['maximum'], rounded))


def player_price(parameters, *, card_type=None, free=False):
    """Price this current 147-field card; no guessed overall/rarity defaults.

    ``card_type`` accepts only a separately verified category. Wire type NORMAL
    is not evidence of STANDARD, and absent type receives the neutral factor.
    """
    if type(free) is not bool:
        raise ValueError('invalid_economy_free_flag')
    if free:
        return 0
    if (not isinstance(parameters, (list, tuple)) or len(parameters) != 147
            or any(type(value) is not int for value in parameters)):
        raise ValueError('invalid_economy_player_parameters')
    overall = native_overall.rating(parameters)
    settings = POLICY['player']
    if card_type is not None and card_type not in settings['card_type_multipliers']:
        raise ValueError('unverified_economy_card_type')
    multiplier = settings['card_type_multipliers'].get(card_type, 1.)
    return _rounded_price(settings['base'] * math.exp((overall-settings['neutral_overall'])
                                                     / settings['scale']) * multiplier, settings)


def card_category(value):
    """Normalize explicit definition metadata; wire NORMAL stays unknown."""
    if not isinstance(value, str):
        return None
    normalized = ''.join(character for character in value.upper() if character.isalnum())
    aliases = {'BIGTIME':'BIG_TIME', 'BT':'BIG_TIME', 'SHOWTIME':'SHOW_TIME', 'ST':'SHOW_TIME'}
    category = aliases.get(normalized, normalized)
    return category if category in POLICY['player']['card_type_multipliers'] else None


def coach_price(coach):
    """Use the highest actually available tactical rating, not all-six mean."""
    if not isinstance(coach, dict):
        raise ValueError('invalid_economy_coach')
    ratings = [_number(coach[key], 'coach_rating', 0., 100.)
               for key in coach_catalog.TACTICS if key in coach]
    if not ratings:
        raise ValueError('missing_economy_coach_ratings')
    abilities = coach.get('ability_id', [])
    if (not isinstance(abilities, (list, tuple)) or len(abilities) > 4
            or any(type(value) is not int or value < 0 for value in abilities)):
        raise ValueError('invalid_economy_coach_abilities')
    settings = POLICY['coach']
    factor = 1. + settings['nonzero_ability_slot_factor'] * sum(value != 0 for value in abilities)
    return _rounded_price(settings['base'] * math.exp((max(ratings)-settings['neutral_rating'])
                                                     / settings['scale']) * factor, settings)
