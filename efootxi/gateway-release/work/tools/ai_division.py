"""Persistent AI division. Native league_info fields, actual scores, atomic receipts."""
from __future__ import annotations
import copy
import hashlib
import json
import time
import club_store as store
import ziru_data
import owned_coaches
import match_protocol as match
import match_stats
import match_history

# Difficulty by division. Endpoints are official-corpus facts: 050 capture
# (current_division=10) serves VERYEASY and 145 (current_division=8) serves EASY;
# Other bands retain the local progression policy, using the seven native
# EMenuCpuLevel values. The Superstar display label is HARDEST on the wire.
NATIVE_LEVELS = ('VERYEASY','EASY','NORMAL','HARD','VERYHARD','HARDEST','LEGEND')
LEVELS = {10:'VERYEASY',9:'EASY',8:'EASY',7:'NORMAL',6:'HARD',
          5:'VERYHARD',4:'VERYHARD',3:'HARDEST',2:'HARDEST',1:'LEGEND'}
STATE_KEY = 'ai_division_state_v1'
RULE_VERSION = 3
RATING_START = {3:1300, 2:1400, 1:1500}
RATING_FLOOR = {3:1200, 2:1400, 1:1500}
ROUND_GAMES = 3
ROUND_PROMOTION = 7
ROUND_STAYING = 4
PHASE_KEY = 'ai_division_phase_v1'
PHASE_FIELDS = ('phase_id', 'type', 'phase_name', 'is_touch_control',
                'phase_start_time', 'phase_end_time')
PHASE_EXTENSION_SECONDS = 1000 * 24 * 60 * 60

def initial_points(div):
    return RATING_START.get(div, 0)

def is_league(req):
    return str(req.get('match_category') or '').startswith('LEAGUE_COM')

def rules():
    out=copy.deepcopy(ziru_data.division_rules())
    out.update(schema='local-division-v3',
               matches_per_division={str(d):quota(d) for d in range(1,11)},
               promotion_points={str(d):threshold(d) for d in range(1,11)},
               rating_start=RATING_START.copy(),rating_floor=RATING_FLOOR.copy(),
               relegation_note='D10-D4: 3 games, <=3 relegated, 4-6 stay, >=7 promoted; D3-D1: continuous rating')
    return out

def state(conn):
    raw = store.get_meta(conn, STATE_KEY, '')
    s=json.loads(raw) if raw else dict(division=10,best=10,points=0,matches=0,
                                     wins=0,draws=0,losses=0,round=1)
    # A read/version check is not a completed round. In particular an old
    # 3-match/9-point save must not silently become the same division at 0.
    # Keep the old point model until its real round is evaluated by a writer.
    version = s.get('rule_version')
    rating_format = (type(version) is int and version >= 2) or s['points'] >= 1000
    s.setdefault('point_mode', 'RATING' if s['division'] <= 3 and rating_format else 'ROUND_POINTS')
    return s

def save(conn, s):
    s['rule_version'] = RULE_VERSION
    store.set_meta(conn, STATE_KEY, json.dumps(s))

def threshold(div, point_mode=None):
    return ROUND_PROMOTION if point_mode == 'ROUND_POINTS' else {3:1400,2:1500,1:1500}.get(div,ROUND_PROMOTION)

def quota(div):
    return ROUND_GAMES if div>=4 else 0


def phase_from_info(response):
    """Only the actual INFO template supplies a phase, never an old result."""
    source = (response or {}).get('league_info')
    if not isinstance(source, dict):
        return {}
    phase = {key: copy.deepcopy(source[key]) for key in PHASE_FIELDS if key in source}
    numeric = ('phase_id', 'phase_name', 'phase_start_time', 'phase_end_time')
    if (any(type(phase.get(key)) is not int or not 0 <= phase[key] < 2**32 for key in numeric)
            or phase.get('type') != 'CUSTOM'
            or phase['phase_start_time'] >= phase['phase_end_time']):
        return {}
    return phase


def _phase(conn, source=None):
    raw = store.get_meta(conn, PHASE_KEY, '')
    cached = phase_from_info({'league_info': json.loads(raw)}) if raw else {}
    phase = cached or phase_from_info({'league_info': source})
    if phase:
        now = int(time.time())
        if phase['phase_end_time'] <= now:
            end = min(now + PHASE_EXTENSION_SECONDS, 2**32 - 1)
            phase = dict(phase, phase_end_time=end)
        if phase != cached:
            # Persist alongside mode selection or settlement, retaining the
            # stage identity and the existing division progress.
            store.set_meta(conn, PHASE_KEY, json.dumps(phase))
    return phase


