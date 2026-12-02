"""11.1.0 native skill-card ids (E30); do not confuse ids with parameter indices.
Registration-name source: outputs/runs/20261015-E30-special-skills/native-skill-registrations.json
(historical library SHA256 2ea6b0b56bb590420f967dc62b4ee24c9495b92a2bb67a71c7b270e79bebc82b).
The shipped engine SHA256 2cea0c85344d7d7f295aea1c2353621f02db78dbccd888a0a21a0508ac330659
accepts native skill IDs 0..73 and uses 74 as an empty learned slot. A historical
registration name alone does not establish an available effect in this engine.
"""
from __future__ import annotations

# Tuple index is the native SKILL_CARD enum value.
# 28 Oct (EFX R3 on V18): names re-derived from the game data, not guessed. Each native
# flag was matched against 7,093 official card skill lists (eFHub external-attrs) and the
# client's own string table (dt261 all.str). Corrections: 5<->6 were swapped (param 74 is
# Cut Behind & Turn on 2,397 cards, param 108 is Chop Turn), 8 = Tap Trick, 9 = Snap Strike,
# 31 = Attack Trigger (not Willpower; Willpower has no flag in this layout), 70 is a hidden
# companion flag of Game-changing Pass, and IDs with no official card/name stay UNNAMED.
SKILL_NAMES = (
    'SCISSORS_FEINT',  # 0
    'DOUBLE_TOUCH',  # 1
    'FLIP_FLAP',  # 2
    'MARSEILLE_TURN',  # 3
    'SOMBRERO',  # 4
    'CHOP_TURN',  # 5
    'CUT_BEHIND_&_TURN',  # 6
    'SCOTCH_MOVE',  # 7
    'TAP_TRICK',  # 8
    'SNAP_STRIKE',  # 9
    'SOLE_CONTROL',  # 10
    'MOMENTUM_DRIBBLING',  # 11
    'ACCELERATION_BURST',  # 12
    'MAGNETIC_FEET',  # 13
    'UNNAMED_AMAZON',  # 14
    'HEADING',  # 15
    'BULLET_HEADER',  # 16
    'LONG-RANGE_CURLER',  # 17
    'BLITZ_CURLER',  # 18
    'CHIP_SHOT_CONTROL',  # 19
    'KNUCKLE_SHOT',  # 20
    'DIPPING_SHOT',  # 21
    'RISING_SHOT',  # 22
    'LONG-RANGE_SHOOTING',  # 23
    'LOW_SCREAMER',  # 24
    'UNNAMED_INDUS',  # 25
    'UNNAMED_TONE',  # 26
    'ACROBATIC_FINISHING',  # 27
    'HEEL_TRICK',  # 28
    'FIRST-TIME_SHOT',  # 29
    'PHENOMENAL_FINISHING',  # 30
    'ATTACK_TRIGGER',  # 31
    'ONE-TOUCH_PASS',  # 32
    'THROUGH_PASSING',  # 33
    'WEIGHTED_PASS',  # 34
    'PINPOINT_CROSSING',  # 35
    'EDGED_CROSSING',  # 36
    'OUTSIDE_CURLER',  # 37
    'RABONA',  # 38
    'NO_LOOK_PASS',  # 39
    'GAME-CHANGING_PASS',  # 40
    'VISIONARY_PASS',  # 41
    'PHENOMENAL_PASS',  # 42
    'UNNAMED_MEKONG',  # 43
    'LOW_LOFTED_PASS',  # 44
    'GK_LOW_PUNT',  # 45
    'GK_HIGH_PUNT',  # 46
    'LONG_THROW',  # 47
    'GK_LONG_THROW',  # 48
    'PENALTY_SPECIALIST',  # 49
    'GK_PENALTY_SAVER',  # 50
    'UNNAMED_THAMES',  # 51
    'UNNAMED_NILE',  # 52
    'GK_DIRECTING_DEFENCE',  # 53
    'GK_SPIRIT_ROAR',  # 54
    'GAMESMANSHIP',  # 55
    'MAN_MARKING',  # 56
    'TRACK_BACK',  # 57
    'INTERCEPTION',  # 58
    'BLOCKER',  # 59
    'AERIAL_SUPERIORITY',  # 60
    'SLIDING_TACKLE',  # 61
    'LONG-REACH_TACKLE',  # 62
    'UNNAMED_GANGES',  # 63
    'FORTRESS',  # 64
    'ACROBATIC_CLEARANCE',  # 65
    'AERIAL_FORT',  # 66
    'SHADOW_HUNT',  # 67
    'UNNAMED_CONGO',  # 68
    'CAPTAINCY',  # 69
    'UNNAMED_MAESTRO_SIGNAL',  # 70
    'SUPER-SUB',  # 71
    'FIGHTING_SPIRIT',  # 72
    'ATTACKING_SURGE',  # 73
    'EMPTY_SLOT',  # 74
)

