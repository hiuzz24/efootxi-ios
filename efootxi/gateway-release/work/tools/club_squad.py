"""Project cup-only historical club squads from existing exact card themes.

This is a project selection rule, not an official weekly starting XI. It does
not train, acquire or edit players. Parameters, skills, position proficiency,
owned instances and global affiliations stay untouched. Player-facing UI must
not display internal provenance/calibration notes.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter, defaultdict

import native_overall

SOURCE_KIND = 'project_cup_club_theme_squad'
PERSON_MASK = (1 << 18)-1
SPECIAL_KINDS = frozenset(('Legendary', 'Trending', 'Featured', 'Epic', 'Highlight'))
GENERIC_CLUBS = frozenset((0, 5807, 5985))
ROLE_NAMES = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
# params[0] is GK..CF; the next thirteen entries use a DIFFERENT enum:
# CF,SS,LWF,RWF,AMF,DMF,CMF,LMF,RMF,CB,LB,RB,GK. This is not role+1.
# Cross-checked against current constructor snapshots: Neuer p13=2, Tah
# p10=2, Kane p1=2/p2=2/p5=1; see player_operations.POSITION_ENUMS.
PROFICIENCY_INDEX = {0: 13, 1: 10, 2: 11, 3: 12, 4: 6, 5: 7, 6: 8,
                     7: 9, 8: 5, 9: 3, 10: 4, 11: 2, 12: 1}


class SquadError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode('utf8')).hexdigest()


def _id(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and str(int(value)) == value:
        value = int(value)
    if type(value) is not int or not 0 < value < 2**63:
        raise SquadError('invalid_exact_identity')
    return value


def _parameters(parameters):
    if (not isinstance(parameters, list) or len(parameters) != 147
            or any(type(value) is not int for value in parameters)
            or not 0 <= parameters[0] <= 12
            or any(value not in (0, 1, 2) for value in parameters[1:14])
            or not any(value >= 40 for value in parameters[14:41])):
        raise SquadError('incomplete_or_invalid_existing_147')
    return parameters


def _theme_proof(proof, cid, team):
    """A person's club history/roster membership alone is NOT card-theme proof."""
    return (isinstance(proof, dict) and proof.get('verified') is True
        and proof.get('source_kind') in ('official_exact_card_club_theme', 'reviewed_exact_card_club_theme')
        and str(proof.get('card_id')) == str(cid) and proof.get('club_team_id') == team
        and (isinstance(proof.get('source_url'), str) and bool(proof['source_url'].strip())
             or isinstance(proof.get('source_sha256'), str) and len(proof['source_sha256']) == 64))


def card_eligibility(team_id, row, native_cards, *, blocked_ids=(), diy_ids=(), theme_proof=None):
    """Read-only exact-CID eligibility for the AI pool, never owned replacement.

    Native metadata accepts int/string CID keys and club_team_id/native_club_id.
    Reviewed generic BASIC cards need exact-card-theme proof, not a name-only
    whitelist. A different real club or national theme is always rejected.
    """
    team = _id(team_id)
    try:
        cid = _id(row.get('card_id'))
    except (AttributeError, ValueError):
        return dict(eligible=False, reasons=['invalid_exact_identity'])
    blocked, diy = {str(value) for value in blocked_ids}, {str(value) for value in diy_ids}
    reasons = []
    if str(cid) in blocked: reasons.append('pending_or_blocked')
    if str(cid) in diy or 'diy' in str(row.get('subtype', '')).lower(): reasons.append('DIY')
    kind = row.get('kind', row.get('card_type'))
    if kind not in SPECIAL_KINDS | {'Standard'}: reasons.append('unsupported_card_kind')
    payload = row.get('payload')
    try:
        parameters = _parameters(payload.get('parameters'))
        if (payload.get('gameplayer_id') or {}).get('id') != cid:
            reasons.append('payload_full_identity_conflict')
        person = cid & PERSON_MASK
        if not person or payload.get('_base_player_id') not in (None, person):
            reasons.append('payload_person_conflict')
        if kind == 'Standard' and cid != person:
            reasons.append('not_exact_original_basic_identity')
    except (AttributeError, ValueError):
        reasons.append('incomplete_or_invalid_existing_147')
        parameters = None
    meta = native_cards.get(str(cid), native_cards.get(cid))
    projected = False
    if not isinstance(meta, dict):
        reasons.append('exact_full_CID_absent_current_native')
    else:
        native_club = meta.get('club_team_id', meta.get('native_club_id'))
        if meta.get('national_theme') is not False:
            reasons.append('national_or_unverified_theme')
        from player_teams import card_base_teams
        formal_club = card_base_teams(payload)[0] if isinstance(payload, dict) else None
        if native_club == team:
            if formal_club not in GENERIC_CLUBS | {team}:
                reasons.append('conflicting_real_payload_club')
            projected = formal_club != team
        elif (kind == 'Standard' and native_club in GENERIC_CLUBS
              and formal_club in GENERIC_CLUBS | {team} and _theme_proof(theme_proof, cid, team)):
            projected = True
        else:
            reasons.append('exact_card_not_verified_as_this_club_theme')
    return dict(eligible=not reasons, reasons=sorted(set(reasons)), card_id=str(cid),
                person_id=cid & PERSON_MASK, kind=kind, private_club_projection=projected)


