import sys,json,sqlite3,copy
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding="utf8")
W=Path(__file__).resolve().parent
R=Path(r"D:\codex_document\_temp\efootxi-ucl36-20261211\runtime/gateway-release")
OLD=Path(r"D:\codex_document\_temp\efootxi-ucl36-entry-20261211")
sys.path[:0]=[str(W/"python"),str(OLD),str(R/"work/tools"),r"D:\codex_document\_cache\efootxi-test-deps"]
import ucl36 as u,ucl36_ui as ui,ucl36_entry as entry
u.DATA=R/"outputs/reference"
c=sqlite3.connect(":memory:");c.execute("create table meta(key text primary key,value text)");c.commit()
logic=SimpleNamespace(conn=c,session_match_running=False);u.ensure(c);ui.install(logic);u.new(logic,100)
opened=[];ui.open_native=lambda l:opened.append(True) or True
errors=[]
q=dict(msgid="CMD_GET_EVENT_COMPE_GROUP_STAGE_DRAW",event_compe_id=u.EVENT)
out=entry.route(logic,q["msgid"],q)
if not out or len(out.get("team_data_lists",[]))!=36:errors.append("Real iOS overview event ID is not routed: missing 36 team seats")
q=dict(msgid="CMD_GET_EVENT_LIST_AND_LOG",event_id=[])
source=dict(result="NOERR",event_list=[dict(event_id=90002,event_name="legacy")],event_log_list=[dict(event_id=90002)],event_num=1)
out=entry.project(logic,q["msgid"],source,q)
if len(out["event_list"])!=1 or out["event_list"][0]["event_id"]!=u.EVENT:errors.append("Event list is not exactly one UCL")
if any(x.get("ch_event_type")!="NONE" for x in out["event_list"]):errors.append("Custom UCL still uses stock League/Tournament native schedule cache")
entered=entry.route(logic,'CMD_SET_EVENT_ENTER',dict(event_id=u.EVENT,event_compe_id=0))
if entered['result']!='NOERR' or len(opened)!=2:errors.append('Native UCL centre does not open on the single AI event')
main=entry.project(logic,'CMD_GET_MAINMENU_MATCH_CREATIVE_INFO',dict(result='NOERR',event_info_list=[{},{}],league_division_info={'keep':True}),{})
if len(main['event_info_list'])!=1 or main['league_division_info']!={'keep':True}:errors.append('Event menu filtering changes divisions or leaves duplicate banners')
s=u.rules.create(u.clubs(),100,'playoff-regression');s.update(instance='playoff-regression',created=0,last_error='')
with c:u._save(c,s)
played=0;phases=[]
while u._alive(s):
    m=u._upcoming(s)
    if not m:break
    win=m['stage']!='league' or played<4
    score=([4,0] if win else [0,4]) if m['home']==100 else ([0,4] if win else [4,0])
    u.rules.record(s,m['id'],score);u._upcoming(s) if u._alive(s) else None
    played+=1;phases.append(s['phase'])
rank=s['ranking'].index(100)+1
if not 9<=rank<=24 or played!=17 or s['champion']!=100:errors.append('Play-off route does not progress automatically through 17 matches')
for phase in phases:
    if len(entry.events(s))!=1 or entry.events(s)[0]['event_id']!=u.EVENT:errors.append('Event identity changed')
report=dict(errors=errors,playoff_rank=rank,playoff_route_matches=played,phases=phases)
(W/'regression-result.json').write_text(json.dumps(report,indent=2),encoding='utf8')
print(json.dumps(dict(errors=errors),ensure_ascii=False,indent=2));assert not errors
