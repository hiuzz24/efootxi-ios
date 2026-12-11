"""Independent iOS UCL service and native single-AI-event adapter."""
from __future__ import annotations
import copy,hashlib,json,random,time,uuid
from functools import lru_cache
from pathlib import Path
import club_store as store
import ucl36_rules as rules
import ucl36_native as native

EVENT=1136136
DATA=Path(__file__).resolve().parents[2]/'outputs/reference'
TITLE='Champions League · 36 đội'
STAGES={'league':'Vòng phân hạng','playoff':'Play-off','r16':'Vòng 16 đội','quarter':'Tứ kết','semi':'Bán kết','final':'Chung kết','complete':'Kết thúc'}

def _dump(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))

@lru_cache(maxsize=1)
def clubs():return json.loads((DATA/'ios-ucl36-clubs.json').read_text(encoding='utf8'))['teams']

@lru_cache(maxsize=1)
def _wire():return json.loads((DATA/'ios-ucl36-event-wire.json').read_text(encoding='utf8'))

def ensure(c):
    if c.execute("select 1 from sqlite_master where name='ios_ucl36_state'").fetchone():return
    if c.in_transaction:raise rules.UclError('Hãy đóng màn hiện tại rồi mở lại giải đấu.')
    c.executescript('''CREATE TABLE ios_ucl36_state(id INTEGER PRIMARY KEY CHECK(id=1),json TEXT NOT NULL);
    CREATE TABLE ios_ucl36_games(game_id INTEGER PRIMARY KEY,instance TEXT NOT NULL,fixture TEXT NOT NULL,json TEXT NOT NULL);
    CREATE TABLE ios_ucl36_receipts(game_id INTEGER PRIMARY KEY,identity TEXT NOT NULL,response TEXT NOT NULL);
    CREATE TABLE ios_ucl36_honours(instance TEXT PRIMARY KEY,team_id INTEGER NOT NULL,won_at INTEGER NOT NULL);''')

def state(c):
    ensure(c);r=c.execute('select json from ios_ucl36_state where id=1').fetchone();return json.loads(r[0]) if r else None

def _save(c,s):c.execute('insert into ios_ucl36_state values(1,?) on conflict(id) do update set json=excluded.json',(_dump(s),))

def _game(c,gid):
    if type(gid)is not int:return None
    r=c.execute('select json from ios_ucl36_games where game_id=?',(gid,)).fetchone();return json.loads(r[0]) if r else None

def _save_game(c,g):c.execute('insert into ios_ucl36_games values(?,?,?,?) on conflict(game_id) do update set json=excluded.json',(g['game_id'],g['instance'],g['fixture'],_dump(g)))

def new(logic,team,expected=None):
    c=logic.conn;old=state(c)
    if type(team)is not int or team not in {t['id'] for t in clubs()}:raise rules.UclError('Chọn một CLB trong danh sách 36 đội.')
    if getattr(logic,'session_match_running',False):raise rules.UclError('Hãy kết thúc trận đang đá trước khi tạo giải mới.')
    if old and expected!=old['instance']:raise rules.UclError('Giải đấu đã thay đổi. Hãy tải lại trước khi tạo giải mới.')
    instance=uuid.uuid4().hex;s=rules.create(clubs(),team,instance);s.update(instance=instance,created=int(time.time()),last_error='')
    with c:_save(c,s)
    native.clear();logic._ucl36_selected=True;return view(logic)

def _alive(s):
    if s['phase']=='complete':return False
    if s['ranking'] and s['user_team'] not in s['ranking'][:24]:return False
    for m in s['matches']:
        if m['stage']!='league' and m['leg']==m['legs'] and m['result'] and s['user_team'] in (m['home'],m['away']) and m['result']['winner']!=s['user_team']:return False
    return True

