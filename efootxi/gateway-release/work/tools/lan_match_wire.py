"""Read-only LAN match DTOs on the current efootxi owned-player contract.

The donor LAN-MATCH-010 demonstrates the rendezvous shape, not current native
compatibility. No VSCOM start, match settlement, inventory mutation or identity
substitution is used here. Native connection checks remain the session's job.
"""
from __future__ import annotations

import copy

import club_store as store
import coach_affiliations
import motion_policy
import myleague_plan
import player_skills
from player_identity import lineup_person_id
from player_parameters import owned_parameters


class LanWireError(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# Original6990938 masks each of five phase scores to eight bits, then sums
# them into the PVP terminal statistic. The fifth phase is the shoot-out.
NATIVE_PVP_SCORE_MAX = 5*255


def positive(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise LanWireError('invalid_lan_identity')
    return value


def _refs(rows, *, empty=False):
    if not isinstance(rows, list) or not 11 <= len(rows) <= 40:
        raise LanWireError('invalid_lan_roster')
    result, people = [], set()
    for row in rows:
        ref = row.get('gameplayer_id') if isinstance(row, dict) else None
        if not isinstance(ref, dict) or set(ref) != {'id', 'serial'}:
            raise LanWireError('invalid_lan_roster_reference')
        cid, serial = ref['id'], ref['serial']
        if empty and type(cid) is int and type(serial) is int and cid == serial == 0:
            continue
        positive(cid)
        positive(serial)
        person = lineup_person_id(cid)
        # iOS (x35): saves may field two cards of one person (allowed on iOS since x17).
        if not person or (cid, serial) in result:
            raise LanWireError('duplicate_lan_player')
        people.add(person)
        result.append((cid, serial))
    if len(result) < 11:
        raise LanWireError('incomplete_lan_squad')
    return result


def build_local_squad(logic, request, refs):
    """Resolve this device's exact plan and instances, with no alias fallback."""
    sid = request.get('squad_id', store.main_squad_id(logic.conn))
    positive(sid)
    selected = next((row for row in store.squads(logic.conn) if row.get('squad_id') == sid), None)
    if selected is None or not isinstance(selected.get('squad_data'), dict):
        raise LanWireError('missing_lan_saved_plan')
    saved = selected['squad_data']
    keys = _refs(refs, empty=True)
    players = []
    for cid, serial in keys:
        player = store.player_by_key(logic.conn, cid, serial)
        if player is None or store.player_key(player) != (cid, serial):
            raise LanWireError('missing_lan_owned_instance')
        # The same parameter and learned-skill projection as formal START.
        # Never send an edited request payload or rewrite the stored instance.
        params = motion_policy.apply(player, player_skills.match_parameters(player, owned_parameters(player)))
        players.append(dict(gameplayer_id=dict(id=cid, serial=serial), parameters=params,
                            averaged_overall=0, additional_skill_id=player_skills.learned_skill_ids(player)))
    selection = saved.get('coach')
    if isinstance(selection, list):
        selection = selection[0] if len(selection) == 1 else None
    identity = selection.get('coach_id') if isinstance(selection, dict) else None
    if not isinstance(identity, dict) or set(identity) != {'id', 'serial'}:
        raise LanWireError('missing_lan_owned_coach')
    positive(identity['id'])
    positive(identity['serial'])
    coach = next((row for row in store.coaches(logic.conn) if row.get('coach_id') == identity), None)
    if coach is None:
        raise LanWireError('missing_lan_owned_coach')
    coach = coach_affiliations.apply(copy.deepcopy(coach))
    team = store.base_team_id_of(selected.get('base_team'))
    if not team:
        team = logic._team_id()
    if type(team) is not int or not 0 < team < 1 << 18:
        raise LanWireError('invalid_lan_native_team')
    uniforms = (store.equipped_uniforms(logic.conn) if team == store.club_team_id(logic.conn) else [])
    uniforms = list(uniforms or store.default_uniforms(team))
    gameplan = myleague_plan.gameplan_for_entries(saved, players)
    return dict(squad=dict(team_id=team, player_list=players, coach=coach, squad_gameplan=gameplan),
                uniform=dict(base_team_id=team, uniform_list=uniforms))


def _checked_payload(payload):
    if not isinstance(payload, dict) or set(payload) != {'squad', 'uniform'}:
        raise LanWireError('invalid_lan_peer_squad')
    squad, uniform = payload['squad'], payload['uniform']
    if not isinstance(squad, dict) or not isinstance(uniform, dict):
        raise LanWireError('invalid_lan_peer_squad')
    keys = _refs(squad.get('player_list'))
    for player in squad['player_list']:
        params = player.get('parameters')
        if (not isinstance(params, list) or len(params) != 147
                or any(type(v) is not int or not -(2**31) <= v < 2**31 for v in params)):
            raise LanWireError('invalid_lan_peer_parameters')
        player_skills.learned_skill_ids(player)
    team = squad.get('team_id')
    if type(team) is not int or not 0 < team < 1 << 18 or uniform.get('base_team_id') != team:
        raise LanWireError('invalid_lan_peer_team')
    kits = uniform.get('uniform_list')
    if (not isinstance(kits, list) or not 1 <= len(kits) <= 10
            or any(type(v) is not int or not 0 < v < 2**31 for v in kits)):
        raise LanWireError('invalid_lan_peer_uniforms')
    coach = squad.get('coach')
    identity = coach.get('coach_id') if isinstance(coach, dict) else None
    if not isinstance(identity, dict) or set(identity) != {'id', 'serial'}:
        raise LanWireError('invalid_lan_peer_coach')
    positive(identity['id'])
    positive(identity['serial'])
    # Verifies starters, captain and known tactical indices without consulting
    # local inventory for the other device's legitimately different players.
    myleague_plan.gameplan_for_entries(squad, squad['player_list'])
    return keys


def combine_start(template, request, game_id, squads, own_side, own_payload):
    positive(game_id)
    if (own_side not in ('HOME', 'AWAY') or not isinstance(squads, dict)
            or set(squads) != {'HOME', 'AWAY'}):
        raise LanWireError('lan_peer_squad_not_ready')
    if squads[own_side] != own_payload:
        raise LanWireError('lan_own_snapshot_changed')
    if not isinstance(template, dict) or not isinstance(template.get('squad_data_home'), dict):
        raise LanWireError('missing_lan_start_schema')
    out = copy.deepcopy(template)
    for side in ('HOME', 'AWAY'):
        _checked_payload(squads[side])
        out['squad_data_'+side.lower()] = copy.deepcopy(squads[side]['squad'])
        out['uniform_list_'+side.lower()] = copy.deepcopy(squads[side]['uniform'])
    commentary = out.get('commentary_info')
    if isinstance(commentary, dict) and 'first_match_player_list' in commentary:
        commentary['first_match_player_list'] = [copy.deepcopy(row['gameplayer_id'])
            for row in squads[own_side]['squad']['player_list']]
    out.update(msgid='CMD_START_GAME', rqid=request.get('rqid'), result='NOERR', game_id=game_id)
    return out


def result_report(raw, game_id):
    """Retain actual native terminal data, never derive a result from readiness."""
    if (not isinstance(raw, dict) or type(raw.get('game_id')) is not int
            or raw['game_id'] != positive(game_id)):
        raise LanWireError('stale_lan_result')
    report = {key: copy.deepcopy(raw.get(key)) for key in
        ('game_id', 'abnormalend_reason', 'is_problem', 'ex_flag', 'pk_flag')}
    if (not isinstance(report['abnormalend_reason'], str)
            or not 0 < len(report['abnormalend_reason']) <= 80
            or any(report[key] not in ('YES', 'NO') for key in ('is_problem', 'ex_flag', 'pk_flag'))):
        raise LanWireError('invalid_lan_terminal_report')
    rows = raw.get('match_stat_side_info_list')
    if (not isinstance(rows, list) or len(rows) != 2 or any(not isinstance(row, dict)
            or type(row.get('score')) is not int or not 0 <= row['score'] <= NATIVE_PVP_SCORE_MAX for row in rows)):
        raise LanWireError('invalid_lan_terminal_scores')
    report['match_stat_side_info_list'] = [dict(score=row['score']) for row in rows]
    return report


def result_reply(template, request, game_id, reports, members, own_id):
    positive(game_id)
    if (not isinstance(members, list) or len(members) != 2
            or {row.get('side') for row in members} != {'HOME', 'AWAY'}):
        raise LanWireError('invalid_lan_match_members')
    ids = {positive(row.get('user_id')) for row in members}
    if len(ids) != 2 or own_id not in ids:
        raise LanWireError('invalid_lan_match_members')
    base = dict(msgid=request.get('msgid', 'CMD_GET_GAME_RESULT'), rqid=request.get('rqid'), result='NOERR')
    if not isinstance(reports, dict) or not set(reports) <= ids:
        raise LanWireError('invalid_lan_result_owners')
    if set(reports) != ids:
        return dict(base, get_match_result='NO')
    report, peer_report = (result_report(value, game_id) for value in reports.values())
    home, away = [row['score'] for row in report['match_stat_side_info_list']]
    # Native PVP score already sums regulation, ET and PK. Do not import the
    # VSCOM-only score_pk field, subtract invented goals or manufacture kicks.
    reason = report['abnormalend_reason']
    invalid = (report != peer_report or reason != 'NOERR' or report['is_problem'] != 'NO'
               or report['pk_flag'] == 'YES' and home == away)
    if not isinstance(template, dict) or not isinstance(template.get('game_end_result'), dict):
        raise LanWireError('missing_lan_result_schema')
    end = copy.deepcopy(template['game_end_result'])
    match = end.get('match_result')
    if not isinstance(match, dict):
        raise LanWireError('missing_lan_result_schema')
    own = next(row for row in members if row['user_id'] == own_id)
    match['player_data'] = dict(user_id=own_id, user_info=copy.deepcopy(own.get('user_info', {})),
        side=own['side'], team_id=0, rating=0, oldrating=0, cont_win_num=0,
        rating_boost_type='NONE', rating_boost_rate=1)
    if invalid:
        # The native result consumer maps INVALID to its no-outcome state.
        # A terminal match can be invalid while the room and request are valid.
        if (reason != peer_report['abnormalend_reason']
                or reason not in ('DISCONN_P2P', 'DISCONN_P2P_NTL', 'SYNC_FAILED')):
            reason = 'SYNC_FAILED'
        match.update(gameend_reason='INVALID', abnormalend_reason=reason)
        match.pop('game_res', None)
        match.pop('score_data', None)
    else:
        ours, theirs = (home, away) if own['side'] == 'HOME' else (away, home)
        match.update(gameend_reason='NORMAL_END', abnormalend_reason='NOERR',
            game_res='WIN' if ours > theirs else 'LOSE' if ours < theirs else 'DRAW',
            score_data=dict(home_score=home, away_score=away))
    for key in ('achievement_notification', 'sheet_list', 'fame_notification', 'fameIdList',
                'revealed_bingo_link_card_list', 'empty_slot_info_list'):
        end[key] = []
    end['extra_match_result'] = {}
    end['analyst_get_game_result_info'] = dict(advice_info_match_list=[], analyse_json='[]', advice_json='[]')
    return dict(base, get_match_result='YES', game_id=game_id, game_end_result=end)
