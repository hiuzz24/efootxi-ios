"""Build the PRIVATE online IPA "PES - No Public" from the offline Efootxi IPA. Never publish the result.

    python tools\\build_online_ipa.py

Reads (never modifies):  D:\\Efootxi2027-iOS\\out\\Efootxi-China-Buffed-LiveUpdate-Fix.ipa
                         dylib\\ZiruOffline.dylib                          (Gemini's PES_NO_PUBLIC build)
                         private\\client.json                               (from the server: /etc/pes-no-public/client.json)
                         client\\efootxi_online.py
Writes:                  out\\Efootxi-Online-PRIVATE-LiveUpdate-Fix.ipa
Changes vs offline: app name "PES - No Public", own bundle id, online dylib, efootxi/online.json,
efootxi/bridge/efootxi_online.py and a 4-line hook in efootxi_ios.py. Everything else is byte-identical.
"""
import hashlib, json, plistlib, shutil, sys, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(sys.argv[1] if len(sys.argv) > 1 else r"D:\Efootxi2027-iOS\out\Efootxi-China-Buffed-LiveUpdate-Fix.ipa")
OUT = ROOT / "out" / "Efootxi-Online-PRIVATE-LiveUpdate-Fix.ipa"
APP = "Payload/PESmobile.app/"
NAME = "PES - No Public"
BUNDLE_ID = "jp.konami.pesactionmobile.zero"
MACHO = (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")
HOOK_AT = '    event("python.jsonl", event="ready", status=status, save=str(target))\n'
HOOK = '''    try:  # PES - No Public (private build only)
        import efootxi_online
        efootxi_online.install(sys.modules[__name__], _bundle, Path(support))
    except Exception as error:
        event('python.jsonl', event='online_install_error', error=repr(error))
'''


def need(path):
    if not path.is_file():
        sys.exit("Thieu file: %s" % path)
    return path


def main():
    need(SOURCE)
    # Reject the older source that reintroduces the failing Live Update cache.
    with zipfile.ZipFile(SOURCE) as source:
        for sub in ('', 'bridge/'):
            if APP + 'efootxi/' + sub + 'efootxi_livedata.py' not in source.namelist():
                sys.exit('IPA nguon chua co ban sua Live Update. Dung IPA Buffed-LiveUpdate-Fix.')
        source_entries = {e.filename: (e.CRC, e.file_size) for e in source.infolist()}
    dylib = need(ROOT / "dylib" / "ZiruOffline.dylib").read_bytes()
    if b"Zero??" not in dylib or b"Made by iOSVN" in dylib or b"stun.service.konami.net" not in dylib:
        sys.exit("dylib\\ZiruOffline.dylib khong phai ban PES_NO_PUBLIC (phai co Zero??, khong co Made by iOSVN).")
    client = json.loads(need(ROOT / "private" / "client.json").read_text(encoding="utf-8-sig"))
    for k in ("server", "token", "cert_sha256", "stun_host"):
        if not client.get(k):
            sys.exit("private\\client.json thieu '%s' (lay lai tu /etc/pes-no-public/client.json)" % k)
    client["enabled"] = True
    online_py = need(ROOT / "client" / "efootxi_online.py").read_bytes()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    temp = OUT.with_suffix(".ipa.building")
    print("Chep IPA offline (%.0f MB)..." % (SOURCE.stat().st_size / 1e6), flush=True)
    shutil.copyfile(SOURCE, temp)
    z = zipfile.ZipFile(temp, "a", compression=zipfile.ZIP_DEFLATED)
    info = plistlib.loads(z.read(APP + "Info.plist"))
    old_id = info.get("CFBundleIdentifier")
    info.update(CFBundleIdentifier=BUNDLE_ID, CFBundleDisplayName=NAME, CFBundleName=NAME)
    files = {
        APP + "Info.plist": plistlib.dumps(info, fmt=plistlib.FMT_BINARY),
        APP + "Frameworks/ZiruOffline.dylib": dylib,
        APP + "efootxi/online.json": json.dumps(client, indent=1).encode(),
        APP + "efootxi/bridge/efootxi_online.py": online_py,
    }
    for arc in (APP + "efootxi/efootxi_ios.py", APP + "efootxi/bridge/efootxi_ios.py"):
        text = z.read(arc).decode("utf-8")
        if text.count(HOOK_AT) != 1:
            sys.exit("Khong tim thay cho gan hook trong %s" % arc)
        files[arc] = text.replace(HOOK_AT, HOOK + HOOK_AT).replace("iOSVN", "Zero??").encode("utf-8")
    ref = z.getinfo(APP + "efootxi/efootxi_ios.py")
    for arc, data in files.items():
        old = z.NameToInfo.get(arc)
        if old:
            z.filelist.remove(old); del z.NameToInfo[arc]
        zi = zipfile.ZipInfo(arc, time.localtime()[:6])
        base = old or ref
        zi.external_attr, zi.create_system = base.external_attr, base.create_system
        if arc.endswith(".dylib"):
            zi.external_attr, zi.create_system = 0o100755 << 16, 3
        zi.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(zi, data, compresslevel=6)
        print("  %-60s %s" % (arc[len(APP):], "thay" if old else "moi"))
    # The offline IPA was zipped on Windows (no Unix modes). Give every Mach-O file in the app the 0755 exec bit;
    # modes live only in the central directory, which zipfile rewrites on close, so no file data is copied.
    fixed = 0
    for i in z.infolist():
        if i.filename.startswith(APP) and not i.is_dir() and i.filename not in files:
            with z.open(i) as fh:
                magic = fh.read(4)
            if magic in MACHO and (i.external_attr >> 16 & 0o111 == 0 or i.create_system != 3):
                i.external_attr, i.create_system = 0o100755 << 16, 3
                fixed += 1
    print("  quyen chay 0755 cho %d file Mach-O (PESmobile, framework)" % fixed)
    z.close()

    # verify
    z = zipfile.ZipFile(temp)
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)), "trung ten file"
    for arc, data in files.items():
        assert hashlib.sha256(z.read(arc)).digest() == hashlib.sha256(data).digest(), arc
    for arc, identity in source_entries.items():
        if arc not in files:
            entry = z.getinfo(arc)
            assert (entry.CRC, entry.file_size) == identity, 'du lieu nguon bi thay: ' + arc
    live_root = APP + 'efootxi/livedata/'
    live_records = json.loads(z.read(live_root + 'native-manifest.json'))
    for record in live_records:
        data = z.read(live_root + record['name'])
        assert len(data) == record['size'] and hashlib.sha256(data).hexdigest() == record['sha256'], record['name']
    print('  Live Update: %d file dung SHA-256; buff chi so giu nguyen' % len(live_records), flush=True)
    print('  Dang kiem tra CRC toan bo IPA...', flush=True)
    assert z.testzip() is None, 'IPA co file loi CRC'
    pm = z.getinfo(APP + "PESmobile")
    assert pm.external_attr >> 16 & 0o111, "PESmobile mat quyen chay"
    plist = plistlib.loads(z.read(APP + "Info.plist"))
    assert plist["CFBundleIdentifier"] == BUNDLE_ID and plist["CFBundleDisplayName"] == NAME
    leftovers = []
    for i in z.infolist():
        if i.file_size < 4 << 20 and i.filename.endswith((".py", ".json", ".plist", ".strings", ".txt", ".html")):
            if b"iOSVN" in z.read(i):
                leftovers.append(i.filename[len(APP):])
    z.close()
    temp.replace(OUT)
    print("Bundle id: %s -> %s, ten: %s" % (old_id, BUNDLE_ID, NAME))
    if leftovers:
        print("Con chu 'iOSVN' trong (gui danh sach nay cho Claude):", *leftovers, sep="\n  ")
    print("XONG: %s (%.0f MB). File nay CHI de cai cho ban be, khong dang len dau." % (OUT, OUT.stat().st_size / 1e6))


if __name__ == "__main__":
    main()
