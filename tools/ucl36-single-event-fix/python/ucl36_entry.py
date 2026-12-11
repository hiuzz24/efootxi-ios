"""iOS event/competition entry for the independent UCL state, without EFX."""
import copy
import ucl36 as u
KO=u.EVENT+1
PARENT=16336
END=2147483647
def _phase(s):return u.EVENT

def log(s,event=None):
    out=u._log(s);out['event_id']=u.EVENT
    if not s:return out
    ms=[m for m in s['matches'] if s['user_team'] in (m['home'],m['away']) and m['result']]
    mission=out['ch_mission_log'][0];mission['played_match_num']=len(ms)
    scores=[]
    for m in ms:
        totals=[m['result']['score'][i]+(m['result'].get('extra') or [0,0])[i] for i in (0,1)]
        scores.append(totals if m['home']==s['user_team'] else totals[::-1])
    mission.update(win_num=sum(a>b for a,b in scores),win_point=sum(3 if a>b else 1 if a==b else 0 for a,b in scores),goals=sum(a for a,b in scores),goal_diff=sum(a-b for a,b in scores),cleared_count=int(s['phase']=='complete' and s['champion']==s['user_team']))
    return out

def documents(s):
    art=u._wire()['artwork'];title='Champions League · 36 đội';children=[u.EVENT]
    info=dict(event_compe_id=PARENT,core_info=dict(event_compe_name=title,child_event_id_list=children,has_authentic='NO',has_dream='YES',start_time=0,end_time=END,panel_open_time=0,panel_close_time=END,banner_file_name=art['ucl-list'],announce_banner_file_name=art['ucl-announce'],detail_banner_file_name=art['ucl-announce'],bg_file_name=art['ucl-announce']),detail_info=dict(is_team_select='NO',can_reselect_team='NO',has_campaign='NO',detail='Chọn CLB đại diện, dùng Đội của tôi để thi đấu. Mở Tổng quan để xem lịch, bảng, nhánh đấu và danh hiệu.',rule_detail='36 đội, 8 lượt phân hạng. Top 8 vào vòng 16 đội; hạng 9–24 đá play-off. Loại trực tiếp hai lượt, chung kết một trận.',chlid_event_detail_info=[dict(event_id=e,event_name=title,event_start_time=0,event_end_time=END,major_category='CHALLENGE',ch_event_type='NONE',is_vs_user='NO',is_custom_team='YES',match_entry=dict(entry_type='NONE',entity_id_list=[],extra_entity_id=[],player_num=0,range_low=0,range_high=0)) for e in children]))
    played=sum(bool(m['result']) and s['user_team'] in (m['home'],m['away']) for m in s['matches']) if s else 0
    phase=_phase(s);qualified=bool(s and s['ranking'] and s['user_team'] in s['ranking'][:24]);complete=bool(s and (s['phase']=='complete' or not u._alive(s)))
    progress=dict(event_compe_id=PARENT,core_log=dict(is_entered='YES' if s else 'NO',is_cleared='YES' if s and s['champion']==s['user_team'] else 'NO',is_need_team_select='NO' if s else 'YES',is_unqualified='YES' if complete and s['champion']!=s['user_team'] else 'NO'),detail_log=dict(selected_team_id=s['user_team'] if s else 0,progress_event_id=phase,progress_match_count=played,played_match_count_in_compe=played,progress_condition_log=[dict(event_id=u.EVENT,is_cleared='YES' if s and s['champion']==s['user_team'] else 'NO')],is_eula_disp='NO'))
    return info,progress

def events(s):
    e=u._event(s)
    # Use the normal AI challenge shell. Stock LEAGUE/TOURNAMENT screens assume
    # native schedule-cache arrays populated by the official service.
    e.update(event_id=u.EVENT,compe_unit_id=65535,ch_event_type='NONE',event_name=u.TITLE,event_list_disp_name=u.TITLE,link_title_list=[],link_url_list=[],description_text='Một giải liên tục: phân hạng → play-off → loại trực tiếp → chung kết. Bảng giải mở tự động khi vào sự kiện.',is_nonsupport='NO',is_official_competition='NO',has_eula='NO',has_ranking='NO')
    e['ch_mission_info_list'][0]['match_count']=17
    e['ch_mission_info_list'][0]['clear_condition']=dict(type='NONE',value=0)
    return [e]

def project(logic,mid,reply,req=None):
    if not isinstance(reply,dict) or reply.get('result')!='NOERR':return reply
    supported=('CMD_GET_EVENT_LIST_AND_LOG','CMD_GET_EVENT_LIST_AND_INFO','CMD_GET_EVENT_COMPE_INFO','CMD_GET_MAINMENU_MATCH_CREATIVE_INFO')
    if mid not in supported:return reply
    s=u.state(logic.conn);out=copy.deepcopy(reply)
    if mid=='CMD_GET_MAINMENU_MATCH_CREATIVE_INFO':
        out['event_info_list']=[dict(event_banner=u._wire()['artwork']['ucl-list'],event_match_label='DREAM',event_info_type='AI_MATCH',event_end_time=END,event_recommend_kind='NONE',event_recommend_str='',event_recommend_info_type='BOTH')]
    elif mid=='CMD_GET_EVENT_COMPE_INFO':
        info,progress=documents(s);out['info_list']=[info];out['log_list']=[progress]
    else:
        out['event_list']=events(s);out['event_log_list']=[log(s)] if s else [];out['event_num']=1
    return out