def mainmenu_phase(conn, resp, *, phase=None):
    """Publish the same active phase before the native League tile opens."""
    tile = resp.get('league_info')
    if resp.get('result') != 'NOERR' or not isinstance(tile, dict):
        return resp
    if not all(type(tile.get(key)) is int for key in ('league_phase_start_time', 'league_phase_end_time')):
        return resp
    own_transaction = not conn.in_transaction
    if own_transaction:
        _begin(conn)
    try:
        active = _phase(conn, phase)
        if active:
            resp['league_info'] = dict(tile, league_phase_start_time=active['phase_start_time'],
                                       league_phase_end_time=active['phase_end_time'])
        if own_transaction:
            conn.commit()
        return resp
    except Exception:
        if own_transaction:
            conn.rollback()
        raise


def _rated(s):
    return s['point_mode'] == 'RATING'


def _skip_blocked(active):
    # Fetching an opponent is only a preview. The player can return to the
    # division menu without START; keeping that preview must not lock Skip.
    # Unknown legacy start state remains protected, as does a running match.
    return active is not None and active.get('started') is not False


def _skip_receipt_key(conn, req, session_token):
    rqid = req.get('rqid')
    if not (type(rqid) is int and 0 <= rqid < 2**32 or
            isinstance(rqid, str) and 0 < len(rqid) <= 128):
        return None
    wire_session = req.get('session_id')
    session = wire_session if wire_session is not None else (
        match.PREPARE_PROCESS_TOKEN if session_token is None else session_token)
    if not isinstance(session, str) or not 1 <= len(session) <= 4096:
        return None
    identity = {'account': store.get_meta(conn, 'user_id', str(req.get('user_id', 0))),
                'session': session, 'rqid': rqid}
    # Do not store the native session credential in meta key names. V1.4's
    # unscoped user/rqid receipts cannot identify retries after a new login.
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return 'ai_division_skip_v2_' + digest


def _transition(s):
    """One published rule source for round completion and skip eligibility."""
    div, points = s['division'], s['points']
    if _rated(s):
        if not s['matches']:
            return None
        if div == 3:
            if points >= threshold(div) or s.get('wins', 0) >= 3 or points >= ROUND_PROMOTION:
                return div - 1, 'PROMOTED'
            if points < RATING_FLOOR[div] and s.get('matches', 0) >= 10:
                return div + 1, 'RELEGATED'
            return None
        if div == 2:
            if points >= threshold(div) or s.get('wins', 0) >= 4 or points >= ROUND_PROMOTION:
                return div - 1, 'PROMOTED'
            if points < RATING_FLOOR[div] and s.get('matches', 0) >= 10:
                return div + 1, 'RELEGATED'
            return None
        if points < RATING_FLOOR[div]:
            return div + 1, 'RELEGATED'
        if div > 1 and points >= threshold(div):
            return div - 1, 'PROMOTED'
        return None
    if s['matches'] < ROUND_GAMES:
        return None
    if div > 1 and points >= ROUND_PROMOTION:
        return div - 1, 'PROMOTED'
    if div < 10 and points < ROUND_STAYING:
        return div + 1, 'RELEGATED'
    return div, 'STAYING'


def _archive_round(conn, completed, following, outcome, game_id=None):
    key = 'ai_division_completed_round_' + str(completed['round'])
    snapshot = {'schema': 1, 'completed': copy.deepcopy(completed),
                'following': copy.deepcopy(following), 'outcome': outcome, 'game_id': game_id}
    previous = store.get_meta(conn, key, '')
    if previous and json.loads(previous) != snapshot:
        raise match.MatchError('conflicting_result_retry')
    store.set_meta(conn, key, json.dumps(snapshot))


def _advance(conn, s, *, game_id=None):
    transition = _transition(s)
    if transition is None:
        return ''
    completed = copy.deepcopy(s)
    div, outcome = transition
    _reset(s, div, s['points'] if _rated(s) and div <= 3 else None)
    _archive_round(conn, completed, s, outcome, game_id)
    return outcome

