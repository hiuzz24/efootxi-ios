"""Echo a private native GET ticket on the current response copy only.

The native bridge owns request generations and verifies them again. These
integers do not create an account, enter frozen match data or enable a mode.
"""
from __future__ import annotations

MAX_ID=(1<<63)-1
MYLEAGUE_MODE=0x2d
CUP_EVENTS=frozenset((1120106,1120107,1120110,1120111,1120112,1120113))
REQUEST_COOKIE='_efootxi_cpu_request_v1'
REQUEST_MODE='_efootxi_cpu_mode_v1'
REPLY_KEYS=('_efcpu_v','_efcpu_request','_efcpu_mode','_efcpu_event','_efcpu_game','_efcpu_team')


def _positive(value, maximum=MAX_ID):
    return type(value) is int and 0<value<=maximum


def _identity(value):
    return (isinstance(value,dict) and set(value)=={'id','serial'}
            and all(_positive(value[key]) for key in ('id','serial')))


def _full(response):
    try:
        players=response['player_list'];squad=response['squad_data'];coach=response['coach_data']
        if (not isinstance(players,list) or not 11<=len(players)<=23 or not isinstance(squad,dict)
                or not isinstance(coach,dict) or not _identity(coach.get('coach_id'))):
            return False
        refs=[row['gameplayer_id'] for row in players]
        if (any(not _identity(ref) for ref in refs)
                or len({ref['id']&262143 for ref in refs})!=len(refs)
                or [row['gameplayer_id'] for row in squad['player_list']]!=refs
                or squad.get('coach')!=[dict(coach_id=coach['coach_id'])]):
            return False
        if any(not isinstance(row.get('parameters'),list) or len(row['parameters'])!=147
               or any(type(v) is not int for v in row['parameters']) for row in players):
            return False
        if any(row.get('play_style')!=row['parameters'][61:63] for row in players):
            return False
        plan=squad['squad_gameplan'];order=plan['match_plan_settings']['order']
        if order!=list(range(len(players)))+[255]*(40-len(players)):
            return False
        return isinstance(plan.get('formation'),list) and bool(plan['formation'])
    except (KeyError,TypeError):
        return False


def attach(request,response,*,scope,event_id=0,allow_native_fallback=False):
    """Mutate only the caller's ephemeral reply; malformed marked input fails."""
    for key in REPLY_KEYS:
        response.pop(key,None)
    if REQUEST_COOKIE not in request and REQUEST_MODE not in request:
        return response
    cookie,mode=request.get(REQUEST_COOKIE),request.get(REQUEST_MODE)
    if (not _positive(cookie) or not _positive(mode,255) or cookie>>8==0
            or cookie&255!=mode or response.get('result')!='NOERR'):
        raise ValueError('invalid_cpu_request_ticket')
    event=request.get('event_id')
    event=0 if event is None else event
    if type(event) is not int or type(event_id) is not int or event!=event_id:
        raise ValueError('cpu_request_event_mismatch')
    if scope=='MYLEAGUE':
        if mode!=MYLEAGUE_MODE or event_id!=0 or request.get('match_category') not in ('SEASON_MODE','MYLEAGUE'):
            raise ValueError('cpu_request_mode_mismatch')
    elif scope in ('UCL','WORLD_CUP','EURO'):
        # The native request producer additionally requires the real selected
        # special-event predicate. The server already routed this exact event.
        from cup_service import EVENTS
        if mode==MYLEAGUE_MODE or event_id not in CUP_EVENTS or event_id not in EVENTS[scope]:
            raise ValueError('cpu_request_mode_mismatch')
    else:
        raise ValueError('unsupported_cpu_request_scope')
    game=response.get('game_id');team_data=response.get('team_data')
    team=team_data.get('base_team_id') if isinstance(team_data,dict) else None
    if not _positive(game) or not _positive(team,262143):
        raise ValueError('invalid_cpu_reply_identity')
    if _full(response):
        version=1
    elif (scope=='MYLEAGUE' and allow_native_fallback
          and all(response.get(key) is None for key in ('player_list','squad_data','coach_data'))):
        version=2
    else:
        raise ValueError('incomplete_bound_cpu_reply')
    response.update(zip(REPLY_KEYS,(version,cookie,mode,event_id,game,team)))
    return response
