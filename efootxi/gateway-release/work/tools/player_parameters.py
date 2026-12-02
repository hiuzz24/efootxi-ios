"""Versioned player parameter layouts (E19/E23).

11.0.1 owned replies contain 145 items; 11.1.0 uses 147. ZIRU's static table
adds four zero items to the old layout. Current owned responses insert the two
new native skill fields before ABILITY1..3; abilities and training stay intact.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

try:
    from official_player_defaults import VERIFIED_INITIAL
except ImportError:
    # iOS R2 loader compiles this file before the gateway tools folder is on sys.path (x35).
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    from official_player_defaults import VERIFIED_INITIAL

# Test-client 147-slot layout. The bundled legal START_GAME capture carries
# these slots; foot/style repairs are additionally supported by the card-table
# versus owned-array audit. Engine behaviour still requires device regression.
# Weak-foot values deliberately remain the observed native 0..3 enumeration.
REPAIR_BUILD = 'EFX-20261028-R2'
IDENTITY_SLOTS = {'weak_accuracy': 33, 'foot': 43, 'weak_usage': 45,
                  'attack_style': 61, 'defence_style': 62}
POLICY_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-card-policy.json'
POLICY_COLUMNS = ('kind', 'cap', 'foot', 'weak_accuracy', 'weak_usage', 'attack_style', 'defence_style')
KNOWN_KINDS = {'Standard', 'Legendary', 'Featured', 'Epic', 'Highlight', 'Trending'}
# Exact EFHUB detail record observed on 2026-11-13 for Provedel's Show Time card.
REVIEWED_LEVEL_CAPS = {'106795972530896': 29}


def validate_policy(document):
    if (not isinstance(document, dict) or document.get('schema') != 1
            or document.get('columns') != list(POLICY_COLUMNS)
            or not isinstance(document.get('cards'), dict)):
        raise ValueError('invalid efootxi card policy')
    for pid, row in document['cards'].items():
        if (not isinstance(pid, str) or not pid.isdigit() or int(pid) <= 0
                or not isinstance(row, list) or len(row) != len(POLICY_COLUMNS)
                or row[0] not in KNOWN_KINDS
                or any(type(value) is not int for value in row[1:])
                or not 1 <= row[1] <= 1000 or row[2] not in (0, 1)
                or not 0 <= row[3] <= 3 or not 0 <= row[4] <= 3
                or not 0 <= row[5] <= 35 or not 0 <= row[6] <= 35
                or (row[0] == 'Trending' and row[1] != 1)):
            raise ValueError('invalid card policy row: ' + str(pid))
    return document


@functools.lru_cache(maxsize=1)
def base_policy():
    """Small, versioned facts, independent of the large external card cache."""
    if not POLICY_FILE.is_file():
        return {'schema': 1, 'columns': list(POLICY_COLUMNS), 'cards': {}}
    return validate_policy(json.loads(POLICY_FILE.read_text(encoding='utf-8')))


def core_card_policy():
    """Original/catalog facts for legacy migrations, excluding independent DIY gifts."""
    import player_catalog
    import inventory_supplement
    return inventory_supplement.extend_policy(player_catalog.extend_policy(base_policy()))


def with_reviewed_level_caps(document):
    cards = document['cards']
    corrected = {cid: [cards[cid][0], cap, *cards[cid][2:]]
                 for cid, cap in REVIEWED_LEVEL_CAPS.items()
                 if cid in cards and cards[cid][1] == 1}
    return dict(document, cards=cards | corrected) if corrected else document


@functools.lru_cache(maxsize=1)
def card_policy():
    """Runtime facts, including separately registered DIY cards."""
    import diy_cards
    import selected_weekly
    import weekly_card_catalog
    core = with_reviewed_level_caps(core_card_policy())
    return weekly_card_catalog.extend_policy(selected_weekly.extend_policy(diy_cards.extend_policy(core)))


def policy_for(player, policy=None):
    cards = (card_policy() if policy is None else policy)['cards']
    return cards.get(str((player.get('gameplayer_id') or {}).get('id')))


def card_details(card_id, policy=None):
    """Stable small UI API; callers paginate owned cards before resolving it."""
    document = card_policy() if policy is None else policy
    pid = str(card_id)
    row = document['cards'].get(pid)
    if row is None:
        return None
    label = document.get('labels', {}).get(pid, [pid, None])
    return dict(zip(POLICY_COLUMNS, row), card_id=pid, name=label[0], age=label[1])


def owned_style(player, facts):
    """Keep a validated per-copy editor override across storage and replies."""
    baseline = player.get('_editor_baseline')
    fields = baseline.get('fields') if isinstance(baseline, dict) else None
    entry = fields.get('style') if isinstance(fields, dict) else None
    edited = entry.get('last') if isinstance(entry, dict) and entry.get('kind') == 'style' else None
    if (isinstance(edited, list) and len(edited) == 2
            and all(type(value) is int and 0 <= value <= 35 for value in edited)):
        return edited
    return facts[5:7]


def validate_weak_foot(parameters):
    """Validate, never shift 0..3 to the UI's displayed ordinal 1..4."""
    if len(parameters) != 147:
        raise ValueError('expected native 147-parameter player layout')
    if any(type(parameters[index]) is not int or not 0 <= parameters[index] <= 3
           for index in (33, 45)):
        raise ValueError('invalid weak-foot enumeration')

