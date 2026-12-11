import sys,json,sqlite3,copy,types
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf8');W=Path(__file__).resolve().parent;R=Path(r'D:\codex_document\_temp\efootxi-ucl36-20261211\runtime/gateway-release');OLD=Path(r'D:\codex_document\_temp\efootxi-ucl36-entry-20261211');sys.path[:0]=[str(W/'python'),str(OLD),str(R/'work/tools'),r'D:\codex_document\_cache\efootxi-test-deps']
import ucl36 as u,ucl36_ui as ui,ucl36_entry as entry
u.DATA=R/'outputs/reference';c=sqlite3.connect(':memory:');c.execute('create table meta(key text primary key,value text)');c.execute("insert into meta values('gp','100')");c.commit();logic=SimpleNamespace(conn=c,session_match_running=False);u.ensure(c);ui.install(logic)
empty=ui.model(logic,dict(tab=0));assert empty['primary_action']=='create' and empty['instance'] is None
u.new(logic,100);s=u.state(c);models={}
for tab in range(5):
 m=ui.model(logic,dict(tab=tab));json.dumps(m);assert m['native_ui'] and m['sections']
 if tab==1:assert sum(len(sec['rows']) for sec in m['sections'])==36
 if tab==2:assert sum(len(sec['rows']) for sec in m['sections'])==8
 if tab==3:assert len(m['sections'])==5
models['empty']=empty
for req in (dict(tab=True),dict(tab=5),dict(own_only='YES')):
 try:ui.model(logic,req);raise AssertionError('bad view parameters accepted')
 except u.rules.UclError:pass
# Use real tournament rules to generate an earned title fixture for UI/prize tests.
while s['phase']!='complete':
 for m in list(u.rules.pending(s)):
  if s['user_team'] in (m['home'],m['away']):
   score=[4,0] if m['home']==s['user_team'] else [0,4];u.rules.record(s,m['id'],score)
  else:u._bot(s,m)
with c:
 u._save(c,s);c.execute('insert into ios_ucl36_honours values(?,?,?)',(s['instance'],100,1800000000))
assert s['champion']==100 and len(s['matches'])==189
for tab in range(5):models[str(tab)]=ui.model(logic,dict(tab=tab))
assert sum(len(sec['rows']) for sec in models['2']['sections'])==15
assert sum(len(sec['rows']) for sec in ui.model(logic,dict(tab=2,own_only=False))['sections'])==189
assert models['4']['sections'][0]['rows'][0]['claim']==s['instance']
first=ui.claim(logic,s['instance']);second=ui.claim(logic,s['instance']);assert first['gp']==1_000_000 and second['already_claimed'] and u.store.get_meta(c,'gp')=='1000100'
assert ui.model(logic,dict(tab=4))['sections'][0]['rows'][0]['claim']==''
for instance in ('unknown',None,2,'x'*65):
 before=list(c.execute('select * from meta'))
 try:ui.claim(logic,instance);raise AssertionError('unearned title accepted')
 except u.rules.UclError:assert list(c.execute('select * from meta'))==before
with c:c.execute("insert into ios_ucl36_honours values('fixed-fixture',100,1800000001)");c.execute("insert into meta values('account_resource_fixed','9999')")
assert ui.claim(logic,'fixed-fixture')['mode']=='fixed' and u.store.get_meta(c,'gp')=='1000100'
with c:c.execute("delete from meta where key='account_resource_fixed'");c.execute("update meta set value='2147483640' where key='gp'");c.execute("insert into ios_ucl36_honours values('cap-fixture',100,1800000002)")
assert ui.claim(logic,'cap-fixture')['gp']==7 and u.store.get_meta(c,'gp')=='2147483647'
assert not ui.open_native(logic)
import ctypes
fake_path=W/'mock-bundle/Frameworks/EfootxiUcl.dylib';fake_path.parent.mkdir(parents=True,exist_ok=True);fake_path.write_bytes(b'')
class Function:
    def __call__(self):opened.append(True);return 1
opened=[];original_cdll=ctypes.CDLL;ctypes.CDLL=lambda path:SimpleNamespace(efootxi_ucl_present_v1=Function())
sys.modules['efootxi_ios']=SimpleNamespace(_bundle=W/'mock-bundle/efootxi')
try:
 r=entry.route(logic,'CMD_GET_EVENT_COMPE_GROUP_STAGE_DRAW',dict(event_compe_id=entry.PARENT));assert len(r['team_data_lists'])==36 and opened==[True]
 r=entry.route(logic,'CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST',dict(event_compe_id=entry.PARENT));assert r['result']=='NOERR' and opened==[True,True]
finally:
 ctypes.CDLL=original_cdll;sys.modules.pop('efootxi_ios',None);fake_path.unlink()
(W/'NativeUclPreview.json').write_text(json.dumps(models,ensure_ascii=False,indent=2),encoding='utf8')
report=dict(native_model_five_tabs=True,league_rows=36,own_fixtures=15,all_fixtures=189,native_open_event_hook=True,prize_exactly_once=True,unknown_title_rejected=True,fixed_resource_policy_preserved=True,currency_cap_respected=True,native_compiled=False,simulator_rendered=False,iphone_gameplay_verified=False,trophy_cutscene_integrated=False)
(W/'test-result.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));c.close()
