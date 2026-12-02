"""Team Power for a full-proficiency, all-90 CPU lineup.

The shipped 1.7 APK and official 11.1.1 engine share the scorer at
0x709ad08, the manager multiplier at 0x82b7fc8 and the 23-slot reduction
at 0x70a6324. Use only permanent booster effects to bound a squad before
kickoff. Match-dependent effects and link-ups are excluded.
"""
from __future__ import annotations

from functools import lru_cache
import struct

import native_overall
import player_boosters

PLAYER_COUNT = 23
COACH_PROFICIENCY = 90
# Native booster index -> ability enum (0xcd6d68) -> wire index (0xcd65b8).
BOOST_SLOTS = (*range(14, 33), *range(34, 41))
# The linear branch at and above 90, with the native float constants.
_FLOAT = struct.Struct('<f')


def _f32(value):
    return _FLOAT.unpack(_FLOAT.pack(value))[0]


_COACH_MULTIPLIER = _f32(_f32(_f32(0.0485) * COACH_PROFICIENCY) + _f32(99.253))
_COACH_MULTIPLIER = _f32(_COACH_MULTIPLIER / 100)


@lru_cache(maxsize=151)
def _coach_adjusted(value):
    # 0x709ca64 multiplies, subtracts the original stat, truncates the
    # difference toward zero, then clamps the stat before adding boosters.
    gain = int(_f32(_f32(value * _COACH_MULTIPLIER) - value))
    return max(40, min(99, value + gain))


@lru_cache(maxsize=1)
def _permanent_boosters():
    # The type-0/type-5 branches at 0x82b4d94 use no condition input.
    return {int(key): tuple(row['attributes'])
            for key, row in player_boosters.catalog().items() if row['category'] in (0, 5)}


def player_parameters(parameters, *, coach_90=True):
    """Apply unconditional boosters, with the all-90 coach when selected."""
    adjusted = list(parameters)
    boosts = _permanent_boosters()
    known = player_boosters.catalog()
    if coach_90:
        for slot in BOOST_SLOTS:
            adjusted[slot] = _coach_adjusted(parameters[slot])
    for bid in parameters[144:147]:
        # The native accumulator stops at an absent booster descriptor.
        if bid != player_boosters.ORIGINAL_EMPTY and str(bid) not in known:
            break
        if bid in boosts:
            for slot, amount in zip(BOOST_SLOTS, boosts[bid]):
                adjusted[slot] += amount
    return adjusted


def player_rating(parameters, position=None):
    return native_overall.rating(player_parameters(parameters), position=position)


def score(player_ratings):
    """Reduce 23 native per-player ratings to the displayed Team Power."""
    ratings = sorted(player_ratings, reverse=True)
    if len(ratings) != PLAYER_COUNT or any(not 0 <= rating <= 255 for rating in ratings):
        raise ValueError('Team Power requires 23 native player ratings')
    leading = _f32(sum(ratings[:11]) * _f32(1.8))
    next_three = _f32(sum(ratings[11:14]) * _f32(1.4))
    last_five = _f32(sum(ratings[18:]) * _f32(0.6))
    total = _f32(_f32(_f32(leading + next_three) + sum(ratings[14:18])) + last_five)
    return min(9999, int(total))