def build_pool(team_id, rows, *, native_cards, blocked_ids=(), diy_ids=(), reviewed_basics=()):
    """Choose each person's highest existing OTHER card, else original basic.

    A reviewed_basics item supplies payload + exact_card_theme_evidence. An
    existing official basic is required; no basic ID or parameters are invented.
    """
    team = _id(team_id)
    blocked, diy = tuple(blocked_ids), tuple(diy_ids)
    entries = [(row, None) for row in rows]
    for basic in reviewed_basics:
        entries.append((dict(card_id=basic.get('card_id'), payload=basic.get('payload'), kind='Standard'),
                        basic.get('exact_card_theme_evidence')))
    accepted, rejected, seen = defaultdict(list), [], set()
    for row, proof in sorted(entries, key=lambda pair: str(pair[0].get('card_id'))):
        check = card_eligibility(team, row, native_cards, blocked_ids=blocked, diy_ids=diy, theme_proof=proof)
        cid = check.get('card_id')
        if cid in seen:
            raise SquadError('duplicate_exact_card_definition')
        if cid is not None: seen.add(cid)
        if not check['eligible']:
            rejected.append(dict(card_id=cid, reasons=check['reasons']))
            continue
        payload = copy.deepcopy(row['payload']); params = payload['parameters']
        score, source = payload.get('_overall'), 'catalogue_overall'
        if type(score) is not int or not 40 <= score <= 150:
            score, source = native_overall.rating(params), 'native_rating_of_existing_147'
        meta = native_cards.get(cid, native_cards.get(int(cid)))
        theme = (dict(source_kind='current_native_exact_card_club_theme', card_id=cid, club_team_id=team,
                      native_record_sha256=meta.get('native_record_sha256'))
                 if not proof else copy.deepcopy(proof))
        candidate = dict(card_id=cid, person_id=int(cid) & PERSON_MASK, kind=check['kind'],
            subtype=row.get('subtype'), overall=score, score_source=source,
            primary_position=params[0], position_proficiencies={str(role):params[index]
                for role,index in PROFICIENCY_INDEX.items()}, name=meta.get('name', cid),
            payload=payload, parameters_sha256=digest(params), source_payload_sha256=digest(payload),
            club_theme_evidence=theme, private_club_projection=check['private_club_projection'])
        accepted[candidate['person_id']].append(candidate)
    players, alternatives = [], {}
    for person in sorted(accepted):
        candidates = sorted(accepted[person], key=lambda row:(row['kind']=='Standard', -row['overall'], int(row['card_id'])))
        players.append(candidates[0]); alternatives[str(person)] = [row['card_id'] for row in candidates]
    players.sort(key=lambda row:(-row['overall'], int(row['card_id'])))
    return dict(schema=1, team_id=team, source_kind=SOURCE_KIND, players=players,
        eligible_card_count=sum(map(len, accepted.values())), eligible_distinct_people=len(players),
        same_person_alternatives=alternatives, rejected=rejected,
        rejection_counts=dict(Counter(reason for row in rejected for reason in row['reasons'])),
        selection_rule='highest_existing_other_card_then_original_basic',
        official_default_roster=False, runtime_enabled=False)


def _geometry(formation):
    slots = formation.get('slots')
    if (formation.get('verified_native_geometry') is not True or not isinstance(slots, list)
            or len(slots) != 11 or [slot.get('index') for slot in slots] != list(range(11))):
        raise SquadError('eleven_verified_native_geometry_slots_required')
    for slot in slots:
        if (type(slot.get('role')) is not int or not 0 <= slot['role'] <= 12
                or type(slot.get('position_x')) is not int or not 0 <= slot['position_x'] <= 52
                or type(slot.get('position_y')) is not int or not 0 <= slot['position_y'] <= 104):
            raise SquadError('invalid_native_geometry')
    if sum(slot['role'] == 0 for slot in slots) != 1:
        raise SquadError('one_native_keeper_slot_required')
    return slots


