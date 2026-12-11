"""Bound every Simulator operation; screenshots are real UIKit renders."""
import json,pathlib,subprocess,time
ROOT=pathlib.Path('build');SHOTS=ROOT/'screenshots';SHOTS.mkdir(parents=True,exist_ok=True)
def run(*args,timeout=60,capture=False,check=True):
    print('+',' '.join(args),flush=True)
    return subprocess.run(args,timeout=timeout,check=check,text=True,stdout=subprocess.PIPE if capture else None)
rows=json.loads(run('xcrun','simctl','list','devices','available','--json',capture=True,timeout=240).stdout)['devices']
for kind in ('iPhone','iPad'):
    choices=[d for runtime,ds in rows.items() if 'iOS' in runtime for d in ds if d.get('isAvailable') and kind in d['name']]
    if not choices:raise RuntimeError('Missing Simulator: '+kind)
    device=choices[0]['udid']
    try:
        run('xcrun','simctl','boot',device,check=False,timeout=180)
        run('xcrun','simctl','bootstatus',device,'-b',timeout=240)
        run('xcrun','simctl','install',device,'build/NativeUclPreview.app',timeout=90)
        for theme in ('light','dark'):
            run('xcrun','simctl','ui',device,'appearance',theme)
            scenarios=[(str(i),i,False,False) for i in range(5)]+[('empty',0,True,False),('picker',0,True,True)]
            for tag,tab,empty,picker in scenarios:
                run('xcrun','simctl','launch','--terminate-running-process',device,'dev.hiuzz.uclpreview','-UclPreviewTab',str(tab),'-UclPreviewEmpty','YES' if empty else 'NO','-UclPreviewPicker','YES' if picker else 'NO',timeout=90)
                time.sleep(4)
                run('xcrun','simctl','io',device,'screenshot',str(SHOTS/f'{kind}-{theme}-{tag}.png'),timeout=45)
    finally:run('xcrun','simctl','shutdown',device,timeout=30,check=False)