BOOSTER_OFFSET = {145: 142, 147: 144, 149: 142}
# Local record field widths: slot0 bits308..315, slot1 bits288..297, slot2 (11.1.0 ABILITY3).
BOOSTER_LIMITS = (1023, 1023, 1023)

# eFHUB reports Ricardo Quaresma's 2026 Highlight as boostId=1038,
# boostId2=0: slot 1 is the fixed ID 38 and slot 2 is an open empty slot.
# The old V9 importer stored the second slot as absent (0), so the native
# training screen saw a single-booster card.  Keep this narrow/known override;
# do not infer a second slot for every card with a zero.
KNOWN_BOOSTER_SLOT_REPAIRS = {
    '88045487395246': (38, 136),
    # User-confirmed exact versions, 2026-10-24. Cached boostId2=0 says
    # no preassigned second effect; it does not encode crafting capacity.
    '88045755960823': (206, 136),  # Diego Forlan
    '106800804376628': (82, 136),  # Raphinha
    '106800804418912': (38, 136),  # Desire Doue
    '106802146570881': (201, 136),  # Felix Nmecha
    '88046292744140': (206, 136),  # Sunil Chhetri
    '106805636276176': (34, 136),  # Fergus Tierney
    '106805636275068': (42, 136),  # Iklas Sanron
}

# These exact versions were confirmed as five-star cards by the user.
KNOWN_FIVE_STAR_REPAIRS = frozenset(('106805636276176', '106805636275068'))


def repair_known_card_rarity(player: dict) -> dict:
    if not isinstance(player, dict):
        return player
    ident = player.get('gameplayer_id') or {}
    card_id = str(ident.get('id')) if isinstance(ident, dict) else ''
    if (card_id in KNOWN_FIVE_STAR_REPAIRS
            and type(player.get('default_rarity')) is int
            and 1 <= player['default_rarity'] <= 5):
        player['default_rarity'] = 5
    return player


def repair_known_booster_slots(player: dict) -> dict:
    """Apply exact-card booster-slot corrections without touching trained data."""
    if not isinstance(player, dict):
        return player
    normalized = normalize_editor_booster_layout(player)
    if normalized is not player:
        player.update(normalized)
    if player.get(VERIFIED_INITIAL):
        return player
    repair_known_card_rarity(player)
    ident = player.get('gameplayer_id') or {}
    card_id = str(ident.get('id')) if isinstance(ident, dict) else ''
    repair = KNOWN_BOOSTER_SLOT_REPAIRS.get(card_id)
    if repair is None or len(player.get('parameters') or []) != 147:
        return player
    initial = player.get('initial_booster_id_list')
    params = player.get('parameters')
    if not isinstance(initial, list) or len(initial) != 3:
        return player
    first, empty = repair
    if (initial[0] == first and params[144] == first and initial[1] in (0, 136)
            and initial[2] == 0 and params[146] == 0
            and type(params[145]) is int and 0 <= params[145] <= 1023):
        initial[1] = empty
        # Correct capability metadata even when a player already crafted an
        # effect. Never replace that active choice with the empty marker.
        if params[145] in (0, 136):
            params[145] = empty
    return player



