import sys,json,zipfile,hashlib,runpy,argparse,struct
from pathlib import Path
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf8');W=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--artifact',required=True,type=Path);args=ap.parse_args();artifact=args.artifact.resolve()
lib=artifact/'EfootxiUcl.dylib';proof=artifact/'native-build.json'
if not lib.is_file() or not proof.is_file():raise SystemExit('Missing compiled sidecar or native-build.json; no IPA written.')
build=json.loads(proof.read_text());data=lib.read_bytes();sha=lambda b:hashlib.sha256(b).hexdigest()
assert data[:4]==bytes.fromhex('cffaedfe') and b'efootxi_ucl_present_v1' in data
assert struct.unpack_from('<I',data,4)[0]==0x100000c and struct.unpack_from('<I',data,12)[0]==6
screens=list((artifact/'screenshots').glob('*.png'));assert len(screens)>=10 and all(p.read_bytes()[:8]==b'\x89PNG\r\n\x1a\n' for p in screens)
assert sha(data)==build['sha256'] and build.get('compiled') is True and build.get('native_preview_screenshots',0)>=10
BASE=Path(r'D:\ipa\Efootxi-x36-V20_3_2-UCL-EVENT-ENTRY-REPORT-TEST_REQUIRES_RESIGN.ipa');OUT=Path(r'D:\ipa\Efootxi-x36-V20_4_0-UCL-NATIVE-UI-REWARDS-TEST_REQUIRES_RESIGN.ipa');assert not OUT.exists()
P='Payload/PESmobile.app/efootxi/';G=P+'gateway-release/';native='Payload/PESmobile.app/Frameworks/EfootxiUcl.dylib'
h=runpy.run_path(r'D:\codex_document\_temp\efootxi-ios-src-review-20261209\tools\x37\build_x36.py')
with zipfile.ZipFile(BASE) as old:
 host=json.loads((W/'original-native-bridge.json').read_text());assert h['sha_member'](old,'Payload/PESmobile.app/Frameworks/ZiruOffline.dylib')==host['sha256']
 changes={native:data,G+'efx-bundle-release.txt':b'efootxi-x36+v20.4.0-ucl-native-ui-prizes-test-20261211\n'}
 for name in ('ucl36_ui.py','ucl36_entry.py'):changes[G+'work/tools/'+name]=(W/'python'/name).read_bytes()
 for name in ('efootxi_ios.py','efootxi_panel_ios.py'):
  raw=(W/'python'/name).read_bytes();changes[P+name]=raw;changes[P+'bridge/'+name]=raw
 manifest=json.loads(old.read(G+'release-manifest.json'))
 for name,raw in changes.items():
  if name.endswith('.py'):compile(raw,name,'exec')
  if not name.startswith(G):continue
  relative=name[len(G):];row=next((x for x in manifest['files'] if x['path']==relative),None)
  if row is None:row=dict(path=relative);manifest['files'].append(row)
  row.update(bytes=len(raw),sha256=sha(raw))
 manifest['modules']=sum(r['path'].endswith('.py') for r in manifest['files']);changes[G+'release-manifest.json']=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
 tmp=OUT.with_suffix('.ipa.building');assert not tmp.exists()
 with BASE.open('rb') as stream,zipfile.ZipFile(tmp,'x',allowZip64=True) as new:
  for i in old.infolist():
   if i.filename in changes:h['add_file'](new,i.filename,changes[i.filename],i)
   else:h['raw_copy'](stream,i,new)
  for name,raw in changes.items():
   if name not in old.namelist():h['add_file'](new,name,raw,old.getinfo('Payload/PESmobile.app/Frameworks/ZiruOffline.dylib') if name==native else None)
 with zipfile.ZipFile(tmp) as new:
  assert new.testzip() is None and len(new.namelist())==len(set(new.namelist()))
  for name,raw in changes.items():assert new.read(name)==raw
  for r in manifest['files']:
   raw=new.read(G+r['path']);assert sha(raw)==r['sha256'] and len(raw)==r['bytes']
  keep=['Payload/PESmobile.app/PESmobile','Payload/PESmobile.app/Frameworks/ZiruOffline.dylib',P+'panel/index.html',P+'panel/efxr2.html',G+'work/tools/my_league.py',G+'work/tools/ai_division.py',G+'work/tools/player_operations.py',G+'outputs/efootball/local-club.sqlite3']
  preserved={name:h['sha_member'](new,name) for name in keep};assert all(h['sha_member'](old,name)==digest for name,digest in preserved.items())
 tmp.replace(OUT)
report=dict(output=str(OUT),sha256=h['sha_file'](OUT),bytes=OUT.stat().st_size,preserved=preserved,native_build=build,iphone_gameplay_verified=False,trophy_cutscene_integrated=False)
(W/'build-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
