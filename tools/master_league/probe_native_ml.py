"""Probe against a read-only source DB cloned into memory; never edits a game save."""
import copy
import gzip
import json
from pathlib import Path
import sqlite3
import sys
import traceback
sys.stdout.reconfigure(encoding='utf-8')
EF=Path(r'D:\Efootxi2027-iOS')
TOOLS=EF/'source/gateway-release/work/tools'
sys.path[:0]=[str(TOOLS),r'D:\PES2027\pes2027-mod\ios\efootxi',str(EF/'stage/Payload/PESmobile.app/efootxi/bridge')]
import msgpack
import gate_logic
import club_store as store
import ml_event
import efx_ml_compat as compat


def make_logic():
    corpus={}
    for p in sorted((EF/'source/gateway-release/outputs/reference/decrypted').glob('*_resp.txt')):
        try:
            r=msgpack.unpackb(p.read_bytes(),raw=False,strict_map_key=False)
            if isinstance(r,dict) and r.get('msgid'):corpus.setdefault(r['msgid'],r)
        except (ValueError,TypeError,msgpack.UnpackException):pass
    src=sqlite3.connect('file:D:/Efootxi2027-iOS/source/gateway-release/outputs/efootball/local-club.sqlite3?mode=ro',uri=True)
    conn=sqlite3.connect(':memory:');src.backup(conn);src.close()
    return gate_logic.GateLogic(corpus,conn=conn)


def create_req(logic,team=101,rqid='create-101'):
    base=copy.deepcopy(store.squads(logic.conn)[0]['squad_data'])
    preset=compat._club_defaults()['teams'][str(team)]
    base['player_list']=[dict(gameplayer_id=dict(id=pid,serial=0),uniform_number=num) for pid,num in preset['players']]
    for form in (base.get('squad_gameplan') or {}).get('formation') or []:
        if preset['formation']:
            shape=[dict(role=r,position_x=x,position_y=y) for r,x,y in preset['formation']]
            form.update(formation_offensive=shape,formation_defensive=copy.deepcopy(shape),team_style=preset['native_style'])
    return dict(msgid='CMD_CREATE_ML_EVENT_SQUAD',rqid=rqid,event_id=1030006,
                squad_data=dict(selected_team_id=team,squad_data=base))


def main():
    logic=make_logic();conn=logic.conn
    print('CORPUS',len(logic.responses))
    for cmd,req in [('CMD_GET_EVENT_LIST_AND_LOG',{}),('CMD_GET_ML_EVENT_INFO',{}),
                    ('CMD_CREATE_ML_EVENT_SQUAD',create_req(logic)),
                    ('CMD_GET_ML_EVENT_INFO',{}),('CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST',{})]:
        try:
            req.update(msgid=cmd,rqid=req.get('rqid') or 'probe-'+cmd)
            r=logic.handle(cmd,req)
            print(cmd,r.get('result'),'keys',list(r)[:12])
            if 'event_list' in r:print('ML EVENTS',[(x.get('event_id'),x.get('event_name'),x.get('title')) for x in r['event_list'] if 'ml_event_info' in x or x.get('event_id')==1030006])
            if cmd=='CMD_CREATE_ML_EVENT_SQUAD':print('STATE', {k:v for k,v in ml_event.state(conn).items() if k not in ('ml_players','squad','match_schedule','competition_teams')})
            if cmd=='CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST':print('MARKET',r.get('gameplayer_list_total'),str((r.get('gameplayer_list') or [])[:1])[:1000])
        except Exception:traceback.print_exc()
    for i in range(3):
        cmd='CMD_SEND_ML_EVENT_PROCEED';req=dict(msgid=cmd,rqid='auto-'+str(i),event_id=1030006,is_skip_match='YES',cpu_level='NORMAL')
        try:
            r=logic.handle(cmd,req);print('AUTO',r.get('result'),str(r)[:1000]);s=ml_event.state(conn);print('ROUND',s.get('fixture'),'LIFE',s.get('life'),'POINT',s.get('point'))
        except Exception:traceback.print_exc()
    (EF/'review/master-league-20261026/probe-state.json').write_text(json.dumps(ml_event.state(conn),ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
