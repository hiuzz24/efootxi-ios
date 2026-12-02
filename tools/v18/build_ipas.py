"""Build separate V18 IPAs from the current V17 IPAs after staged checks pass."""
import copy, hashlib, json, os, plistlib, shutil, sys, time, zipfile
from pathlib import Path
EF=Path(r'D:\Efootxi2027-iOS');ON=Path(r'D:\Efootxi2027-Online')
WORK=EF/'review/v18-port-20261028';PREP=WORK/'prepared'
APP='Payload/PESmobile.app/';BUNDLE=APP+'efootxi/'
JOBS=[('Offline-Goc',EF/'out/Efootxi-China-V17-Goc.ipa',EF/'out/Efootxi-China-V18-Goc.ipa',False),
      ('Offline-Buff',EF/'out/Efootxi-China-V17-Buff.ipa',EF/'out/Efootxi-China-V18-Buff.ipa',True),
      ('Online-Buff',ON/'out/Efootxi-Online-PRIVATE-V17-Buff.ipa',ON/'out/Efootxi-Online-PRIVATE-V18-Buff.ipa',True)]

def sha(data):return hashlib.sha256(data).hexdigest()
def filehash(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def stat(path):
    s=path.stat();return {'bytes':s.st_size,'mtime_ns':s.st_mtime_ns}

def common():
    tests=json.loads((WORK/'new-card-test-results.json').read_bytes())
    assert tests['passed'] and len(tests['results'])==18
    assert json.loads((WORK/'migration-test-results.json').read_bytes())['passed']
    for n,h in tests['prepared_sha256'].items():assert filehash(PREP/n)==h,'Prepared file changed after tests: '+n
    files={BUNDLE+n:(PREP/n).read_bytes() for n in ['legend_cards.json','player_names_latin.json.gz']}
    for n in ['efootxi_livedata.py','efootxi_catalogue.py']:
        for sub in ['','bridge/']:files[BUNDLE+sub+n]=(PREP/n).read_bytes()
    for p in (PREP/'livedata').iterdir():
        if p.is_file():files[BUNDLE+'livedata/'+p.name]=p.read_bytes()
    marker=json.loads((WORK/'preparation-summary.json').read_bytes())
    marker.update(release='V18',source_release='20261027-V18-unified',revision=2026102801,
        device_tested=False,ballon_dor='No new award ceremony/skill verified in V18; retained existing behavior')
    files[BUNDLE+'v18-port.json']=json.dumps(marker,ensure_ascii=False,indent=1).encode()
    return files

def build(label,source,out,buffed,files):
    before_stat=stat(source)
    assert not out.exists(),'Output already exists: '+str(out)
    files=dict(files)
    if buffed:files[BUNDLE+'legend_cards_buffed.json']=(PREP/'legend_cards_buffed.json').read_bytes()
    with zipfile.ZipFile(source) as z:
        infos={i.filename:i for i in z.infolist()}
        assert len(infos)==len(z.infolist()),'Duplicate names in V17 input'
        assert sha(z.read(BUNDLE+'legend_cards.json'))==filehash(WORK/'before/mod/ios/efootxi/legend_cards.json')
        assert sha(z.read(BUNDLE+'livedata/dt870_mobile_ios.cpk'))==filehash(WORK/'before/ef/livedata-extra/dt870_mobile_ios.cpk')
        identity=plistlib.loads(z.read(APP+'Info.plist'))
        display=str(identity.get('CFBundleDisplayName') or identity.get('CFBundleName') or 'eFootXI')
        identity['CFBundleDisplayName']=display.replace(' V17',' V18') if ' V17' in display else display+' V18'
        files[APP+'Info.plist']=plistlib.dumps(identity,fmt=plistlib.FMT_BINARY,sort_keys=False)
        original_identity={k:identity.get(k) for k in ['CFBundleIdentifier','CFBundleExecutable','CFBundleVersion','CFBundleShortVersionString']}
        expected={n:b for n,b in files.items() if n not in infos or sha(z.read(n))!=sha(b)}
        old_crc={n:(i.CRC,i.file_size) for n,i in infos.items()}
        # Retain executable, dylib, private online config and every existing feature.
        executable_sha=sha(z.read(APP+'PESmobile'))
        dylib_sha=sha(z.read(APP+'Frameworks/ZiruOffline.dylib'))
        assert (BUNDLE+'legend_cards_buffed.json' in infos)==buffed
    temporary=out.with_suffix('.ipa.building')
    print(label+': copying '+source.name,flush=True)
    shutil.copyfile(source,temporary)
    with zipfile.ZipFile(temporary,'a') as z:
        reference=z.getinfo(BUNDLE+'legend_cards.json')
        for n,b in expected.items():
            old=z.NameToInfo.get(n)
            if old:
                z.filelist.remove(old);del z.NameToInfo[n]
            info=copy.copy(old or reference);info.filename=n
            info.date_time=time.localtime()[:6];info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,b,compresslevel=6)
    print(label+': validating CRC and patched files',flush=True)
    with zipfile.ZipFile(temporary) as z:
        names=z.namelist();assert len(names)==len(set(names))
        assert set(names)==set(infos)|set(expected)
        for n in names:
            if n not in expected:
                i=z.getinfo(n);assert (i.CRC,i.file_size)==old_crc[n],n
        for n,b in files.items():assert sha(z.read(n))==sha(b),n
        assert z.testzip() is None,'CRC error'
        assert sha(z.read(APP+'PESmobile'))==executable_sha
        assert sha(z.read(APP+'Frameworks/ZiruOffline.dylib'))==dylib_sha
        assert (BUNDLE+'legend_cards_buffed.json' in names)==buffed
        final_identity=plistlib.loads(z.read(APP+'Info.plist'))
        assert all(final_identity.get(k)==v for k,v in original_identity.items())
        manifest=json.loads(z.read(BUNDLE+'livedata/native-manifest.json'))
        for record in manifest:
            data=z.read(BUNDLE+'livedata/'+record['name'])
            assert len(data)==record['size'] and sha(data)==record['sha256'],record['name']
        for n in [APP+'PESmobile',APP+'Frameworks/ZiruOffline.dylib']:
            assert z.getinfo(n).external_attr>>16&0o111,n+' is not executable'
        legends=json.loads(z.read(BUNDLE+'legend_cards.json'));assert len(legends)==106
    assert stat(source)==before_stat,'V17 input changed during build'
    os.replace(temporary,out)
    digest=filehash(out)
    out.with_suffix('.ipa.sha256').write_text(digest+'  '+out.name+'\n',encoding='ascii')
    result=dict(variant=label,path=str(out),bytes=out.stat().st_size,sha256=digest,source=str(source),
        source_stat_unchanged=True,changed_files=sorted(expected),crc_passed=True,
        native_files_verified=len(manifest),legends=106,executable_sha256=executable_sha,dylib_sha256=dylib_sha,
        bundle_id=original_identity['CFBundleIdentifier'],display_name=final_identity['CFBundleDisplayName'])
    (WORK/(label.lower()+'-build.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(label+': DONE '+str(out)+' sha256 '+digest,flush=True)
    return result

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    files=common();results=[]
    for job in JOBS:results.append(build(*job,files))
    (WORK/'ipa-build-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