def view(template, s, outcome='', pre_rating=None, history_rows=None, completed=None, phase=None,
         skip_available=True):
    v = copy.deepcopy(template or {})
    div=s['division']; target=threshold(div,s['point_mode'])
    rated=_rated(s); rating=s['points'] if rated else 0
    v.update(current_division=div,personal_best_division=s['best'],
             personal_best_division_all_phase=s['best'],round_match_count=s['matches'],
             current_point=s['points'],point_promoted=target,
             point_staying=RATING_FLOOR[div] if rated else ROUND_STAYING,
             point_relegated=RATING_FLOOR[div] if rated else ROUND_STAYING-1,
             can_skip='YES' if div > 3 and skip_available else 'NO',is_com_match='YES',rating=rating,
             pre_rating=rating if pre_rating is None else pre_rating,
             is_first_enter='NO',is_first_best_division='NO',
             is_division_first_match='YES' if s['matches']==0 else 'NO',
             is_promoted='YES' if outcome=='PROMOTED' else 'NO',
             is_staying='YES' if outcome=='STAYING' else 'NO',
             is_relegated='YES' if outcome=='RELEGATED' else 'NO',simple_ranking=[])
    v['com_level_info']={'offense_com_level':LEVELS[div],'defense_com_level':LEVELS[div],
                         'offense_sub_com_level':'NONE','defense_sub_com_level':'NONE'}
    if phase:
        v.update(copy.deepcopy(phase))
    record = completed or s
    history=copy.deepcopy(v.get('round_match_result') or {})
    history.update(rank=0,match_history_list=copy.deepcopy(history_rows or []),win=record['wins'],draw=record['draws'],lose=record['losses'],
                   ratio=100*record['wins']//record['matches'] if record['matches'] else 0)
    v['round_match_result']=history
    return v

def info(conn, resp, *, phase=None):
    own_transaction = not conn.in_transaction
    if own_transaction:
        _begin(conn)
    try:
        match.remember_mode(conn, match.AI)
        s=state(conn)
        resp['league_info']=view(resp.get('league_info'),s,
                                history_rows=match_history.native_rows(conn,match.AI),
                                phase=_phase(conn,phase or phase_from_info(resp)),
                                skip_available=not _skip_blocked(match.active_match(conn,match.AI)))
        resp['result']='NOERR'
        if own_transaction:
            conn.commit()
        return resp
    except Exception:
        if own_transaction:
            conn.rollback()
        raise

def _begin(conn):
    if conn.in_transaction:
        raise RuntimeError('AI division requires an independent transaction')
    conn.execute('BEGIN IMMEDIATE')

def _reset(s, div, points=None):
    pts = initial_points(div) if points is None else max(points, initial_points(div))
    s.update(division=div,best=min(s['best'],div),
             points=pts,matches=0,wins=0,draws=0,losses=0,
             round=s['round']+1,point_mode='RATING' if div<=3 else 'ROUND_POINTS',
             rule_version=RULE_VERSION)

def prepare(conn, resp, req, *, session_token=None, opponent_factory=None):
    """Prepare one fresh opponent and freeze it for retries and match history."""
    _begin(conn)
    active=None
    try:
        active=json.loads(store.get_meta(conn,'ai_division_active_match','null'))
        s=state(conn)
        active,intent=match.prepare_active_for_request(conn,match.AI,active,req,session_token)
        if not active:
            # An old save can contain a completed, not-yet-evaluated round.
            # Continue it only on an explicit new-opponent action, never info.
            _advance(conn,s)
            save(conn,s)
            sequence=match.next_game_id(conn)
            store.set_meta(conn,'ai_division_game_sequence',str(sequence))
            opponent, power = opponent_factory() if opponent_factory else (copy.deepcopy(resp), None)
            opponent['cpu_level'] = LEVELS[s['division']]
            active={'game_id':sequence,'round':s['round'],'division':s['division'],
                    'started':False,'side':'HOME' if opponent.get('side','AWAY')=='AWAY' else 'AWAY',
                    'match_category':req.get('match_category'),
                    'opponent':opponent}
            if power is not None:
                active['opponent_team_power']=power
        active.update(intent)
        if active.get('opponent'):
            saved=copy.deepcopy(active['opponent'])
            if 'opponent_team_power' not in active:
                # Only older captures need the owned-coach/team metadata
                # repair. The generated CPU coach is a separate match object.
                ziru_data.normalize_opponent_team(saved)
                owned_coaches.sync_opponent(conn, saved)
                saved['cpu_level']=LEVELS[active['division']]
                active['opponent']=copy.deepcopy(saved)
            resp=dict(saved, rqid=resp.get('rqid'), msgid=resp.get('msgid'))
        store.set_meta(conn,'ai_division_active_match',json.dumps(active))
        resp['game_id']=active['game_id']
        resp['cpu_level']=LEVELS[active['division']]
        match.remember_mode(conn, match.AI)
        match.diagnostic(conn,'prepared',req,match.AI,active)
        conn.commit();return resp
    except match.MatchError as exc:
        conn.rollback()
        return match.reject(conn,resp.get('msgid','CMD_GET_VSCOM_OPPONENT'),req,exc,match.AI,active)
    except Exception:
        conn.rollback();raise

def start(conn, req, home_entries=None):
    _begin(conn)
    active=None
    try:
        if match.resolve_mode(conn,req,include_receipts=False)!=match.AI:
            raise match.MatchError('wrong_match_mode')
        active=match.active_match(conn,match.AI)
        user_side=match.side(req.get('side') or active['side'])
        already_started=bool(active.get('started'))
        if already_started and user_side!=active['side']:
            raise match.MatchError('started_match_side_changed')
        # Gate passes the exact resolved response roster, including its saved
        # squad fallback. The request alone may omit player_list_home.
        snapshot={}
        match_stats.snapshot_roster(snapshot,home_entries if home_entries is not None
                                    else req.get('player_list_home'))
        previous=active.get('eligible_player_instances')
        current=snapshot.get('eligible_player_instances')
        if already_started and previous and current and previous!=current:
            raise match.MatchError('started_match_roster_changed')
        if not already_started:
            active.update(started=True,side=user_side,user_id=req.get('user_id'))
            active['team_id']=store.club_team_id(conn)
            active['user_name']=store.get_meta(conn,'user_name','')
            match_history.freeze_own_team(conn,active)
        # A legacy active match may lack this snapshot. Fill it once; an
        # already captured order must survive retries and process restarts.
        if not previous and current:
            active.update(snapshot)
        store.set_meta(conn,'ai_division_active_match',json.dumps(active))
        match.diagnostic(conn,'started',req,match.AI,active)
        conn.commit();return True
    except match.MatchError as exc:
        conn.rollback()
        match.reject(conn,'CMD_START_GAME',req,exc,match.AI,active)
        return False
    except Exception:
        conn.rollback();raise

def _scores(req):
    # Compatibility for imports; new settlement also keeps score provenance.
    home,away,_=match.scores(req)
    return home,away

def _result_response(resp,req,s,outcome,resolved,active,pre_rating=0,history_rows=None,completed=None,phase=None):
    # A command-name capture may be from another mode; always use this mode's
    # schema, then fill the current match rather than retaining captured state.
    out=ziru_data.payload('vscom_game_result_template.json')
    out.update(msgid='CMD_GET_VSCOM_GAME_RESULT',rqid=req.get('rqid'),result='NOERR')
    end=out['game_end_result'];result_data=end['match_result']
    normal,abnormal=match.end_reasons(match.AI,resolved)
    result_data.update(game_res=resolved['result'],gameend_reason=normal,abnormalend_reason=abnormal,
                 score_data={'home_score':resolved['home'],'away_score':resolved['away']})
    pdata=result_data.get('player_data') or {};pdata['user_id']=active.get('user_id') or req.get('user_id',0)
    pdata.update(side=resolved['side'],team_id=active.get('team_id',0),cont_win_num=0)
    pdata.update(rating=s['points'] if _rated(s) else 0,oldrating=pre_rating)
    if isinstance(pdata.get('user_info'),dict):
        pdata['user_info'].update(user_id=pdata['user_id'],user_name=active.get('user_name',''))
    result_data['player_data']=pdata
    extra=end.setdefault('extra_match_result',{})
    league=extra.setdefault('league_match_result',{})
    league['league_info']=view(league.get('league_info'),s,outcome,pre_rating,history_rows,completed,phase);league['is_invalid']='NO'
    # Captured rewards and player mutations belong to another match/account.
    for k in ('event_match_result','season_match_result','gameplayer_update_info','gameplayer_exp_list',
              'campaign_pass_result','get_trial_present','ml_event_match_result','user_compe_core_info'):
        extra[k]=[]
    for k in ('achievement_notification','sheet_list','fame_notification','fameIdList',
              'revealed_bingo_link_card_list','empty_slot_info_list'):
        end[k]=[]
    if isinstance(end.get('analyst_get_game_result_info'),dict):
        end['analyst_get_game_result_info'].update(advice_info_match_list=[],analyse_json='[]',advice_json='[]')
    return out

def finish(conn, resp, req, *, phase=None):
    mid='CMD_GET_VSCOM_GAME_RESULT';active=None
    _begin(conn)
    try:
        if match.resolve_mode(conn,req)!=match.AI:
            raise match.MatchError('wrong_match_mode')
        gid=match.match_id(req)
        cached=match.replay(conn,match.AI,req)
        if cached is not None:
            # Repair only presentation on a verified old receipt. Its saved
            # points, division transition, history and grants are not replayed.
            current_phase = _phase(conn,phase)
            end = cached.get('game_end_result') or {}
            extra = end.get('extra_match_result') or {}
            league = extra.get('league_match_result') or {}
            info = league.get('league_info') if isinstance(league,dict) else None
            if current_phase and isinstance(info,dict):
                info.update(current_phase)
                store.set_meta(conn,match.receipt_key(match.AI,gid),json.dumps(cached))
            conn.commit();return cached
        active=match.active_match(conn,match.AI)
        if not active or not active.get('started'):
            raise match.MatchError('result_before_start')
        resolved=match.outcome(req,active)
        result=resolved['result']
        s=state(conn)
        if active['round']!=s['round']:raise match.MatchError('stale_round')
        old=s['division'];rated=_rated(s)
        pre_rating=s['points'] if rated else 0
        points=({'WIN':30,'DRAW':0,'LOSE':-30} if rated else {'WIN':3,'DRAW':1,'LOSE':0})[result]
        s['points']+=points;s['matches']+=1
        s[{'WIN':'wins','DRAW':'draws','LOSE':'losses'}[result]]+=1
        completed=copy.deepcopy(s)
        outcome=_advance(conn,s,game_id=gid)
        save(conn,s)
        match_history.record_result(conn,match.AI,req,active,resolved,round_id=completed['round'])
        out=_result_response(resp,req,s,outcome,resolved,active,pre_rating,
                             match_history.native_rows(conn,match.AI),
                             completed=completed if outcome else None,phase=_phase(conn,phase))
        match_stats.record_result(conn,match.AI,req,active,resolved)
        match_stats.update_response(conn,match.AI,gid,out)
        match.save_receipt(conn,match.AI,req,out,resolved)
        store.set_meta(conn,'ai_division_active_match','null')
        match.diagnostic(conn,'settled',req,match.AI,active,resolved,response=out)
        store.log_event(conn,'ai_division_result',{'game_id':gid,'result':result,'points_added':points,
                         'completed_round':completed,'outcome':outcome,'state':s})
        conn.commit();return out
    except match.MatchError as exc:
        conn.rollback();return match.reject(conn,mid,req,exc,match.AI,active)
    except Exception:
        conn.rollback();raise

def skip(conn, resp, req, *, session_token=None):
    # The native skip button is an explicit one-division step from D10 to D3.
    # It intentionally does not invent match points or archive a completed
    # round; D3 and above must still be reached by the rated promotion path.
    invalid={'msgid':'CMD_SKIP_LEAGUE_COM_DIVISION','rqid':req.get('rqid'),'result':'ERR_INVALID_PARAM'}
    key=_skip_receipt_key(conn,req,session_token)
    if key is None:
        return invalid
    _begin(conn)
    try:
        cached=store.get_meta(conn,key,'')
        if cached:
            out=json.loads(cached)
            current_phase=_phase(conn)
            if isinstance(out.get('league_info'),dict):
                if current_phase:out['league_info'].update(current_phase)
                # A retry retains its division transition, but must not offer
                # another skip while a later match is running. A preview can
                # be skipped, but replaying a receipt must not cancel it.
                allowed=(state(conn)['division']>3 and not _skip_blocked(
                    match.active_match(conn,match.AI)))
                out['league_info']['can_skip']='YES' if allowed else 'NO'
                store.set_meta(conn,key,json.dumps(out))
            conn.commit();return out
        active=match.active_match(conn,match.AI)
        if _skip_blocked(active):
            conn.rollback();return invalid
        s=state(conn);old=s['division']
        if old <= 3:
            conn.rollback();return invalid
        if active is not None:
            # The explicit Skip action abandons an unstarted opponent in the
            # same transaction as promotion. Late START/RESULT packets cannot
            # revive a game belonging to the previous division.
            game_id=match.positive_id(active['game_id'])
            abandoned={'game_id':game_id,'mode':match.AI,'started':False,'reason':'division_skipped'}
            store.set_meta(conn,'efootxi_match_abandoned_'+match.AI+'_'+str(game_id),json.dumps(abandoned))
            store.log_event(conn,'efootxi_match_abandoned',abandoned)
            store.set_meta(conn,'ai_division_active_match','null')
        completed=copy.deepcopy(s)
        _reset(s, old - 1)
        save(conn,s)
        resp['league_info']=view(resp.get('league_info'),s,'PROMOTED',
                                history_rows=match_history.native_rows(conn,match.AI),
                                completed=completed,phase=_phase(conn))
        resp['result']='NOERR'
        store.set_meta(conn,key,json.dumps(resp))
        store.log_event(conn,'ai_division_skip',{'from':old,'to':s['division'],'points_before':completed['points']})
        conn.commit();return resp
    except Exception:
        conn.rollback();raise