def _bot(s,m):
    # These are explicitly simulated AI-v-AI fixtures, never the user's match.
    r=rules._random(s['seed'],'simulation/'+m['id']);a=s['teams'][str(m['home'])]['coefficient'];b=s['teams'][str(m['away'])]['coefficient'];score=[r.randrange(4)+int(a>b+40),r.randrange(4)+int(b>a+40)];ctx=rules.context(s,m);ex=pk=None
    if ctx['extra'] and score[0]+ctx['seed'][0]==score[1]+ctx['seed'][1]:
        ex=[r.randrange(2),r.randrange(2)]
        if ex[0]==ex[1]:pk=[5,4] if r.randrange(2) else [4,5]
    rules.record(s,m['id'],score,ex,pk,[r.randrange(5),r.randrange(5)])

def _upcoming(s):
    while _alive(s):
        pending=list(rules.pending(s))
        if not pending:return None
        own=next((m for m in pending if s['user_team'] in (m['home'],m['away'])),None)
        for m in pending:
            if m is not own:_bot(s,m)
        if own:return own
    return None

def progress(logic):
    s=state(logic.conn)
    if s and _alive(s):
        with logic.conn:
            _upcoming(s);_save(logic.conn,s)
    return s

def _cpu(logic,team,seed):
    import league_opponents,ai_opponent_lineup,cup_runtime,cup_opponent_bindings
    try:out,_=league_opponents.build(logic.conn,team)
    except cup_opponent_bindings.BindingError:
        pool=cup_runtime.cpu_card_pool(logic);provider=ai_opponent_lineup.DivisionOpponents(logic.conn,get_card_pool=lambda:pool);out,_=provider.build(rng=random.Random(seed));out['team_data'].update(base_team_id=team,team_name=next(t['name'] for t in clubs() if t['id']==team))
    import myleague_extra_stats
    active=dict(opponent=out,started=False);myleague_extra_stats.apply(active);return active['opponent']

def prepare(logic):
    c=logic.conn;s=state(c)
    if getattr(logic,'session_match_running',False):
        # Native UI cannot select a second fixture while any match is running.
        active=c.execute('select json from ios_ucl36_games order by game_id desc limit 1').fetchone()
        if not active or json.loads(active[0]).get('status')!='started':raise rules.UclError('Hãy kết thúc trận đang chơi trước.')
    if not s:raise rules.UclError('Mở sự kiện Champions League để tạo giải.')
    with c:
        m=_upcoming(s)
        if not m:_save(c,s);raise rules.UclError('Bạn đã kết thúc giải. Mở bảng giải để xem kết quả.')
        row=c.execute('select json from ios_ucl36_games where instance=? and fixture=? order by game_id desc limit 1',(s['instance'],m['id'])).fetchone();g=json.loads(row[0]) if row else None;session=str(getattr(logic,'_match_session',''))
        if g and g['status'] in ('prepared','started') and (g['status']!='started' or g.get('session')==session):_save(c,s);return s,g
        if g:g['status']='interrupted';_save_game(c,g)
        import match_protocol
        gid=match_protocol.next_game_id(c);other=m['away'] if m['home']==s['user_team'] else m['home'];side='HOME' if m['home']==s['user_team'] else 'AWAY';opponent=_cpu(logic,other,gid);opponent.update(game_id=gid,cpu_level='LEGEND',side='AWAY' if side=='HOME' else 'HOME')
        g=dict(game_id=gid,instance=s['instance'],fixture=m['id'],status='prepared',session=session,side=side,opponent=opponent,context=rules.context(s,m),other=other)
        _save(c,s);_save_game(c,g)
    return s,g

def _log(s):
    log=copy.deepcopy(_wire()['log']);log.update(event_id=EVENT,entry_status='ENTRY',use_preset_team_id=0)
    empty=dict(reward_count=0,event_reward_list=[],rank_from=0,rank_to=0,panel_mission_progress_info=[])
    log['ch_mission_log']=[dict(ch_mission='NORMAL',com_level='LEGEND',is_entry_mission='YES',is_current_mission='YES',win_num=0,win_point=0,goals=0,goal_diff=0,played_match_num=0,cleared_count=0,ch_rival_team_id=0,first_clear_reward_list=empty,first_reward_second_list=copy.deepcopy(empty),vscom_event_reward=[],first_cleared_com_level='VERYEASY',can_skip='NO')]
    return log

