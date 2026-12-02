"""Persistent My League rank-based promotion and fresh season calendars.

Project policy explicitly selected by the user: direct rank swaps, no play-offs.
This is not a recovered official server season-transition formula. Only paired
divisions actually present in the local registry participate. In particular,
American League 2 is not treated as a promotion feeder into American League.
All unseen counterpart matches use the shared project AI-v-AI model; a played
user division always supplies its real final table, never a simulated one.
"""
from __future__ import annotations
import copy
import hashlib
import json
import random

PAIRS=((113,337,3),(119,340,3),(116,346,3),(122,343,3),(149,588,4),(266,269,3))
POLICY='project_direct_rank_swap_v1'


def paired(competition):
    return next((row for row in PAIRS if competition in row[:2]),None)


def table_from_matches(members,matches):
    rows={team:dict(team_id=team,winning_points=0,wins=0,draws=0,losses=0,goals=0,goals_against=0,diff=0)
          for team in members}
    for match in matches:
        h,a=match['home_goals'],match['away_goals']
        for team,gf,ga in ((match['home_team_id'],h,a),(match['away_team_id'],a,h)):
            if team not in rows:raise ValueError('rollover_match_has_foreign_team')
            row=rows[team];row['goals']+=gf;row['goals_against']+=ga;row['diff']+=gf-ga
            row['wins']+=gf>ga;row['draws']+=gf==ga;row['losses']+=gf<ga
            row['winning_points']+=3 if gf>ga else 1 if gf==ga else 0
    result=sorted(rows.values(),key=lambda r:(-r['winning_points'],-r['diff'],-r['goals'],r['team_id']))
    for rank,row in enumerate(result,1):row['rank']=rank
    return result


def fresh_calendar(template,members,*,season,competition,previous=None):
    """Bijection of a real format template: preserve legs, byes and venues.

    Shuffling match rows or individual dates can break return legs and put a
    club in two games on one day. Relabel each entire template slot once.
    """
    slots=sorted({m[k]for fx in template for m in fx['match_list']for k in ('home_team_id','away_team_id')})
    members=list(members)
    if len(members)!=len(set(members))or len(members)!=len(slots)or not members:
        raise ValueError('rollover_calendar_membership_mismatch')
    seed=hashlib.sha256(json.dumps([POLICY,competition,season,sorted(members)],separators=(',',':')).encode()).digest()
    shuffled=sorted(members);random.Random(seed).shuffle(shuffled)
    def create(order):
        mapping=dict(zip(slots,order));out=copy.deepcopy(template)
        for index,fx in enumerate(out,1):
            fx['fixture']=index
            for match in fx['match_list']:
                match.update(home_team_id=mapping[match['home_team_id']],away_team_id=mapping[match['away_team_id']],
                             home_goals=0,away_goals=0)
                for key in ('is_played','is_match_end','result_status','_result_frozen','result'):match.pop(key,None)
        return out
    def signature(rows):return [[(m['home_team_id'],m['away_team_id'])for m in fx['match_list']]for fx in rows]
    out=create(shuffled)
    if previous is not None and len(members)>1 and signature(out)==signature(previous):
        out=create(shuffled[1:]+shuffled[:1])
    return out


def simulate_counterpart(competition,members,*,season,calendar,conn=None):
    import ai_match_profiles
    import match_simulation
    profiles={team:ai_match_profiles.team_profile(team,mode='MY_LEAGUE',conn=conn)for team in members}
    results=[]
    for fx in calendar:
        for index,match in enumerate(fx['match_list']):
            home,away=match['home_team_id'],match['away_team_id']
            context=dict(id=f'rollover:{competition}:{season}:{fx["fixture"]}:{index}',stage='league',
                home_team_id=home,away_team_id=away,needs_extra_time=False,simulation_scope='ai_v_ai')
            score=match_simulation.simulate(POLICY,context,profiles[home],profiles[away])
            results.append(dict(home_team_id=home,away_team_id=away,home_goals=score['home_goals'],away_goals=score['away_goals']))
    return table_from_matches(members,results),results