def assign(players, slots):
    """Exact maximum-weight bipartite assignment, O(N*2^11*11).

    Lexicographic objective: full-proficiency count, sum of native slot ratings,
    existing overall, primary-position count. A zero proficiency has no edge.
    Each input card is already the fixed highest existing card for that person.
    """
    if not 1 <= len(slots) <= 11:
        raise SquadError('invalid_assignment_size')
    people = [row['person_id'] for row in players]
    if len(set(people)) != len(people):
        raise SquadError('assignment_repeats_person')
    ordered = sorted(players, key=lambda row:int(row['card_id']))
    edges = {}
    for index, slot in enumerate(slots):
        role = slot['role']; available = []
        for pi, player in enumerate(ordered):
            params = _parameters(player['payload']['parameters'])
            prof = params[PROFICIENCY_INDEX[role]]
            if prof:
                available.append(pi)
                edges[pi, index] = (int(prof == 2), native_overall.rating(params, position=role),
                                    player['overall'], int(params[0] == role))
        if not available:
            return dict(complete=False, reason='uncovered_role', uncovered_roles=[role], assignments=[])
    # Maximum cardinality first: reject impossible formations before running
    # the weighted DP, including Hall conflicts despite every slot having an edge.
    holder = {}
    def augment(slot_index, visited):
        for pi in range(len(ordered)):
            if (pi, slot_index) not in edges or pi in visited: continue
            visited.add(pi)
            if pi not in holder or augment(holder[pi], visited):
                holder[pi] = slot_index
                return True
        return False
    if sum(augment(index, set()) for index in range(len(slots))) != len(slots):
        return dict(complete=False, reason='insufficient_distinct_position_coverage', assignments=[],
                    maximum_covered_slots=len(holder))
    zero = (0, 0, 0, 0)
    dp = {0:(zero, ())}
    for pi, player in enumerate(ordered):
        updated = dict(dp)
        for mask, (score, chosen) in dp.items():
            for si in range(len(slots)):
                if mask & (1 << si) or (pi, si) not in edges: continue
                target = mask | (1 << si)
                value = tuple(a+b for a,b in zip(score, edges[pi, si]))
                selection = tuple(sorted(chosen+((si, pi),)))
                previous = updated.get(target)
                if previous is None or value > previous[0] or value == previous[0] and selection < previous[1]:
                    updated[target] = (value, selection)
        dp = updated
    score, selected = dp[(1 << len(slots))-1]
    result = []
    for si, pi in selected:
        player = ordered[pi]; role = slots[si]['role']; params = player['payload']['parameters']
        result.append(dict(slot_index=slots[si].get('index', si), role=role, role_name=ROLE_NAMES[role],
            card_id=player['card_id'], person_id=player['person_id'], name=player['name'],
            proficiency=params[PROFICIENCY_INDEX[role]], native_slot_rating=edges[pi, si][1]))
    return dict(complete=True, assignments=result, score=list(score),
                method='exact_bipartite_subset_dynamic_programming')


def _bench(players, xi_ids, max_players):
    remaining = sorted((row for row in players if row['card_id'] not in xi_ids),
                       key=lambda row:(-row['overall'], int(row['card_id'])))
    selected = []
    def pick(predicate):
        if len(selected)+11 >= max_players: return
        row = next((row for row in remaining if row not in selected and predicate(row)), None)
        if row is not None: selected.append(row)
    pick(lambda row:row['payload']['parameters'][PROFICIENCY_INDEX[0]] > 0)
    for line in ((1, 2, 3), (4, 5, 6, 7, 8), (9, 10, 11, 12)):
        pick(lambda row:any(row['payload']['parameters'][PROFICIENCY_INDEX[role]] > 0 for role in line))
    for row in remaining:
        if len(selected)+11 >= max_players: break
        if row not in selected:
            # One reserve goalkeeper is useful; filling a bench with keepers
            # simply to hit 23 would reduce real outfield cover.
            if row['primary_position'] == 0 and any(p['primary_position'] == 0 for p in selected): continue
            selected.append(row)
    return [row['card_id'] for row in selected]


def plan(pool, formations, *, preferred_formation_key=None, max_players=23):
    if type(max_players) is not int or not 11 <= max_players <= 23:
        raise SquadError('native_club_squad_limit_is_11_to_23')
    players = pool['players']
    base = dict(schema=1, team_id=pool['team_id'], source_kind=SOURCE_KIND, runtime_enabled=False,
                official_default_roster=False, pool_people=len(players), ready=False)
    if len(players) < 11:
        return dict(base, reason='fewer_than_eleven_eligible_people', missing_people=11-len(players))
    candidates = []
    for source in formations:
        slots = _geometry(source)
        candidates.append((source, slots))
    candidates.sort(key=lambda item:(str(item[0].get('key')) != str(preferred_formation_key),
                                      int(item[0].get('source_team_id', 0)), str(item[0].get('key'))))
    seen, feasible, failures = set(), [], []
    for source, slots in candidates:
        geometry_key = digest(slots)
        if geometry_key in seen: continue
        seen.add(geometry_key)
        outcome = assign(players, slots)
        if not outcome['complete']:
            failures.append(dict(key=source.get('key'), **outcome))
            continue
        feasible.append((source, slots, outcome))
        if str(source.get('key')) == str(preferred_formation_key): break
    if not feasible:
        return dict(base, reason='no_verified_native_formation_fits_existing_proficiencies',
                    formation_failures=failures)
    source, slots, outcome = max(feasible, key=lambda item:(
        str(item[0].get('key')) == str(preferred_formation_key), tuple(item[2]['score']),
        -int(item[0].get('source_team_id', 0))))
    xi = [row['card_id'] for row in outcome['assignments']]
    bench = _bench(players, set(xi), min(max_players, len(players)))
    return dict(base, ready=True, formation=copy.deepcopy(source), xi=outcome['assignments'],
                assignment_score=outcome['score'], bench_card_ids=bench, player_card_ids=xi+bench,
                roster_count=len(xi)+len(bench), preferred_native_formation_used=
                str(source.get('key')) == str(preferred_formation_key),
                position_training_applied=False, parameters_modified=False)