def _fixture(s):
    return next((m for m in rules.pending(s) if s['user_team'] in (m['home'],m['away'])),None)

def _event(s):
    e=copy.deepcopy(_wire()['event']);e.update(event_id=EVENT,event_name=TITLE,event_list_disp_name=TITLE,description_text='Giải offline theo thể thức 36 đội. Xem bảng và nhánh đấu trong EFX → Champions League.',rule_detail_text='Mỗi đội đá 8 trận. Top 8 vào vòng 16 đội; hạng 9–24 đá play-off. Loại trực tiếp hai lượt; chung kết một trận. Không tính bàn thắng sân khách.',event_start_time=0,event_end_time=2147483647,event_panel_close_time=2147483647,is_vsai_gameplan_disp='YES',is_vsai_force_no_substitute='NO',banner_file_name=_wire()['artwork']['ucl-list'],announce_banner_file_name=_wire()['artwork']['ucl-announce'],detail_banner_file_name=_wire()['artwork']['ucl-announce'],event_menu_banner_file_name=_wire()['artwork']['ucl-list'],is_vsai_custom_team='NO',vsai_team_id_for_emblem=0,event_panel_open_time=0)
    for k in ('main_reward_list','achievement_name_list','link_title_list','link_url_list','campaign_info'):e[k]=[]
    f=_fixture(s) if s else None;ctx=rules.context(s,f) if f else None;extra=bool(ctx and ctx['extra']);e['match_env'].update(cpu_level='LEGEND',exTime='YES' if extra else 'NO',pk='YES' if extra else 'NO',injury='YES',substitution=5,substitution_times=3,exSubstitution='YES')
    return e

def project(logic,mid,reply,req=None):
    import ucl36_entry
    return ucl36_entry.project(logic,mid,reply,req)


def _ok(mid,req,**fields):return dict(msgid=mid,rqid=req.get('rqid'),result='NOERR',**fields)

def _template(logic,mid):
    out=logic.responses.get(mid) or logic.templates.get(mid)
    if out:return copy.deepcopy(out)
    if mid=='CMD_GET_VSCOM_GAME_RESULT':
        import ziru_data
        return ziru_data.payload('vscom_game_result_template.json')
    raise rules.UclError('Thiếu cấu trúc trả lời gốc iOS: '+mid)

def _start(logic,req,g,s):
    if g['instance']!=s['instance']:raise rules.UclError('Trận thuộc giải cũ.')
    if g['status'] not in ('prepared','started'):raise rules.UclError('Trận này đã kết thúc; hãy chuẩn bị trận tiếp theo.')
    if req.get('side') not in (None,g['side']):raise rules.UclError('Phía sân của trận đã thay đổi.')
    import owned_coaches,match_sides
    squad=next(x for x in store.squads(logic.conn) if x['squad_id']==store.main_squad_id(logic.conn));plan=squad['squad_data'];entries=logic._home_entries(plan['player_list'],log_substitutes=False)
    if len(entries)<11:raise rules.UclError('Đội của tôi chưa có đủ 11 cầu thủ.')
    refs=[p['gameplayer_id'] for p in entries]
    if g['status']=='started' and g.get('own_refs')!=refs:raise rules.UclError('Đội hình trận đang đá đã được giữ cố định.')
    out=_template(logic,'CMD_START_GAME');out.update(msgid='CMD_START_GAME',rqid=req.get('rqid'),game_id=g['game_id'],result='NOERR');out['squad_data_home']=dict(player_list=entries,squad_gameplan=copy.deepcopy(plan['squad_gameplan']),team_id=s['user_team']);coach=owned_coaches.resolve(logic.conn,plan.get('coach'))
    if coach:out['squad_data_home']['coach']=coach
    # The standard iOS AI consumer cached all CPU players in GET_VSCOM_OPPONENT.
    out['squad_data_away']=None
    out['uniform_list_home']=dict(base_team_id=s['user_team'],uniform_list=store.default_uniforms(s['user_team']));out['uniform_list_away']=dict(base_team_id=g['other'],uniform_list=store.default_uniforms(g['other']));match_sides.place_controlled_start(out,g['side'])
    g['generation']=native.publish(g['game_id'],g['context']['leg'],g['context']['seed']);g.update(status='started',own_refs=refs,session=str(getattr(logic,'_match_session','')))
    with logic.conn:_save_game(logic.conn,g)
    logic.session_match_running=True;return out