def transition(state,registry,table,*,calendar_factory,simulate=None,conn=None):
    """Freeze an actual completed season's next membership and calendar once."""
    if not state.get('completed'):raise ValueError('rollover_requires_completed_season')
    if state.get('season_transition_v1') is not None:
        prior=state['season_transition_v1']
        if (prior.get('schema')!=1 or prior.get('from_season')!=state['season']
                or prior.get('from_competition')!=state['competition_id']
                or prior.get('team_id')!=state['team_id']):raise ValueError('rollover_frozen_identity_mismatch')
        return copy.deepcopy(prior)
    competition=state['competition_id'];team=state['team_id'];season=state['season']
    actual=[row['team_id']for row in table]
    if len(actual)!=len(set(actual))or team not in actual:raise ValueError('rollover_invalid_actual_table')
    competitions=registry['competitions'];pair=paired(competition)
    current=competitions.get(str(competition),{})
    # Short/custom schedules retain their exact format, without pretending a
    # two-club fixture is a full top-flight season eligible for three relegations.
    canonical=current.get('team_ids',[])
    total={tid:0 for tid in actual}
    for fx in state['schedule_v2']:
        for match in fx['match_list']:
            for k in ('home_team_id','away_team_id'):total[match[k]]+=1
    complete=all(row['wins']+row['draws']+row['losses']==total[row['team_id']]for row in table)
    eligible=bool(pair and len(canonical)==len(actual) and complete)
    old_world=state.get('league_world_v1')
    if old_world is not None and (old_world.get('schema')!=1 or old_world.get('season')!=season):
        raise ValueError('rollover_world_identity_mismatch')
    members=copy.deepcopy(old_world['members'])if old_world else {}
    members[str(competition)]=actual[:]
    promoted=[];relegated=[];counterpart_table=[];counterpart_results=[];target=competition
    if eligible:
        upper,lower,count=pair;other=lower if competition==upper else upper
        other_ids=members.get(str(other))
        if other_ids is None:other_ids=list(competitions.get(str(other),{}).get('team_ids',[]))
        if len(other_ids)<count*2+1:raise ValueError('rollover_counterpart_division_missing')
        # An explicit cross-division team replacement swaps the displaced club
        # into the other division; it cannot duplicate a club in both levels.
        duplicates=set(actual)&set(other_ids)
        displaced=[tid for tid in canonical if tid not in actual]
        if len(duplicates)>len(displaced):raise ValueError('rollover_duplicate_club_membership')
        replacements=iter(displaced)
        other_ids=[next(replacements)if tid in duplicates else tid for tid in other_ids]
        if len(other_ids)!=len(set(other_ids))or set(other_ids)&set(actual):raise ValueError('rollover_duplicate_club_membership')
        other_template=calendar_factory(other)
        other_calendar=fresh_calendar(other_template,other_ids,season=season,competition=other)
        if simulate is None:
            counterpart_table,counterpart_results=simulate_counterpart(other,other_ids,season=season,calendar=other_calendar,conn=conn)
        else:counterpart_table,counterpart_results=simulate(other,other_ids,other_calendar)
        if ({r['team_id']for r in counterpart_table}!=set(other_ids)
                or [r['rank']for r in counterpart_table]!=list(range(1,len(other_ids)+1))):
            raise ValueError('rollover_counterpart_table_mismatch')
        upper_table,lower_table=(table,counterpart_table)if competition==upper else(counterpart_table,table)
        promoted=[r['team_id']for r in lower_table[:count]]
        relegated=[r['team_id']for r in upper_table[-count:]]
        old_upper=actual if competition==upper else other_ids
        old_lower=other_ids if competition==upper else actual
        up=dict(zip(relegated,promoted));down=dict(zip(promoted,relegated))
        members[str(upper)]=[up.get(t,t)for t in old_upper]
        members[str(lower)]=[down.get(t,t)for t in old_lower]
        target=lower if team in relegated else upper if team in promoted else competition
    selected=members[str(target)]
    template=state['schedule_v2']if target==competition else calendar_factory(target)
    calendar=fresh_calendar(template,selected,season=season+1,competition=target,
        previous=state['schedule_v2']if target==competition else None)
    world=dict(schema=1,season=season+1,members=members)
    return dict(schema=1,policy=POLICY,from_season=season,from_competition=competition,team_id=team,
        next_competition=target,promoted=promoted,relegated=relegated,
        counterpart_table=counterpart_table,counterpart_results=counterpart_results,
        calendar=calendar,world=world,rank_swap_applied=eligible)