# Official display names; IDs absent here have no in-game name in this client.
DISPLAY_NAMES = {0: 'Scissors Feint', 1: 'Double Touch', 2: 'Flip Flap', 3: 'Marseille Turn', 4: 'Sombrero', 5: 'Chop Turn', 6: 'Cut Behind & Turn', 7: 'Scotch Move', 8: 'Tap Trick', 9: 'Snap Strike', 10: 'Sole Control', 11: 'Momentum Dribbling', 12: 'Acceleration Burst', 13: 'Magnetic Feet', 15: 'Heading', 16: 'Bullet Header', 17: 'Long-range Curler', 18: 'Blitz Curler', 19: 'Chip Shot Control', 20: 'Knuckle Shot', 21: 'Dipping Shot', 22: 'Rising Shot', 23: 'Long-range Shooting', 24: 'Low Screamer', 27: 'Acrobatic Finishing', 28: 'Heel Trick', 29: 'First-time Shot', 30: 'Phenomenal Finishing', 31: 'Attack Trigger', 32: 'One-touch Pass', 33: 'Through Passing', 34: 'Weighted Pass', 35: 'Pinpoint Crossing', 36: 'Edged Crossing', 37: 'Outside Curler', 38: 'Rabona', 39: 'No Look Pass', 40: 'Game-changing Pass', 41: 'Visionary Pass', 42: 'Phenomenal Pass', 44: 'Low Lofted Pass', 45: 'GK Low Punt', 46: 'GK High Punt', 47: 'Long Throw', 48: 'GK Long Throw', 49: 'Penalty Specialist', 50: 'GK Penalty Saver', 53: 'GK Directing Defence', 54: 'GK Spirit Roar', 55: 'Gamesmanship', 56: 'Man Marking', 57: 'Track Back', 58: 'Interception', 59: 'Blocker', 60: 'Aerial Superiority', 61: 'Sliding Tackle', 62: 'Long-reach Tackle', 64: 'Fortress', 65: 'Acrobatic Clearance', 66: 'Aerial Fort', 67: 'Shadow Hunt', 69: 'Captaincy', 71: 'Super-sub', 72: 'Fighting Spirit', 73: 'Attacking Surge'}


# Real skills whose name string is missing from this client (it shows "Dummy" in game).
NO_CLIENT_STRING_IDS = frozenset({8, 9, 73})


def display_name(sid):
    return DISPLAY_NAMES.get(sid) or ('Chưa rõ tên (mã %d)' % sid)


# Innate skills remain in parameters; learned skills stay in additional_skill_id.
# Only verified native flag mappings participate in duplicate detection.
PARAMETER_BY_SKILL = {
    0: 70,  # SCISSORS_SKILLS
    1: 107,  # DOUBLE_TOUCH
    2: 71,  # FLIP_FLAP_SKILLS
    3: 72,  # ROULETTE_SKILLS
    4: 73,  # SOMBRERO
    5: 108,  # EDGE_TURN
    6: 74,  # QUICK_TOUCH
    7: 75,  # PIVOT_FOOT_TOUCH
    8: 135,  # TAP_FAKE
    9: 136,  # SPRING_CUT
    10: 102,  # SOLE_CONTROL
    11: 116,  # MOMENTUM_DRIBBLING
    12: 124,  # ACCEL_BURST
    13: 130,  # BREAKTHROUGH_DRIBBLE
    14: 140,  # AMAZON
    15: 76,  # HEADER
    16: 121,  # BULLET_HEADER
    17: 77,  # LONG_RANGE_DRIVE
    18: 120,  # BLITZ_CURLER
    19: 101,  # CONTROL_LOOP_SHOT
    20: 78,  # KNUCKLE_SHOT
    21: 103,  # DROP_SHOT
    22: 104,  # RISING_SHOT
    23: 109,  # MIDDLE_SHOT
    24: 127,  # LOW_IMPACT_SHOT
    25: 143,  # INDUS
    26: 134,  # TONE
    27: 79,  # ACROBATIC_SHOT
    28: 80,  # HEEL_TRICK
    29: 81,  # ONE_TOUCH_SHOT
    30: 114,  # IMPROVISER
    31: 128,  # AGGRESSIVE_SHOOTER
    32: 82,  # DIRECT_PASS
    33: 110,  # THROUGH_PASS
    34: 83,  # BACK_SPIN_LOB
    35: 84,  # PIN_POINT_CROSS
    36: 119,  # BLITZ_CROSSING
    37: 85,  # OUT_SIDE_LONG
    38: 86,  # RABONA
    39: 98,  # NO_LOOK_PASS
    40: 117,  # GAME_CHANGING_PASS
    41: 118,  # VISIONARY_PASS
    42: 122,  # PHENOMENAL_PASS
    43: 141,  # MEKONG
    44: 87,  # LOW_LOB
    45: 88,  # LOW_PUNT_KICK
    46: 105,  # LOW_HIGH_PUNT_KICK
    47: 89,  # LONGTHROW
    48: 90,  # GK_LONG_THROW
    49: 99,  # PK_KICKER
    50: 100,  # PK_STOPPER
    51: 138,  # THAMES
    52: 139,  # NILE
    53: 126,  # GK_COACHING
    54: 129,  # GK_ALERT
    55: 91,  # MALICIA
    56: 92,  # MAN_MARK
    57: 93,  # CHASING
    58: 106,  # INTERCEPT
    59: 111,  # BLOCKER
    60: 112,  # AIR_BATTLE
    61: 113,  # SLIDING
    62: 125,  # PHYSICAL_TACKLE
    63: 137,  # GANGES
    64: 115,  # FORTRESS
    65: 94,  # ACROBATIC_CLEAR
    66: 123,  # DF_SKY_HIGH
    67: 132,  # SHADOW_GUARDIAN
    68: 142,  # CONGO
    69: 95,  # CAPTAINCY
    70: 131,  # MAESTRO_SIGNAL
    71: 96,  # SUPER_SUB
    72: 97,  # COMBATIVE_SPIRIT
    73: 133,  # BREAK_SPRINT
}

