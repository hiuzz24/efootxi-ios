import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
REPO=Path('D:/PES2027/pes2027-mod')
sys.path.insert(0,str(REPO/'ios/efootxi'))
from efootxi_resources import download

def main():
    inventory=json.loads((ROOT/'analysis/apk-inventory.json').read_text(encoding='utf-8'))
    output=ROOT/'china';output.mkdir(exist_ok=True)
    base=output/'base.zip';summary=output/'installer.json'
    if not summary.exists():
        records=[]
        with zipfile.ZipFile(inventory['apk']) as source,zipfile.ZipFile(base,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as dest:
            files=[e for e in source.infolist() if e.filename.startswith('assets/') and e.filename.count('/')==1 and Path(e.filename).suffix in ('.pak','.utoc','.ucas','.cpk')]
            for e in files:
                h=hashlib.sha256();count=0
                with source.open(e) as src,dest.open(e.filename,'w',force_zip64=True) as out:
                    while chunk:=src.read(4*1024*1024):out.write(chunk);h.update(chunk);count+=len(chunk)
                records.append(dict(path=e.filename,bytes=count,sha256=h.hexdigest()))
                print('APK base',Path(e.filename).name,count,flush=True)
        config=json.loads((ROOT/'source/resource-bootstrap/config.json').read_text())
        remote=json.loads((ROOT/'source/resource-bootstrap/manifest.json').read_text())
        with base.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
        summary.write_text(json.dumps(dict(base_url=config['baseUrl'],base=dict(sha256=sha,entries=records),remote=remote,
            apk_sha256=inventory['sha256'],platform_compatibility='unverified Android cooked assets; iOS aliases are not conversion'),indent=2),encoding='utf-8')
    installer=json.loads(summary.read_text())
    def emit(kind,**value):print(kind,json.dumps(value),flush=True)
    cache=ROOT/'china-downloads';cache.mkdir(exist_ok=True)
    for item in installer['remote']['files']:
        download(installer['base_url']+item['name'],cache/item['name'],item['sha256'],item['bytes'],emit)
    print('China APK base and both remote archives SHA-256 verified',flush=True)

if __name__=='__main__':main()
