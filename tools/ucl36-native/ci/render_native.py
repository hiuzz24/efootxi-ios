"""Bound every Simulator operation; screenshots are real UIKit renders."""
import json,pathlib,subprocess,time
ROOT=pathlib.Path('build');SHOTS=ROOT/'screenshots';SHOTS.mkdir(parents=True,exist_ok=True)
def run(*args,timeout=60,capture=False,check=True):
    print('+',' '.join(args),flush=True)
    return subprocess.run(args,timeout=timeout,check=check,text=True,stdout=subprocess.PIPE if capture else None)
rows=json.loads(run('xcrun','simctl','list','devices','available','--json',capture=True,timeout=360).stdout)['devices']
for kind in ('iPhone',):
    choices=[d for runtime,ds in rows.items() if 'iOS' in runtime for d in ds if d.get('isAvailable') and kind in d['name']]
    if not choices:raise RuntimeError('Missing Simulator: '+kind)
    device=choices[0]['udid']
    try:
        run('xcrun','simctl','boot',device,check=False,timeout=180)
        run('xcrun','simctl','bootstatus',device,'-b',timeout=360)
        run('xcrun','simctl','install',device,'build/NativeUclPreview.app',timeout=90)
        for theme in ('dark',):
            run('xcrun','simctl','ui',device,'appearance',theme)
            scenarios=[(str(i),i,False,False) for i in [5,0,1,2,3,4]]
            for tag,tab,empty,picker in scenarios:
                run('xcrun','simctl','launch','--terminate-running-process',device,'dev.hiuzz.uclpreview','-UclPreviewTab',str(tab),'-UclPreviewEmpty','YES' if empty else 'NO','-UclPreviewPicker','YES' if picker else 'NO',timeout=90)
                if tab==5:
                    folder=pathlib.Path(run('xcrun','simctl','get_app_container',device,'dev.hiuzz.uclpreview','data',capture=True).stdout.strip())
                    for _ in range(35):
                        time.sleep(1)
                        if (folder/'Documents/cup.png').is_file():break
                    else:
                        run('xcrun','simctl','spawn',device,'log','show','--last','1m','--predicate','process == "NativeUclPreview" AND (messageType == error OR messageType == fault)',check=False)
                        raise RuntimeError('Missing trophy replay evidence')
                    (SHOTS/'iPhone-dark-5.png').write_bytes((folder/'Documents/cup.png').read_bytes())
                    continue
                time.sleep(5)
                run('xcrun','simctl','io',device,'screenshot',str(SHOTS/f'{kind}-{theme}-{tag}.png'),timeout=45)
    finally:run('xcrun','simctl','shutdown',device,timeout=30,check=False)

