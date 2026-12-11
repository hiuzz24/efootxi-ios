import sys,json,zipfile,hashlib,runpy
from pathlib import Path
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf8');W=Path(__file__).resolve().parent
BASE=Path(r'D:\ipa\Efootxi-x36-V20_4_0-UCL-NATIVE-UI-REWARDS-TEST_REQUIRES_RESIGN.ipa')
OUT=Path(r'D:\ipa\Efootxi-x36-V20_4_1-UCL-SINGLE-EVENT-CRASH-FIX_REQUIRES_RESIGN.ipa')
h=runpy.run_path(r'D:\codex_document\_temp\efootxi-ios-src-review-20261209\tools\x37\build_x36.py')
assert h['sha_file'](BASE)=='02066e872057e36b0f647d660d68480735095002b909dd634af27491a58af854'
assert not OUT.exists();G='Payload/PESmobile.app/efootxi/gateway-release/';changes={G+'efx-bundle-release.txt':b'efootxi-x36+v20.4.1-ucl-single-event-crash-fix-20261211\n'}
for n in ('ucl36.py','ucl36_entry.py'):
 b=(W/'python'/n).read_bytes();compile(b,n,'exec');changes[G+'work/tools/'+n]=b
sha=lambda b:hashlib.sha256(b).hexdigest()
with zipfile.ZipFile(BASE) as old:
 manifest=json.loads(old.read(G+'release-manifest.json'))
 for name,raw in changes.items():
  relative=name[len(G):];row=next(x for x in manifest['files'] if x['path']==relative);row.update(bytes=len(raw),sha256=sha(raw))
 changes[G+'release-manifest.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
 tmp=OUT.with_suffix('.ipa.building');assert not tmp.exists()
 with BASE.open('rb') as stream,zipfile.ZipFile(tmp,'x',allowZip64=True) as new:
  for i in old.infolist():
   if i.filename in changes:h['add_file'](new,i.filename,changes[i.filename],i)
   else:h['raw_copy'](stream,i,new)
 with zipfile.ZipFile(tmp) as new:
  assert new.testzip() is None and new.namelist()==old.namelist()
  for n,b in changes.items():assert new.read(n)==b
  for r in manifest['files']:
   b=new.read(G+r['path']);assert sha(b)==r['sha256'] and len(b)==r['bytes']
  keep=['Payload/PESmobile.app/PESmobile','Payload/PESmobile.app/Frameworks/ZiruOffline.dylib','Payload/PESmobile.app/Frameworks/EfootxiUcl.dylib','Payload/PESmobile.app/efootxi/panel/index.html','Payload/PESmobile.app/efootxi/panel/efxr2.html',G+'work/tools/my_league.py',G+'work/tools/ai_division.py',G+'work/tools/player_operations.py',G+'outputs/efootball/local-club.sqlite3']
  preserved={n:h['sha_member'](new,n) for n in keep};assert all(h['sha_member'](old,n)==v for n,v in preserved.items())
 tmp.replace(OUT)
report=dict(output=str(OUT),sha256=h['sha_file'](OUT),bytes=OUT.stat().st_size,preserved=preserved,single_event=True,automatic_stage_transition=True,service_test=json.loads((W/'service-retest.json').read_text()),regression=json.loads((W/'regression-result.json').read_text()),iphone_crash_fix_verified=False)
(W/'build-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