def build_binding(pool, planned, *, coach, expected_native_coach_id, template,
                  display_name, short_name=''):
    """Build complete CPU-only native wire; no inventory or global DB writes."""
    import cup_opponent_bindings as binding
    from cup_service import fingerprint
    if planned.get('ready') is not True or planned.get('team_id') != pool['team_id']:
        raise SquadError('club_squad_not_ready')
    team = pool['team_id']; coach_id = _id(expected_native_coach_id)
    if (coach.get('coach_id') or {}).get('id') != coach_id:
        raise SquadError('exact_current_team_coach_required')
    source_players = {row['card_id']:row for row in pool['players']}
    players, choices, assignments = [], [], []
    for index, cid in enumerate(planned['player_card_ids']):
        source = source_players[cid]
        player = {key:copy.deepcopy(value) for key,value in source['payload'].items()
                  if not str(key).startswith('_')}
        player['gameplayer_id'] = binding.player_identity(team, int(cid), index)
        player['uniform_number'] = index+1  # Project cup roster numbering only.
        if source['private_club_projection']:
            player['initial_base_team_id'] = team
        if digest(player['parameters']) != source['parameters_sha256']:
            raise SquadError('existing_player_parameters_changed')
        players.append(player)
        assignments.append(dict(slot=index, captain=index==0, shirt_number=index+1, role_flags_raw=0))
        choices.append(dict(slot=index, person_id=source['person_id'], selected_card_id=cid,
            original_card_id=cid if source['kind']=='Standard' else None,
            choice='original_standard' if source['kind']=='Standard' else 'other_card',
            source='existing_exact_club_card_147', parameters_sha256=source['parameters_sha256'],
            source_payload_sha256=source['source_payload_sha256'], club_theme_evidence=source['club_theme_evidence']))
    geometry = [{key:slot[key] for key in ('role', 'position_x', 'position_y')}
                for slot in _geometry(planned['formation'])]
    manager = copy.deepcopy(coach)
    manager['coach_id'] = binding.coach_identity(team, coach_id)
    if not manager.get('initial_base_team_id'): manager['initial_base_team_id'] = team
    gameplan = binding._gameplan(template, geometry, assignments, manager)
    team_data = copy.deepcopy(template.get('team_data') or {})
    team_data.update(base_team_id=team, team_name=display_name, team_name_short=short_name)
    payload = dict(team_data=team_data, player_list=players, coach_data=manager, user_info=[],
        squad_data=dict(player_list=[dict(gameplayer_id=copy.deepcopy(p['gameplayer_id']), uniform_number=p['uniform_number']) for p in players],
            coach=[dict(coach_id=copy.deepcopy(manager['coach_id']))], squad_gameplan=gameplan),
        side='AWAY', cpu_level='NORMAL', msgid='CMD_GET_VSCOM_OPPONENT', result='NOERR')
    binding.validate_payload(payload, team, [int(cid) for cid in planned['player_card_ids']], coach_id)
    return dict(schema=1, source_kind=SOURCE_KIND, roster_verified=True, schema_validated=True,
        native_tactics_verified=True, match_binding_ready=True, selected_card_rule='highest_existing_eligible_overall',
        official_default_roster=False, official_roster_verified=False, runtime_enabled=False, allowed_modes=['UCL'],
        opponent=payload, card_choices=choices, club_squad_plan=copy.deepcopy(planned),
        provenance=dict(payload_sha256=fingerprint(payload), native_coach_id=str(coach_id),
                        source_kind=SOURCE_KIND),
        verification=dict(scope='exact_existing_card_themes_native_geometry_and_complete_JSON_layout',
            parameters_unchanged=True, owned_state_changed=False, global_affiliations_changed=False,
            native_device_match_played=False, official_weekly_lineup_claimed=False,
            captain_and_shirt_numbers='project_cup_only_roster', set_piece_mapping_verified=False))
