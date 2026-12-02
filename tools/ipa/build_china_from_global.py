"""Reuse the completed global archive; only mode metadata and China data differ."""
import hashlib
import json
from pathlib import Path
import plistlib
import zipfile

ROOT=Path(__file__).resolve().parents[1]
APP='Payload/PESmobile.app/'

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

source=ROOT/'out/Efootxi-Global-Offline-Test.ipa'
out=ROOT/'out/Efootxi-China-Data-Test.ipa'
if out.exists():raise FileExistsError(out)
report=json.loads(source.with_suffix('.json').read_text())
assert report['zip_crc_verified'] and sha(source)==report['sha256']
with zipfile.ZipFile(source) as original,zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as result:
    for i,e in enumerate(original.infolist()):
        data=original.read(e.filename)
        if e.filename==APP+'Info.plist':
            info=plistlib.loads(data);info.update(CFBundleDisplayName='Efootxi China Test',EfootxiDataMode='china-data')
            data=plistlib.dumps(info,fmt=plistlib.FMT_BINARY)
        if e.filename==APP+'efootxi/build-receipt.json':
            receipt=json.loads(data)
            receipt.update(mode='china-data',log_folder='Documents/Efootxi-China-logs',data_folder='Documents/Efootxi-China-Data',
                data_setup='Download pinned China archives on first launch',base_global_ipa_sha256=report['sha256'])
            data=json.dumps(receipt,indent=2).encode()
        result.writestr(e,data)
        if i%2000==0:print('Repacked',i,'entries',flush=True)
    for name in ('base.zip','installer.json'):
        result.write(ROOT/'china'/name,APP+'efootxi/china/'+name,compress_type=zipfile.ZIP_STORED if name.endswith('.zip') else zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(out) as result,zipfile.ZipFile(source) as original:
    assert result.testzip() is None
    assert len(result.namelist())==len(set(result.namelist()))
    for e in original.infolist():
        if e.filename not in (APP+'Info.plist',APP+'efootxi/build-receipt.json'):
            # CRC + expanded size check is supplemented by exact comparison of native code and all resources.
            r=result.getinfo(e.filename)
            assert r.CRC==e.CRC and r.file_size==e.file_size
            if e.filename.endswith(('.pak','.utoc','.ucas','.cpk','.dylib','/PESmobile')):
                assert result.read(e.filename)==original.read(e.filename)
    with result.open(APP+'efootxi/china/base.zip') as stream:
        embedded_sha=hashlib.file_digest(stream,'sha256').hexdigest()
    installer=json.loads(result.read(APP+'efootxi/china/installer.json'))
    assert embedded_sha==installer['base']['sha256']
report.update(receipt)
report.update(output=str(out),bytes=out.stat().st_size,sha256=sha(out),zip_crc_verified=True)
out.with_suffix('.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
out.with_suffix('.sha256').write_text(report['sha256']+'  '+out.name+'\n')
print(json.dumps(report,indent=2),flush=True)