def _scores(req,ctx):
    rows=req.get('score')
    if not isinstance(rows,list) or len(rows)!=2 or any(not isinstance(x,dict) or not any(k in x for k in ('score_1st','score_2nd')) for x in rows):raise rules.UclError('Thiếu tỷ số sân nhà và sân khách.')
    if any(x.get('side') is not None for x in rows):
        if {x.get('side') for x in rows}!={'HOME','AWAY'}:raise rules.UclError('Không xác định được phía sân.')
        rows=sorted(rows,key=lambda x:x['side']!='HOME')
    keys=('score_1st','score_2nd','score_ex1st','score_ex2nd','score_pk')
    if any(type(x.get(k,0))is not int or not 0<=x.get(k,0)<=100 for x in rows for k in keys):raise rules.UclError('Tỷ số trận không hợp lệ.')
    score=[x.get('score_1st',0)+x.get('score_2nd',0) for x in rows];extra=[x.get('score_ex1st',0)+x.get('score_ex2nd',0) for x in rows];pk=[x.get('score_pk',0) for x in rows];tied=score[0]+ctx['seed'][0]==score[1]+ctx['seed'][1]
    return score,extra if any(extra) or ctx['extra'] and tied else None,pk if any(pk) else None

def _result_reply(logic,req,s,g,score,extra,pk):
    out=_template(logic,'CMD_GET_VSCOM_GAME_RESULT');out.update(msgid='CMD_GET_VSCOM_GAME_RESULT',rqid=req.get('rqid'),result='NOERR',game_id=g['game_id']);end=out['game_end_result'];r=end['match_result'];total=[score[i]+(extra or [0,0])[i] for i in (0,1)];decision=pk or total;ours,theirs=decision if g['side']=='HOME' else decision[::-1];r.update(gameend_reason='NORMAL_END',abnormalend_reason='NOERR',game_res='WIN' if ours>theirs else 'LOSE' if ours<theirs else 'DRAW',score_data=dict(home_score=total[0],away_score=total[1]))
    p=r.get('player_data') or {};p.update(user_id=int(req.get('user_id') or store.get_meta(logic.conn,'user_id','0')),team_id=s['user_team'],side=g['side'],rating=0,oldrating=0,cont_win_num=0)
    if isinstance(p.get('user_info'),dict):p['user_info'].update(user_id=p['user_id'],user_name=store.get_meta(logic.conn,'user_name',''))
    r['player_data']=p;extras=end.setdefault('extra_match_result',{})
    for k,v in list(extras.items()):extras[k]=[] if isinstance(v,(list,dict)) else 0 if type(v)is int else v
    extras['event_match_result']=dict(event_major_category='CHALLENGE',event_name=TITLE,event_is_invalid='NO',ch_mission_result='ALL_CLEARED' if s['phase']=='complete' else 'CONTINUE',event_log=_log(s))
    for k in ('achievement_notification','sheet_list','fame_notification','fameIdList','revealed_bingo_link_card_list','empty_slot_info_list'):end[k]=[]
    if isinstance(end.get('analyst_get_game_result_info'),dict):end['analyst_get_game_result_info'].update(advice_info_match_list=[],analyse_json='[]',advice_json='[]')
    return out