def repair_known_skill_flags(player: dict) -> dict:
    """Restore the documented innate PHYSICAL_TACKLE flag for B16 cards.

    The three defenders were shipped without parameter 125 even though the
    reference cards carry 强力抢断.  This is a narrow, name-addressed repair; it
    never removes a skill and never changes another card.
    """
    if not isinstance(player, dict):
        return player
    ident = player.get('gameplayer_id') or {}
    card_id = str(ident.get('id')) if isinstance(ident, dict) else ''
    if not card_id:
        return player
    labels = card_policy().get('labels') or {}
    label = labels.get(card_id) or []
    name = str(label[0]) if label else ''
    if not any(key in name for key in ('德罗西', '博努奇', '基耶利尼')):
        return player
    params = player.get('parameters')
    if not isinstance(params, list) or len(params) <= 125:
        return player
    if type(params[125]) is int and params[125] == 1:
        return player
    params[125] = 1
    skills = player.get('_skills')
    if not isinstance(skills, list):
        player['_skills'] = ['physicalTackle']
    elif 'physicalTackle' not in skills:
        skills.append('physicalTackle')
    return player


_LEGACY_SNAP_STRIKE_IDS = frozenset({
    88045755960771,  # Francesco Totti
    88045755960810,  # Ruud Gullit
    88045755960841,  # Adriano
    88045755964138,  # Andriy Shevchenko
})

# Exact source cache in the new1951 Liedholm profile. The separate explicit
# author list names skill70/进攻号手, and its native147 flag131 is already1.
# Keep the immutable definition/owned bytes; only this stale cache view loses
# the name before the ordinary normalization below.
_LIEDHOLM_STALE_SKILLS = (
    'blocker','captaincy','cutBehindTurn','earlyCross','fightingSpirit',
    'headingSkill','interception','manMarking','oneTouchPass','slidingTackle',
    'weightedPass',
)


def _normalize_card_skill_flags(player: dict, params: list) -> list:
    """Align card-cache skill names with the current engine's flag indices.

    The imported catalogue records ``attackTrigger`` on flag 128 and
    ``gameChangingPass`` on flag 131, but the shipped engine labels 128 as
    Willpower and 131 as Attack Trigger. Cards therefore displayed the wrong
    name (''进攻号手'' appeared as ''百折不挠''). Four exact official versions
    also had Snap Strike imported into 136 instead of 134. Learned flags are
    projected separately after these innate corrections.
    """
    skills = player.get('_skills')
    if len(params) != 147:
        return params
    identity = player.get('gameplayer_id')
    card_id = identity.get('id') if isinstance(identity, dict) else None
    if type(card_id) is int and card_id in _LEGACY_SNAP_STRIKE_IDS and params[134] == 0:
        params[134] = 1
        if params[136] == 1 and (not isinstance(skills, list) or 'springCut' not in skills):
            params[136] = 0
    if not isinstance(skills, list):
        return params
    names = {value for value in skills if isinstance(value, str)}
    if (card_id == 90035131980597 and params[131] == 1
            and tuple(skills) == _LIEDHOLM_STALE_SKILLS):
        names.add('attackTrigger')
    if 'attackTrigger' in names:
        params[131] = 1
        params[128] = 0
    else:
        params[131] = 0
    params[128] = 1 if 'willPower' in names else 0
    if 'gameChangingPass' in names:
        params[117] = 1
    return params