def innate_skill_ids(parameters: list) -> set[int]:
    return {sid for sid, index in PARAMETER_BY_SKILL.items()
            if index < len(parameters) and parameters[index] == 1}


# Category grouping follows the current native skill order, rather than the
# older ZIRU client's ranges (e.g. 31 is AGGRESSIVE_SHOOTER, 44 is LOW_LOB).
CATEGORY_SKILLS = {
    'SHOOT': set(range(15, 32)),
    'PASS': set(range(32, 45)),
    'DRIBBLE': set(range(15)),
    'DEFENCE': set(range(56, 69)),
    'OTHER': set(range(45, 56)) | set(range(69, 75)),
}

# Conservative pool of named special skills with verified match-parameter flags.
# Unknown river-code entries and the empty marker remain absent. The four
# formerly blocked IDs 26/31/63/70 now have current-engine label/flag evidence:
# build/native-four-skills/resolved-native-skill-labels.json.
RANDOM_SPECIAL_SKILL_IDS = frozenset({
    11, 12, 13, 16, 18, 24, 30, 31, 36, 40, 41, 42,
    53, 54, 62, 64, 66, 67, 73,
})


def category_skill_ids(category, item: dict) -> set[int]:
    """Resolve native string/integer categories, then item effect/grade."""
    names = ('SHOOT', 'PASS', 'DRIBBLE', 'DEFENCE', 'OTHER', 'OTHER')
    if type(category) is int:
        if 0 <= category < len(names):
            return CATEGORY_SKILLS[names[category]]
        raise ValueError('unknown skill category')
    if isinstance(category, str) and category.strip():
        name = category.upper()
        for word, resolved in (('SHOOT','SHOOT'), ('FINISH','SHOOT'), ('PASS','PASS'),
                               ('DRIB','DRIBBLE'), ('DEF','DEFENCE'), ('OTHER','OTHER')):
            if word in name:
                return CATEGORY_SKILLS[resolved]
        raise ValueError('unknown skill category')
    # Category item metadata uses 1..5, while the request enum uses 0..4.
    for key in ('effect', 'grade'):
        value = item.get(key)
        if type(value) is int and 1 <= value <= 5:
            return CATEGORY_SKILLS[names[value-1]]
    raise ValueError('skill category required')


# Registered placeholders do not establish a named, usable skill. Keep old
# saved IDs intact, but never offer these as new choices. In particular 74 has
# no match-parameter mapping in this client version.
UNVERIFIED_SKILL_IDS = frozenset({14, 25, 26, 43, 51, 52, 63, 68, 70, 74})
SELECTABLE_SKILL_IDS = frozenset(PARAMETER_BY_SKILL) - UNVERIFIED_SKILL_IDS
# efootxi 1.8 ships 20 native rows; iOS PESmobile (EFX v7) has only 5 native rows (x20 abort).
MAX_ADDITIONAL_SKILLS = 5  # x20: PESmobile tool EFX v7 = 5 ô native
LEGACY_SKILL_ALIAS_LIMIT = 20
# In this delivered engine, 0x765b97c maps wire IDs 0..73 identically and
# everything else to 74; the native five-slot array tests 74 as its empty marker.
# Keep it only as a position placeholder, never as an offered/trained effect.
EMPTY_SKILL_ID = 74



