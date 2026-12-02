import hashlib, io, json, zipfile
from pathlib import Path

APK=Path('D:/Telegram/[Ver không cài assetpacks] Efootxi 2027 Offline Full Epic - Bigtime by efootxi/efootxi_Offlinev3CH_VH.apk')
ROOT=Path(__file__).resolve().parents[1]
def main():
    report={'apk':str(APK),'size':APK.stat().st_size}
    h=hashlib.sha256()
    with APK.open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    report['sha256']=h.hexdigest()
    with zipfile.ZipFile(APK) as z:
        report['entries']=[{'name':e.filename,'size':e.file_size,'compressed':e.compress_size,'crc':e.CRC} for e in z.infolist()]
        prefixes=('assets/gateway-release/','assets/resource-bootstrap/')
        files=[]
        for name in z.namelist():
            if not name.startswith(prefixes) or name.endswith('/'):
                continue
            rel=Path(name).relative_to('assets')
            if '..' in rel.parts:raise ValueError(name)
            dest=ROOT/'source'/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            data=z.read(name);dest.write_bytes(data)
            files.append({'path':str(rel),'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
        app=zipfile.ZipFile(io.BytesIO(z.read('assets/chaquopy/app.imy')))
        for name in app.namelist():
            if name.endswith('/') or '..' in Path(name).parts:continue
            dest=ROOT/'analysis/chaquopy-app'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(app.read(name))
        (ROOT/'analysis/AndroidManifest.axml').write_bytes(z.read('AndroidManifest.xml'))
        report['extracted']=files
    (ROOT/'analysis').mkdir(parents=True,exist_ok=True)
    (ROOT/'analysis/apk-inventory.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    release=json.loads((ROOT/'source/gateway-release/release-manifest.json').read_text(encoding='utf-8'))
    failures=[]
    for entry in release['files']:
        data=(ROOT/'source/gateway-release'/entry['path']).read_bytes()
        if len(data)!=entry['bytes'] or hashlib.sha256(data).hexdigest()!=entry['sha256']:failures.append(entry['path'])
    print(json.dumps({'apk_sha256':report['sha256'],'extracted_files':len(files),'release_files':len(release['files']),'release_hash_failures':failures},indent=2))

if __name__=='__main__':main()