def normalize_editor_booster_layout(player: dict) -> dict:
    """Move only proven legacy zero-slot editor rows to native slots zero/one.

    Official rows and unknown three-effect saves are never rearranged. The
    legacy editor journal proves these effects belong to the two added rows;
    their values, order and official initial metadata are retained.
    """
    if not isinstance(player, dict) or player.get('initial_booster_id_list') != [0, 0, 0]:
        return player
    added = player.get('_editor_added_slots')
    params = player.get('parameters')
    if (not isinstance(added, list) or any(type(slot) is not int for slot in added)
            or added not in ([1], [1, 2]) or not isinstance(params, list) or len(params) != 147
            or params[144] != 0 or (added == [1] and params[146] != 0)):
        return player
    out = dict(player)
    out['parameters'] = list(params)
    out['parameters'][144:147] = [params[145], params[146], 0]
    out['_editor_added_slots'] = [slot - 1 for slot in added]
    out['_editor_booster_layout'] = 2
    return out


def owned_parameters(player: dict, policy=None) -> list:
    """Return a copy suitable for owned-card commands.

    Preserve unknown layouts, nonzero extensions and trained booster values.
    A length alone is insufficient evidence that an array is a static record.
    """
    player = normalize_editor_booster_layout(player)
    params = list(player.get('parameters') or [])
    boosters = player.get('initial_booster_id_list')
    offset = BOOSTER_OFFSET.get(len(params))
    known = len(params) in (145, 147) or (len(params) == 149 and params[145:] == [0, 0, 0, 0])
    if (known and offset is not None and isinstance(boosters, list) and len(boosters) == 3
            and all(type(v) is int and 0 <= v <= limit
                    for v, limit in zip(boosters[:len(BOOSTER_LIMITS)], BOOSTER_LIMITS))):
        for n, limit in enumerate(BOOSTER_LIMITS):
            # The static first-booster field is 8-bit, but the owned runtime
            # ABILITY1 field is 10-bit. An original empty first slot (136)
            # can receive the same full-ID choices as the other owned slots.
            if n == 0 and (boosters[n] == 136 or n in (player.get('_editor_added_slots') or [])):
                limit = 1023
            value = params[offset+n]
            # Fill missing innate boosters and replace the out-of-range IDs
            # left by the external importer. A valid nonzero trained choice
            # may differ from the innate list and must survive serialization.
            if type(value) is int and (value == 0 or value < 0 or value > limit):
                params[offset+n] = boosters[n]
    if len(params) == 149 and params[145:] == [0, 0, 0, 0] and isinstance(boosters, list) and len(boosters) == 3:
        params = params[:145]
    # 11.1.0's native enum adds CONGO/INDUS at 142/143. ABILITY1..3
    # move from 142..144 to 144..146 (E23 native registration evidence).
    # Convert before returning any owned response, including trained cards.
    if len(params) == 145:
        params = params[:142] + [0, 0] + params[142:145]
    # Editor overrides use the output layout after converting legacy arrays.
    # Reusing the input offset would overwrite CONGO/INDUS instead of ABILITY2/3.
    offset = BOOSTER_OFFSET.get(len(params))
    if player.get(VERIFIED_INITIAL):
        # efootxi 1.8 verified-initial cards skip the fact repairs; iOS EFX panel choices still apply.
        return _efx_overrides(player, params, offset)
    # Match replies have no separate play_style or preferredFoot fields.
    # Apply immutable, card-specific facts at the common serialization boundary
    # so new draws, GP purchases, owned cards and opponents use the same values.
    # Do not change abilities, weak-foot grades, learned skills or boosters.
    facts = policy_for(player, policy) if len(params) == 147 else None
    if facts is not None:
        params[43] = facts[2]
        params[61], params[62] = owned_style(player, facts)
    if len(params) == 147:
        params[61], params[62] = style_pair(params[61], params[62])
        # Efootxi panel (25 Oct): a style chosen in the in-game editor wins over the card facts.
        chosen = player.get('_efootxi_style')
        if not (isinstance(chosen, list) and len(chosen) == 2 and all(type(v) is int and 0 <= v <= 40 for v in chosen)):
            ps = player.get('play_style')
            if isinstance(ps, list) and len(ps) == 2 and all(type(v) is int and 0 <= v <= 40 for v in ps) and ps != [0, 0]:
                chosen = ps
        if isinstance(chosen, list) and len(chosen) == 2 and all(type(v) is int and 0 <= v <= 40 for v in chosen):
            params[61], params[62] = chosen
        # Efootxi panel: boosters override (slots 1, 2, 3) at offsets 144, 145, 146
        chosen_bst = player.get('_efootxi_boosters')
        if isinstance(chosen_bst, list) and offset is not None:
            for idx in range(min(3, len(chosen_bst))):
                if type(chosen_bst[idx]) is int and 0 <= chosen_bst[idx] <= 1023:
                    params[offset+idx] = chosen_bst[idx]
    # These repairs belong to the returned projection. Commands may inspect
    # parameters before persisting another field on the same player object.
    # Keep both the source flags and its private skill-name list unchanged.
    projected = {**player, 'parameters': params}
    if isinstance(boosters, list):
        projected['initial_booster_id_list'] = list(boosters)
    repair_known_booster_slots(projected)
    if isinstance(projected.get('_skills'), list):
        projected['_skills'] = list(projected['_skills'])
    repair_known_skill_flags(projected)
    return _normalize_card_skill_flags(projected, params)


