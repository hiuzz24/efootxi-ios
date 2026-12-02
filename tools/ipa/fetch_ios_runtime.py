import concurrent.futures, hashlib, json, tarfile, urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
URL='https://github.com/beeware/Python-Apple-support/releases/download/3.12-b11/Python-3.12-iOS-support.b11.tar.gz'
EXPECTED='795d2904fbd36e3c49eccbf456bf09fdc569248395c023220704c2cf8be8b7cd'
def main():
    vendor=ROOT/'vendor';vendor.mkdir(exist_ok=True)
    archive=vendor/'Python-3.12-iOS-support.b11.tar.gz'
    if not archive.exists():urllib.request.urlretrieve(URL,archive)
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==EXPECTED
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            if member.isfile() and (member.name.startswith('Python.xcframework/ios-arm64/') or member.name.startswith('Python.xcframework/lib/') or member.name.startswith('Python.xcframework/build/')):
                dest=vendor/'python312'/member.name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(tar.extractfile(member).read())
    print('Python iOS runtime verified and extracted',flush=True)
    template=ROOT/'source/gateway-release/work/templates/CMD_LOGIN_LIVEDATA.json'
    manifest=json.loads(template.read_text(encoding='utf-8'))
    jobs=[]
    for item in manifest['livedata_list']:
        name=item['name'].replace('_mobile_and.','_mobile_ios.')
        jobs.append((name,item['url'].replace('_mobile_and.','_mobile_ios.')))
    out=ROOT/'ios-livedata';out.mkdir(exist_ok=True)
    def fetch(job):
        name,url=job;p=out/name
        if not p.exists():urllib.request.urlretrieve(url,p)
        data=p.read_bytes()
        if name.endswith('.utoc') and data[:16]!=b'-==--==--==--==-':raise ValueError('not an IoStore index: '+name)
        if name.endswith('.cpk') and data[:4]!=b'CPK ':raise ValueError('not a CPK: '+name)
        result={'name':name,'source_url':url,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        print(name,len(data),flush=True)
        return result
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        records=list(pool.map(fetch,jobs))
    (out/'native-manifest.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    print('Saved',len(records),'native iOS livedata files',flush=True)

if __name__=='__main__':main()