def finish(logic,req,g,s):
    c=logic.conn
    if g['instance']!=s['instance'] or g['status'] not in ('started','finished'):raise rules.UclError('Trận chưa bắt đầu hoặc thuộc giải cũ.')
    mr=req.get('match_result') or {};reason=mr.get('abnormalend_reason') or mr.get('gameend_reason')
    if reason not in ('NOERR','NORMAL_END','NORMAL','') or reason is None:raise rules.UclError('Trận chưa kết thúc bình thường. Có thể vào lại trận này.')
    score,extra,pk=_scores(req,g['context']);identity=hashlib.sha256(_dump([score,extra,pk]).encode()).hexdigest();receipt=c.execute('select identity,response from ios_ucl36_receipts where game_id=?',(g['game_id'],)).fetchone()
    if receipt:
        if receipt[0]!=identity:raise rules.UclError('Trận đã có kết quả khác.')
        out=json.loads(receipt[1]);out['rqid']=req.get('rqid');return out
    ack=native.status()
    if g['context']['leg']==2 and (ack.get('game_id')!=g['game_id'] or not ack.get('applied')):raise rules.UclError('Engine chưa xác nhận tỷ số lượt đi; tiến trình giải đã được giữ nguyên.')
    with c:
        discipline=req.get('ucl_discipline',[0,0]);rules.record(s,g['fixture'],score,extra,pk,discipline);_upcoming(s) if _alive(s) else None;g['status']='finished';_save_game(c,g);_save(c,s)
        if s['phase']=='complete' and s['champion']==s['user_team']:c.execute('insert or ignore into ios_ucl36_honours values(?,?,?)',(s['instance'],s['user_team'],int(time.time())))
        out=_result_reply(logic,req,s,g,score,extra,pk);c.execute('insert into ios_ucl36_receipts values(?,?,?)',(g['game_id'],identity,_dump(out)))
    native.clear(g['game_id']);logic.session_match_running=False;return out

def view(logic):
    c=logic.conn;s=state(c);honours=[dict(team=i,won_at=t) for i,t in c.execute('select team_id,won_at from ios_ucl36_honours order by won_at desc limit 20')];out=dict(exists=bool(s),clubs=clubs(),honours=honours,native=native.status(),entry='Trận đấu → Sự kiện AI → '+TITLE)
    if not s:return out
    own=s['user_team'];out.update(instance=s['instance'],own=own,phase=s['phase'],phase_label=STAGES[s['phase']],table=rules.table(s),matches=s['matches'],teams=s['teams'],next=_fixture(s),alive=_alive(s),champion=s['champion'],runner_up=s['runner_up'],last_error=s.get('last_error',''))
    return out

def panel(logic,req):
    action=req.get('action','view')
    if action=='view':return view(logic)
    if action=='create':return new(logic,req.get('team_id'),req.get('instance'))
    if action=='prepare':
        if not native.status()['available']:raise rules.UclError('Bản game chưa có cầu nối UCL tương ứng.')
        s,g=prepare(logic);logic._ucl36_selected=True;out=view(logic);out['prepared_game']=g['game_id'];return out
    raise rules.UclError('Thao tác giải đấu không hợp lệ.')