def _efx_overrides(player, params, offset):
    """iOS EFX panel: a style/boosters chosen in the in-game editor win over card facts."""
    if len(params) != 147:
        return params
    chosen = player.get('_efootxi_style')
    if not (isinstance(chosen, list) and len(chosen) == 2 and all(type(v) is int and 0 <= v <= 40 for v in chosen)):
        ps = player.get('play_style')
        if isinstance(ps, list) and len(ps) == 2 and all(type(v) is int and 0 <= v <= 40 for v in ps) and ps != [0, 0]:
            chosen = ps
    if isinstance(chosen, list) and len(chosen) == 2 and all(type(v) is int and 0 <= v <= 40 for v in chosen):
        params[61], params[62] = chosen
    chosen_bst = player.get('_efootxi_boosters')
    if isinstance(chosen_bst, list) and offset is not None:
        for idx in range(min(3, len(chosen_bst))):
            if type(chosen_bst[idx]) is int and 0 <= chosen_bst[idx] <= 1023:
                params[offset+idx] = chosen_bst[idx]
    return params


def style_pair(attack, defence):
    """[0, X] with X an attacking style (1..22) is a misplaced pair in some imported facts
    (192 cards, e.g. goalkeepers [0, 16] and centre-backs [0, 9]): the client then shows no
    playing style. Move it to the attacking slot; the defensive slot is filled for display.
    Every other pair is returned unchanged (24 Oct)."""
    if attack == 0 and type(defence) is int and 1 <= defence <= 22:
        return defence, 0
    return attack, defence


def write_initial_boosters(parameters: list, boosters: list) -> None:
    """Write an assembled card's innate boosters in its known layout."""
    offset = BOOSTER_OFFSET.get(len(parameters))
    if offset is None:
        raise ValueError(f'unknown player parameter layout: {len(parameters)}')
    parameters[offset:offset+3] = boosters[:3]


def project_editor_booster_slots(player: dict) -> None:
    """Advertise editor-opened slots on a private owned-response copy only.

    The native owned model uses initial_booster_id_list to decide which rows
    can be trained, independently of the active ability IDs in parameters.
    Keep the stored official list unchanged; 136 is its native empty marker.
    Unknown/corrupt layouts do not gain a training capability during LOGIN.
    """
    added = player.get('_editor_added_slots')
    if not added:
        return
    initial, params = player.get('initial_booster_id_list'), player.get('parameters')
    if (not isinstance(added, list)
            or any(type(slot) is not int or slot not in (0, 1, 2) for slot in added)
            or len(added) != len(set(added))
            or not isinstance(initial, list) or len(initial) != 3
            or any(type(value) is not int or not 0 <= value <= 1023 for value in initial)
            or not isinstance(params, list) or len(params) != 147
            or any(type(value) is not int or not 0 <= value <= 1023 for value in params[144:147])
            or any(initial[slot] != 0 or params[144+slot] == 0 for slot in added)):
        return
    # A card has at most two total booster slots, including all fixed slots.
    if sum(initial[slot] != 0 or params[144+slot] != 0 for slot in range(3)) > 2:
        return
    projected = list(initial)
    for slot in added:
        projected[slot] = 136
    player['initial_booster_id_list'] = projected
