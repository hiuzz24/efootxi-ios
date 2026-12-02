"""Sprint morale progression and a common, thousands-scale match cohesion.

Official growth/penalty formulas are not verified. Provenance belongs only in
code/internal configuration. Receipts and transactions remain owned by
ml_event; this module never touches a database or a player's other inventories.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math

from club_squad import PROFICIENCY_INDEX

COHESION_POLICY = dict(id='efootxi_sprint_cohesion_v2', source='project_original',
    native_basis='0x82b5784 individual rating; 0x7b6f330 subtracts 40, sums squad contributions and scales by 10',
    official_formula_verified=False, rating_floor=40., scale=10.,
    familiarity_weights=[.5, .85, 1.], bench_weight=.1, maximum_bench=12,
    morale_neutral=70, morale_slope=.003,
    inputs='actual ordered XI, selected bench, role familiarity, coach, weekly form, fatigue and saved morale')

POLICY = dict(schema=1, id='efootxi_sprint_synergy_v1', source='project_original',
    official_formula_verified=False, calibrated=False,
    provenance_display='code_and_internal_configuration_only', minimum=0, maximum=100,
    initial=70, unknown_opponent=70,
    opponent_lineup_model=dict(familiarity_neutral=.75, familiarity_scale=24.,
                               coach_neutral=75., coach_scale=.15),
    result_delta=dict(WIN=2, DRAW=1, LOSE=-2), forfeit_delta=-2,
    changes=dict(new_starter=2, changed_role=1, changed_coach=6, maximum_penalty=20),
    restart='preserve cohesion for the retained squad, never reset it to farm the initial value',
    legacy='preserve internal normalized morale and receipts; derive displayed match cohesion from the current squad',
    match_cohesion=COHESION_POLICY)


def model_policy():return copy.deepcopy(POLICY)


def normalized(value):
    if type(value) not in (int,float) or not 0<=value<=100 or not math.isfinite(value):
        return None
    return int(math.floor(value+.5))


def opponent_value(parameters, roles, coach_rating=None):
    """Internal AI morale, not the displayed match-cohesion score."""
    if len(parameters) < 11 or len(roles) != 11:
        raise ValueError('incomplete_opponent_synergy_lineup')
    familiarity = []
    for player, role in zip(parameters, roles):
        if (type(role) is not int or role not in PROFICIENCY_INDEX or len(player) != 147
                or player[PROFICIENCY_INDEX[role]] not in (0, 1, 2)):
            raise ValueError('invalid_opponent_synergy_role')
        familiarity.append(max(player[PROFICIENCY_INDEX[role]], 2 if player[0] == role else 0) / 2)
    rules = POLICY['opponent_lineup_model']
    value = POLICY['unknown_opponent'] + rules['familiarity_scale'] * (
        sum(familiarity) / len(familiarity) - rules['familiarity_neutral'])
    if coach_rating is not None:
        value += rules['coach_scale'] * (coach_rating - rules['coach_neutral'])
    return round(max(POLICY['minimum'], min(POLICY['maximum'], value)))


def with_cohesion(profile, parameters, roles, morale):
    """Same pure calculation for the player and AI; no save/parameter edits.

    Native individual ratings and its squad score's subtract-40 / multiply-10
    scale are reused. Familiarity, bench and morale weights are project rules,
    not a claim that the complete native boosted squad formula was recovered.
    """
    morale = normalized(morale)
    if morale is None or len(parameters) < 11 or len(roles) != 11:
        raise ValueError('incomplete_match_cohesion')
    rules = COHESION_POLICY
    # The general strength profile contains a small morale modifier. Remove
    # it before applying Sprint's own progression, so morale is counted once.
    factor = profile['modifiers']['spirit']
    contributions = []
    for row, rating, role in zip(parameters, profile['starter_ratings'], roles):
        familiarity = row[PROFICIENCY_INDEX[role]]
        if familiarity not in (0, 1, 2):
            raise ValueError('invalid_match_cohesion_familiarity')
        if row[0] == role:
            familiarity = 2
        contributions.append(max(0., rating['effective'] / factor - rules['rating_floor'])
                             * rules['familiarity_weights'][familiarity])
    if len(contributions) != 11:
        raise ValueError('incomplete_match_cohesion_ratings')
    bench = min(profile['bench_count'], rules['maximum_bench'])
    depth = 0. if not bench else max(0., profile['depth'] / factor - rules['rating_floor'])
    score = rules['scale'] * (math.fsum(contributions) + rules['bench_weight'] * bench * depth)
    score *= 1. + (morale - rules['morale_neutral']) * rules['morale_slope']
    result = copy.deepcopy(profile)
    result['cohesion'] = int(math.floor(score + .5))
    result['cohesion_policy'] = rules['id']
    return result


def value(state):
    raw=state.get('spirit')
    if raw is None:
        raw=((state.get('ml_event_team') or {}).get('squad') or {}).get('spirit')
    result=normalized(raw)
    return POLICY['initial'] if result is None else result


def context(entries,plan,coach):
    """Exact actual XI/roles and owned coach; reorder-only edits are neutral."""
    order=plan['match_plan_settings']['order'][:11]
    formation=next(row for row in plan['formation'] if row.get('use_multi_formation')=='NO')
    roles=formation['formation_offensive']
    if len(order)!=11 or len(roles)!=11:raise ValueError('incomplete_synergy_lineup')
    starters=[]
    for index,position in zip(order,roles):
        if type(index) is not int or not 0<=index<len(entries):raise ValueError('invalid_synergy_order')
        ref=entries[index]['gameplayer_id'];role=position['role']
        if (any(type(ref.get(k)) is not int or ref[k]<=0 for k in ('id','serial'))
                or type(role) is not int or not 0<=role<=12):raise ValueError('invalid_synergy_identity')
        starters.append(dict(id=ref['id'],serial=ref['serial'],role=role))
    if len({(p['id'],p['serial']) for p in starters})!=11:raise ValueError('duplicate_synergy_starter')
    ref=coach['coach_id']
    if (type(ref.get('id')) is not int or ref['id']<=0 or type(ref.get('serial')) is not int
            or ref['serial']<0):raise ValueError('invalid_synergy_coach')
    result=dict(starters=sorted(starters,key=lambda p:(p['id'],p['serial'])),
                coach=dict(id=ref['id'],serial=ref['serial']))
    return result


def _wire_sync(state):
    team=state.get('ml_event_team')
    if isinstance(team,dict) and isinstance(team.get('squad'),dict):
        team['squad']['spirit']=state['spirit']


def normalize_state(state,current=None):
    """Normalize a private loaded copy; this function never persists a view."""
    if state.get('schema')!=2:return
    raw=state.get('spirit');state['spirit']=value(state)
    tag=state.get('_synergy')
    if not isinstance(tag,dict) or tag.get('schema')!=1:
        old=copy.deepcopy(tag)
        tag=dict(schema=1,policy_id=POLICY['id'],completed_matches=0)
        if normalized(raw) is None and raw is not None:
            tag['legacy_spirit']=repr(raw) if type(raw) is float and not math.isfinite(raw) else raw
        if old is not None:tag['legacy_metadata']=old
        state['_synergy']=tag
    if not isinstance(tag.get('context'),dict) and current is not None:
        tag['context']=copy.deepcopy(current)
    _wire_sync(state)


def change_lineup(state,current):
    normalize_state(state)
    tag=state['_synergy'];old=tag.get('context')
    if not isinstance(old,dict):
        tag['context']=copy.deepcopy(current);return None
    if old==current:return None
    before=state['spirit'];rules=POLICY['changes']
    previous={(p['id'],p['serial']):p['role'] for p in old['starters']}
    newcomers=sum((p['id'],p['serial']) not in previous for p in current['starters'])
    roles=sum((p['id'],p['serial']) in previous and previous[(p['id'],p['serial'])]!=p['role']
              for p in current['starters'])
    coach=old['coach']!=current['coach']
    requested=-min(rules['maximum_penalty'],newcomers*rules['new_starter']+
                   roles*rules['changed_role']+int(coach)*rules['changed_coach'])
    state['spirit']=max(0,before+requested)
    tag['context']=copy.deepcopy(current)
    tag['last_change']=dict(reason='LINEUP_CHANGE',before=before,after=state['spirit'],
        delta=state['spirit']-before,new_starters=newcomers,changed_roles=roles,changed_coach=coach)
    _wire_sync(state)
    return copy.deepcopy(tag['last_change'])


def freeze(state,current,*,opponent_value=None,own_cohesion=None,opponent_cohesion=None):
    """Frozen START input; it is not accepted from any client request."""
    opposing=normalized(opponent_value)
    body=dict(schema=1,policy_id=POLICY['id'],value=value(state),context=copy.deepcopy(current),
              opponent_value=POLICY['unknown_opponent'] if opposing is None else opposing)
    if own_cohesion is not None or opponent_cohesion is not None:
        if any(type(v) is not int or not 0 <= v < 2**31 for v in (own_cohesion, opponent_cohesion)):
            raise ValueError('invalid_frozen_match_cohesion')
        body['cohesion'] = dict(policy_id=COHESION_POLICY['id'], own=own_cohesion, opponent=opponent_cohesion)
    body['fingerprint']=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return body


def settle(state,result,frozen,*,forfeit=False):
    if result not in POLICY['result_delta'] or type(forfeit) is not bool:raise ValueError('invalid_synergy_result')
    if (not isinstance(frozen,dict) or frozen.get('schema')!=1 or frozen.get('policy_id')!=POLICY['id']
            or normalized(frozen.get('value')) is None):raise ValueError('invalid_synergy_snapshot')
    body={k:v for k,v in frozen.items() if k!='fingerprint'}
    if hashlib.sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest()!=frozen.get('fingerprint'):
        raise ValueError('changed_synergy_snapshot')
    before=normalized(frozen['value'])
    if value(state)!=before:raise ValueError('synergy_changed_after_start')
    normalize_state(state)
    requested=POLICY['forfeit_delta'] if forfeit else POLICY['result_delta'][result]
    after=max(0,min(100,before+requested));state['spirit']=after
    tag=state['_synergy'];tag['completed_matches']=tag.get('completed_matches',0)+1
    change=dict(schema=1,policy_id=POLICY['id'],before=before,after=after,delta=after-before,
        result=result,forfeit=forfeit,input=copy.deepcopy(frozen))
    tag['last_change']=dict(reason='FORFEIT' if forfeit else result,before=before,after=after,delta=after-before)
    _wire_sync(state)
    return change
