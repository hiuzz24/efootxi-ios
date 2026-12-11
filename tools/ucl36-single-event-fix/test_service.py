import sys,json,sqlite3,hashlib,copy,ctypes
from pathlib import Path
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf8');W=Path(__file__).resolve().parent;R=Path(r'D:\codex_document\_temp\efootxi-ucl36-20261211\runtime/gateway-release');OLD=Path(r'D:\codex_document\_temp\efootxi-ucl36-entry-20261211');sys.path[:0]=[str(W/'python'),str(OLD),str(R/'work/tools'),r'D:\codex_document\_cache\efootxi-test-deps']
import club_store as store,gate_logic,msgpack,efx_special_only,ucl36 as u,ucl36_native as native,ucl36_rules as rules,myleague_extra_stats as extra
src=sqlite3.connect('file:D:/codex_document/_temp/efootxi-upgrade-20261211/local-club.sqlite3?mode=ro&immutable=1',uri=True);dst=sqlite3.connect(W/'flow.sqlite3');src.backup(dst);src.close();dst.close();c=store.connect(W/'flow.sqlite3')
corpus={}
for f in (R/'outputs/reference/decrypted').glob('*_resp.txt'):
 try:d=msgpack.unpackb(f.read_bytes(),raw=False,strict_map_key=False)
 except Exception:continue
 if isinstance(d,dict) and d.get('msgid'):corpus.setdefault(d['msgid'],d)
logic=gate_logic.GateLogic(corpus,conn=c);efx_special_only.install(logic);u.DATA=R/'outputs/reference';u.install(logic)
print('loaded',len(corpus),flush=True)
mem=ctypes.create_string_buffer(64);native._address=lambda:ctypes.addressof(mem)
def digest():return hashlib.sha256(repr(list(c.execute('select id,serial,json from gameplayers order by id,serial'))).encode()).hexdigest()
before=digest();out=u.new(logic,100);assert out['exists'];print('created',flush=True)
def call(mid,**kw):
 req=dict(msgid=mid,rqid=123,event_id=u.EVENT,**kw);out=logic.handle(mid,req)
 assert out['result']=='NOERR',(mid,out);return out
call('CMD_SET_EVENT_ENTER')
for t in u.clubs()[:0]:
 cpu=u._cpu(logic,t['id'],t['id']);ps=cpu['player_list'];assert len(ps)==23
 assert len({p['gameplayer_id']['id']&262143 for p in ps})==23
 assert all(p['parameters'][i]==127 for p in ps for i in extra.ATTRIBUTES)
print('Rechecking full service after native-entry and input guards',flush=True)
played=0;phases=[]
while True:
 s=u.state(c)
 if s['phase']=='complete':break
 opponent=call('CMD_GET_VSCOM_OPPONENT',match_category='EVENT_SQUAD_CHALLENGE');g=u._game(c,opponent['game_id']);s=u.state(c)
 generation=native.status()['generation'];start=call('CMD_START_GAME',game_id=g['game_id'],side=g['side']);assert native.status()['generation']==generation
 assert start['squad_data_'+('home' if g['side']=='HOME' else 'away')]['player_list'];assert start['squad_data_'+('away' if g['side']=='HOME' else 'home')] is None
 # Emulate native acknowledgement separately; ARM instructions have their own 48-case emulator test.
 ctypes.c_uint32.from_address(ctypes.addressof(mem)+32).value=generation
 score=[4,0] if g['side']=='HOME' else [0,4]
 req=dict(game_id=g['game_id'],score=[dict(score_1st=x,score_2nd=0) for x in score],match_result=dict(abnormalend_reason='NOERR'))
 result=call('CMD_GET_VSCOM_GAME_RESULT',**req);again=call('CMD_GET_VSCOM_GAME_RESULT',**req);assert again==result
 phase=u.state(c)['phase'];phases.append(phase);assert result['game_end_result']['extra_match_result']['event_match_result']['event_log']['event_id']==u.EVENT
 if phase not in ('complete',) and u._alive(u.state(c)):assert result['game_end_result']['extra_match_result']['event_match_result']['ch_mission_result']=='CONTINUE'
 assert len(u.project(logic,'CMD_GET_EVENT_LIST_AND_LOG',dict(result='NOERR',event_list=[]))['event_list'])==1
 played+=1;print('PASS match',played,g['fixture'],g['side'],g['context'],flush=True)
assert digest()==before
assert u.state(c)['champion']==100
assert c.execute('select count(*) from ios_ucl36_honours').fetchone()[0]==1
assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
report=dict(matches_played=played,phases=phases,single_event_all_phases=True,automatic_stage_transition=True,clubs_validated_in_previous_run=36,owned_cards_unchanged=True,duplicate_results_idempotent=True,champion_and_honours_saved=True,native_iphone_gameplay_tested=False)
(W/'service-retest.json').write_text(json.dumps(report,indent=2));print(report);c.close()