def dispatch(logic,mid,req):
    c=logic.conn;ensure(c);gid=req.get('game_id');g=_game(c,gid);explicit=req.get('event_id') in (EVENT,str(EVENT));selected=bool(getattr(logic,'_ucl36_selected',False));lifecycle=('CMD_GET_VSCOM_OPPONENT','CMD_GET_MYCLUB_VSCOM_OPPONENT','CMD_START_GAME','CMD_GET_VSCOM_GAME_RESULT'); selected_commands=lifecycle+('CMD_CHECK_MATCH_ENABLE','CMD_GET_EVENT_SELF_RECORD','CMD_GET_EVENT_MISSION_AI_MATCH_LIST','CMD_SET_EVENT_MISSION_DISPED','CMD_SET_EVENT_LEAVE','CMD_SET_EVENT_GAMEPLAN','CMD_SET_MYCLUB_SPECIAL_DREAM_SQUAD_INFO')
    if not explicit and not g and not (selected and req.get('event_id') in (None,0,'0') and mid in selected_commands and (mid not in lifecycle or req.get('match_category') in ('EVENT_SQUAD_CHALLENGE','EVENT_CHALLENGE_CUSTOM','EVENT_COM'))):return None
    s=state(c)
    if mid=='CMD_SET_EVENT_LEAVE':logic._ucl36_selected=False;native.clear();return _ok(mid,req)
    if mid=='CMD_SET_EVENT_ENTER':
        if not s:raise rules.UclError('Mở sự kiện Champions League để tạo giải.')
        logic._ucl36_selected=True;return _ok(mid,req,**copy.deepcopy(_wire()['entry']),event_id=EVENT,event_log=_log(s),special_dream_squad_data=dict(squad_data=[],initial_settings='NO',rental_gameplayer_list=[],rental_team_id=0,liveupdate_version=0))
    if mid=='CMD_GET_EVENT_MISSION_AI_MATCH_LIST':
        if not s:return _ok(mid,req,match_list=[])
        team=s['user_team'];return _ok(mid,req,match_list=[dict(team_id=m['away'] if m['home']==team else m['home'],my_side='HOME' if m['home']==team else 'AWAY') for m in s['matches'] if team in (m['home'],m['away'])])
    if mid=='CMD_GET_EVENT_SELF_RECORD':return _ok(mid,req,event_id=EVENT,self_record_data_lists=[],event_log=_log(s))
    if mid=='CMD_CHECK_MATCH_ENABLE':return _ok(mid,req,maintenance_time=0,maintenance_warn='NO',manner='A',event_no_entry_warn='NO')
    if mid in ('CMD_SET_EVENT_MISSION_DISPED','CMD_SET_MYCLUB_SPECIAL_DREAM_SQUAD_INFO','CMD_SET_EVENT_GAMEPLAN'):return _ok(mid,req)
    if mid in ('CMD_GET_VSCOM_OPPONENT','CMD_GET_MYCLUB_VSCOM_OPPONENT'):
        s,g=prepare(logic);native.publish(g['game_id'],g['context']['leg'],g['context']['seed']);return dict(copy.deepcopy(g['opponent']),msgid=mid,rqid=req.get('rqid'),result='NOERR')
    if mid=='CMD_START_GAME':
        if not g:raise rules.UclError('Chưa chuẩn bị đối thủ cho trận này.')
        return _start(logic,req,g,s)
    if mid=='CMD_GET_VSCOM_GAME_RESULT':
        if not g:raise rules.UclError('Không tìm thấy trận đấu của giải.')
        return finish(logic,req,g,s)
    return None

def install(logic,ios=None):
    if getattr(logic,'_ucl36_installed',False):return
    ensure(logic.conn);previous=logic.handle
    def handle(mid,req):
        try:
            import ucl36_entry as entry
            out=entry.route(logic,mid,req)
            if out is None:out=dispatch(logic,mid,req)
            if out is not None:return entry.settle(logic,mid,req,out)
            if mid in ('CMD_GET_VSCOM_OPPONENT','CMD_GET_MYCLUB_VSCOM_OPPONENT','CMD_SET_EVENT_ENTER'):
                logic._ucl36_selected=False;native.clear()
            return project(logic,mid,previous(mid,req),req)
        except (rules.UclError,RuntimeError) as exc:
            with logic.conn:store.log_event(logic.conn,'ios_ucl36_error',dict(command=mid,reason=str(exc)))
            return dict(msgid=mid,rqid=req.get('rqid'),result='ERR_INVALID_PARAM',ucl_error=str(exc))
    logic.handle=handle;logic._ucl36_installed=True
    if ios is not None:
        previous_adapter=ios._adapt_ios_response
        def adapt(req,response):return project(logic,req.get('msgid'),previous_adapter(req,response),req)
        ios._adapt_ios_response=adapt