def fit_native_slots(values):
    """x20: danh sách cũ quá 5 ô (đệm 74 bởi gateway 10 ô) -> 5 ô, giữ đúng thứ tự."""
    if not isinstance(values, list) or len(values) <= MAX_ADDITIONAL_SKILLS:
        return values
    if any(type(v) is not int for v in values):
        return values
    if all(v == EMPTY_SKILL_ID for v in values[MAX_ADDITIONAL_SKILLS:]):
        return list(values[:MAX_ADDITIONAL_SKILLS])
    real = []
    for v in values:
        if v != EMPTY_SKILL_ID and v not in real:
            real.append(v)
    real = real[:MAX_ADDITIONAL_SKILLS]
    return real + [EMPTY_SKILL_ID] * (MAX_ADDITIONAL_SKILLS - len(real)) if len(values) else real

def learned_skill_ids(player: dict) -> list[int]:
    """The saved ordered slots are authoritative, including an empty list.

    Some inherited detail snapshots carry all native skills in
    ``additional_skill`` (up to ten entries). That field must never replace an
    existing ``additional_skill_id`` list. No sorting or set conversion is
    allowed: each list position is a particular training slot. Empty slots use
    the native marker 74 and may occur more than once without being skills.
    """
    if 'additional_skill_id' in player:
        values = player['additional_skill_id']
    else:
        legacy = player.get('additional_skill', [])
        values = legacy if isinstance(legacy, list) and len(legacy) <= LEGACY_SKILL_ALIAS_LIMIT else []
    values = fit_native_slots(values)
    if (not isinstance(values, list) or len(values) > MAX_ADDITIONAL_SKILLS
            or any(type(v) is not int or not 0 <= v < len(SKILL_NAMES) for v in values)
            or len(set(v for v in values if v != EMPTY_SKILL_ID)) !=
               sum(v != EMPTY_SKILL_ID for v in values)):
        raise ValueError('invalid saved additional skill slots')
    return list(values)


def _overlay_learned_skill_flags(parameters: list, skill_ids: list[int]) -> list:
    """Overlay flags in a caller-owned 147-entry parameter copy."""
    for skill_id in skill_ids:
        index = PARAMETER_BY_SKILL.get(skill_id)
        if index is not None and index < len(parameters):
            parameters[index] = 1
    return parameters


def apply_wire(player: dict, shape: str = 'login') -> dict:
    """Synchronize aliases in an already-copied wire object, never the save."""
    values = learned_skill_ids(player)
    if 'additional_skill_id' in player or shape in ('list', 'detail'):
        player['additional_skill_id'] = list(values)
    if 'additional_skill' in player or shape == 'detail':
        player['additional_skill'] = list(values)
    if 'is_skill_added' in player or shape == 'detail':
        player['is_skill_added'] = 'YES' if any(v != EMPTY_SKILL_ID for v in values) else 'NO'
    # The stored parameters hold innate flags only. The client's cold-start
    # player object needs the learned flags too, so overlay last, after any
    # card normalization, and never write the overlay back to SQLite.
    if isinstance(player.get('parameters'), list) and len(player['parameters']) == 147:
        player['parameters'] = _overlay_learned_skill_flags(list(player['parameters']), values)
    return player


def match_parameters(player: dict, parameters: list) -> list:
    """Overlay learned flags on a copy; never bake them into innate skills."""
    out = list(parameters)
    if len(out) != 147:
        return out
    return _overlay_learned_skill_flags(out, learned_skill_ids(player))


def selectable_skill_ids(player: dict | None = None) -> list[int]:
    excluded = set()
    if player is not None:
        from player_parameters import owned_parameters
        excluded = innate_skill_ids(owned_parameters(player)) | set(learned_skill_ids(player))
    return sorted(SELECTABLE_SKILL_IDS - excluded)


def catalog(player: dict | None = None) -> list[dict]:
    """Stable choice data for the local selector; IDs are NOT parameter indices.

    A mapping establishes the gateway's flag support, not a claim that every
    native animation/trigger has been verified on a physical device.
    """
    from skill_names import CHINESE_NAMES
    learned = set(learned_skill_ids(player)) if player is not None else set()
    innate = set()
    if player is not None:
        from player_parameters import owned_parameters
        innate = innate_skill_ids(owned_parameters(player))
    return [dict(id=sid, native_name=SKILL_NAMES[sid],
                 display_name=CHINESE_NAMES.get(sid) or display_name(sid),
                 special=sid in RANDOM_SPECIAL_SKILL_IDS,
                 category=next((k for k, ids in CATEGORY_SKILLS.items() if sid in ids), 'OTHER'),
                 learned=sid in learned, innate=sid in innate,
                 eligible=sid not in learned | innate, parameter_index=PARAMETER_BY_SKILL[sid])
            for sid in sorted(SELECTABLE_SKILL_IDS)]