def _chosen(logic,req):
    allowed={t['id'] for t in u.clubs()};supplied=[req[k] for k in ('select_team_id','team_id','base_team_id') if req.get(k) not in (None,0)]
    if any(type(t)is not int or t not in allowed for t in supplied) or len(set(supplied))>1:raise u.rules.UclError('CLB đại diện không hợp lệ.')
    s=u.state(logic.conn)
    if supplied:
        team=supplied[0]
        if not s or team!=s['user_team'] or req.get('is_reset')=='YES':u.new(logic,team,s['instance'] if s else None)
    elif not s:
        squad=next((x for x in u.store.squads(logic.conn) if x['squad_id']==u.store.main_squad_id(logic.conn)),{})
        team=(squad.get('squad_data') or {}).get('team_id',100);u.new(logic,team if type(team)is int and team in allowed else 100)
    return u.state(logic.conn)

def route(logic,mid,req):
    event=req.get('event_id');parent=req.get('event_compe_id',req.get('compe_unit_id'));ours=event in (u.EVENT,KO,str(u.EVENT),str(KO)) or parent in (PARENT,str(PARENT),u.EVENT,str(u.EVENT),KO,str(KO)) or (mid=='CMD_GET_EVENT_COMPE_INFO' and parent in ([PARENT],[str(PARENT)],[u.EVENT],[str(u.EVENT)],[KO],[str(KO)])) or (getattr(logic,'_ucl36_selected',False) and parent is None and event is None and mid in ('CMD_TEAM_SELECT','CMD_GET_USEABLE_TEAM_LIST','CMD_GET_EVENT_COMPE_GROUP_STAGE_DRAW','CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST'))
    if not ours:return None
    s=u.state(logic.conn)
    if mid=='CMD_GET_EVENT_COMPE_INFO':
        info,progress=documents(s);return u._ok(mid,req,info_list=[info],log_list=[progress])
    if mid=='CMD_CHECK_EVENT_COMPE_USER':return u._ok(mid,req,is_cheat_user='NO',is_out_of_countries='NO')
    if mid=='CMD_GET_USEABLE_TEAM_LIST':return u._ok(mid,req,errcode=0,use_league_category='YES',useable_team_list=[t['id'] for t in u.clubs()])
    if mid in ('CMD_ENTER_EVENT_COMPE','CMD_TEAM_SELECT'):
        if mid=='CMD_TEAM_SELECT' or any(req.get(k) for k in ('select_team_id','team_id','base_team_id')):s=_chosen(logic,req)
        logic._ucl36_selected=True;info,progress=documents(s)
        return u._ok(mid,req,event_compe_info=info,event_compe_log=progress,is_invalid='NO')
    if mid=='CMD_GET_EVENT_COMPE_GROUP_STAGE_DRAW':
        import ucl36_ui
        ucl36_ui.open_native(logic)
        # The stock widget receives team seats; the UIKit centre owns the full tables.
        rows=[dict(group_index=n//6+1,team_index=n%6+1,team_id=r['team']) for n,r in enumerate(u.rules.table(s))] if s else [dict(group_index=n//6+1,team_index=n%6+1,team_id=t['id']) for n,t in enumerate(u.clubs())]
        return u._ok(mid,req,team_data_lists=rows)
    if mid=='CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST':
        import ucl36_ui
        ucl36_ui.open_native(logic)
        ms=u.rules.pending(s) if s and s['phase']!='league' else []
        return u._ok(mid,req,compe_unit_id=PARENT,match_count=len(ms),tournament_match_list=[dict(home_team_id=m['home'],away_team_id=m['away']) for m in ms])
    if event in (u.EVENT,KO,str(u.EVENT),str(KO)):
        if mid=='CMD_SET_EVENT_ENTER':
            s=_chosen(logic,req) if not s else s
            s=u.progress(logic)
        r=dict(req,event_id=u.EVENT);out=u.dispatch(logic,mid,r)
        if out is not None:
            if isinstance(out.get('event_log'),dict):out['event_log']=log(u.state(logic.conn))
            if mid=='CMD_SET_EVENT_ENTER':
                import ucl36_ui
                ucl36_ui.open_native(logic)
            return out
    return None

def settle(logic,mid,req,out):
    if mid!='CMD_GET_VSCOM_GAME_RESULT' or out.get('result')!='NOERR' or not u._game(logic.conn,req.get('game_id')):return out
    s=u.state(logic.conn);g=u._game(logic.conn,req['game_id']);f=next(m for m in s['matches'] if m['id']==g['fixture']);event=u.EVENT
    out=copy.deepcopy(out);r=out['game_end_result']['extra_match_result']['event_match_result'];r.update(event_log=log(s,event),event_compe_log=documents(s)[1])
    if s['phase']=='complete' and s['champion']==s['user_team']:r['ch_mission_result']='ALL_CLEARED'
    elif not u._alive(s):r['ch_mission_result']='CHALLENGE_CLEARED'
    else:r['ch_mission_result']='CONTINUE'
    return out


