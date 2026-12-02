"""Remove gambling / crypto / sponsor ads from the game (26 Oct). Idempotent; backups in review\\bet365\\backup\\.

What the ads are and where they come from:
  * the 3D ad cubes beside the goals (bet365, crypto.com, FedEx, Mastercard ...) are in-game ads served by the
    Gadsme SDK built into PESmobile. The game turns them on from server flags: CMD_GET_ADVERTISEMENT
    (advertising_user / can_advertise / reward_type_list BILLBOARD), CMD_GET_SERVER_ENV (billboard_country_list,
    advertise_country_list, the ONLINE_AD url) and "is_billboard": "YES" on every event.
  * stadium st030 LED boards carry a bitpanda (crypto broker) board in the stadium pack pc3002.

What this script changes (our code / our build only):
  1. gate_logic.py (source + stage): every reply passes _no_ads(): flags off, country lists empty, ONLINE_AD url dropped.
  2. tools\\dong_ipa_v17.py: the same rules on the bundled reply files (ziru/responses + old_ipa_event_list.json),
     and the bootstrap deletes any cached Gadsme data on the phone at launch.
  3. livedata-extra\\pc9301_mobile_ios.* : the two bitpanda board textures replaced by an eFootball board
     (needs review\\bet365\\px from the stadium pack pulled with lay_san_tu_iphone.bat), added to native-manifest.json.
  4. modkit\\efootxi_modkit.py: texture format names with a lowercase x (PF_ASTC_8x8) are recognised.

  python tools\\go_quang_cao.py              then dong_ipa_v17.bat as usual
  python tools\\go_quang_cao.py --kiem-tra   only report"""
import hashlib, json, shutil, subprocess, sys
from pathlib import Path

EF = Path(__file__).resolve().parents[1]
REV = EF / 'review' / 'bet365'
BACK = REV / 'backup'
CHECK = '--kiem-tra' in sys.argv
TOOLS = [EF / 'source' / 'gateway-release' / 'work' / 'tools',
         EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools']
LX = EF / 'livedata-extra'
MODKIT = EF / 'modkit' / 'efootxi_modkit.py'


def sha(b): return hashlib.sha256(b).hexdigest()


def save(p, data):
    if CHECK:
        print('  se ghi', p); return
    BACK.mkdir(parents=True, exist_ok=True)
    b = BACK / (p.parent.name + '__' + p.name)
    if p.exists() and not b.exists():
        shutil.copy2(p, b)
    p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data, encoding='utf-8')
    print('  ghi', p)


# ------------------------------------------------------------------ 1. gateway
GL_FUNC = '''
# 26 Oct: no gambling / crypto / sponsor ads. The Gadsme ad cubes and billboards are switched on by
# these server flags; every reply leaves the gateway with them off.
_NO_ADS_FLAGS = ('advertising_user', 'can_advertise', 'can_personalize', 'is_billboard')
_NO_ADS_LISTS = ('advertise_country_list', 'billboard_country_list', 'online_ad_file_list', 'ad_file_list')


def _no_ads(mid, resp):
    def walk(o):
        if isinstance(o, dict):
            for k, v in list(o.items()):
                if k in _NO_ADS_FLAGS and isinstance(v, str):
                    o[k] = 'NO'
                elif k in _NO_ADS_LISTS and isinstance(v, list):
                    o[k] = []
                elif isinstance(v, list) and any(isinstance(x, dict) and x.get('type') == 'ONLINE_AD' for x in v):
                    o[k] = [x for x in v if not (isinstance(x, dict) and x.get('type') == 'ONLINE_AD')]
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    if isinstance(resp, dict):
        walk(resp)
        if mid == 'CMD_GET_ADVERTISEMENT' and isinstance(resp.get('reward_type_list'), list):
            resp['reward_type_list'] = []
    return resp


class GateLogic:'''
GL_ANCHOR = '        resp = self.fixup(self._quiet_home(mid, resp))\n'
GL_CALL = '        resp = _no_ads(mid, resp)   # 26 Oct: ads off (betting / crypto boards)\n' + GL_ANCHOR


def patch_gateway():
    for t in TOOLS:
        p = t / 'gate_logic.py'; s = p.read_text(encoding='utf-8')
        if 'def _no_ads(' in s:
            print('  da co', p); continue
        assert s.count('\nclass GateLogic:') == 1 and s.count(GL_ANCHOR) == 1, '%s: khong tim thay cho chen' % p
        s = s.replace('\nclass GateLogic:', GL_FUNC, 1).replace(GL_ANCHOR, GL_CALL, 1)
        compile(s, 'gate_logic.py', 'exec'); save(p, s)


# ------------------------------------------------------------------ 2. build script
DONG_FUNC = r'''
# 26 Oct: no gambling / crypto / sponsor ads (tools/go_quang_cao.py).
NOADS_FILES = ('Payload/PESmobile.app/ziru/responses/get_advertisement.json',
               'Payload/PESmobile.app/ziru/responses/GetServerEnv.json',
               'Payload/PESmobile.app/ziru/responses/CmdGetServerEnv.json',
               'Payload/PESmobile.app/ziru/responses/ZIRU_EVENT_LIST.json',
               APP + 'old_ipa_event_list.json', APP + 'bridge/old_ipa_event_list.json')


def no_ads_json(data):
    try:
        o = json.loads(data.decode('utf-8-sig'))
    except Exception:
        return data
    def walk(x):
        if isinstance(x, dict):
            for k, v in list(x.items()):
                if k in ('advertising_user', 'can_advertise', 'can_personalize', 'is_billboard') and isinstance(v, str):
                    x[k] = 'NO'
                elif k in ('advertise_country_list', 'billboard_country_list', 'online_ad_file_list', 'ad_file_list') and isinstance(v, list):
                    x[k] = []
                elif isinstance(v, list) and any(isinstance(i, dict) and i.get('type') == 'ONLINE_AD' for i in v):
                    x[k] = [i for i in v if not (isinstance(i, dict) and i.get('type') == 'ONLINE_AD')]
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(o)
    if isinstance(o, dict) and o.get('msgid') == 'CMD_GET_ADVERTISEMENT':
        o['reward_type_list'] = []
    new = json.dumps(o, ensure_ascii=False, indent=1).encode('utf-8')
    return data if json.loads(new) == json.loads(data.decode('utf-8-sig')) else new


def no_ads_files(z, files):
    out = {}
    names = set(z.namelist())
    for n in NOADS_FILES:
        data = files.get(n) or (z.read(n) if n in names else None)
        if data is None: continue
        new = no_ads_json(data)
        if new != data: out[n] = new
    return out


NOADS_BOOT_DEF = """
def _efx_no_ads(emit):
    \"\"\"26 Oct: delete cached in-game ads (Gadsme ad cubes with betting / crypto sponsors).\"\"\"
    try:
        home = Path.home(); removed = []
        for base in (home / 'Library', home / 'Documents', home / 'tmp'):
            if not base.is_dir():
                continue
            for top, dirs, names in os.walk(base):
                if top[len(str(base)):].count(os.sep) >= 3:
                    dirs[:] = []
                for d in list(dirs):
                    if 'gadsme' in d.lower():
                        shutil.rmtree(os.path.join(top, d), ignore_errors=True); dirs.remove(d); removed.append(d)
                for n in names:
                    if 'gadsme' in n.lower():
                        try:
                            os.remove(os.path.join(top, n)); removed.append(n)
                        except OSError:
                            pass
        emit('ads_cache_removed', items=removed[:20], count=len(removed))
    except Exception as error:
        emit('ads_cache_error', error=repr(error))


def _stage_stadiums(root, original_documents, emit):
"""
NOADS_BOOT_ANCHOR = "\ndef _stage_stadiums(root, original_documents, emit):\n"
NOADS_CALL_OLD = "            _stage_stadiums(root, original_documents, emit)\n"
NOADS_CALL_NEW = "            _efx_no_ads(emit)\n" + NOADS_CALL_OLD


def ios_bootstrap(z):'''
DONG_BOOT_OLD = "        compile(s, 'efootxi_ios.py', 'exec')\n        out[APP + sub + 'efootxi_ios.py'] = s.encode('utf-8')\n"
DONG_BOOT_NEW = """        if '_efx_no_ads' not in s:
            assert s.count(NOADS_BOOT_ANCHOR) == 1 and s.count(NOADS_CALL_OLD) == 1, 'efootxi_ios.py: khong tim thay cho chen xoa quang cao'
            s = s.replace(NOADS_BOOT_ANCHOR, NOADS_BOOT_DEF, 1).replace(NOADS_CALL_OLD, NOADS_CALL_NEW, 1)
""" + DONG_BOOT_OLD
DONG_BUILD_OLD = "        files.update(ios_bootstrap(z))\n"
DONG_BUILD_NEW = DONG_BUILD_OLD + "        files.update(no_ads_files(z, files))\n"
DONG_ASSERT_OLD = "    pp = (TOOLS / 'player_parameters.py').read_bytes();"
DONG_ASSERT_NEW = ("    assert {'pc9301_mobile_ios.utoc', 'pc9301_mobile_ios.ucas', 'pc9301_mobile_ios.pak'} <= names, "
                   "'thieu pc9301 (bang LED khong crypto, chay tools/go_quang_cao.py)'\n" + DONG_ASSERT_OLD)
DONG_GL_OLD = "    assert b'efootxi_commentary.on_reply' in gl,"
DONG_GL_NEW = "    assert b'def _no_ads(' in gl, 'gate_logic.py chua tat quang cao (chay tools/go_quang_cao.py)'\n" + DONG_GL_OLD


def patch_dong():
    p = EF / 'tools' / 'dong_ipa_v17.py'; s = p.read_text(encoding='utf-8')
    if 'def no_ads_json' in s:
        print('  da co', p); return
    for a in ('\ndef ios_bootstrap(z):', DONG_BOOT_OLD, DONG_BUILD_OLD, DONG_ASSERT_OLD, DONG_GL_OLD):
        assert s.count(a) == 1, 'dong_ipa_v17.py: khong tim thay cho chen: ' + a.strip()[:60]
    s = (s.replace('\ndef ios_bootstrap(z):', DONG_FUNC, 1).replace(DONG_BOOT_OLD, DONG_BOOT_NEW, 1)
          .replace(DONG_BUILD_OLD, DONG_BUILD_NEW, 1).replace(DONG_ASSERT_OLD, DONG_ASSERT_NEW, 1)
          .replace(DONG_GL_OLD, DONG_GL_NEW, 1))
    compile(s, 'dong_ipa_v17.py', 'exec'); save(p, s)


# ------------------------------------------------------------------ 3. modkit + pc9301
MK_DEC_OLD = "def _decoders():\n    import texture2ddecoder as t\n"
MK_DEC_NEW = ("def _decoders():\n    try:\n        import texture2ddecoder as t\n    except ImportError:  # pure-Python fallback (slow), 26 Oct\n"
              "        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n        import _texdec_py as t\n")


def patch_modkit():
    assert (MODKIT.parent / '_texdec_py.py').is_file(), 'thieu modkit/_texdec_py.py'
    s = o = MODKIT.read_text(encoding='utf-8')
    s = s.replace('PF_[A-Z0-9_]+', 'PF_[A-Za-z0-9_]+')
    if '_texdec_py' not in s:
        assert s.count(MK_DEC_OLD) == 1, 'modkit: khong tim thay _decoders'
        s = s.replace(MK_DEC_OLD, MK_DEC_NEW, 1)
    if s != o:
        compile(s, 'efootxi_modkit.py', 'exec'); save(MODKIT, s)
    else:
        print('  modkit da sua')


BOARDS = {  # texture in the stadium pack -> replacement image (eFootball board)
    'bg/common/bill/st030/Meshes/T_bill_face_030_04_00_bsm': 'bill_efootball_512.png',   # bitpanda
    'bg/common/bill/st030/Meshes/T_90systemAd_face_03_bsm': 'bill_efootball_256.png',    # bitpanda (90-system board)
    # Konami's own AFCON (Africa Cup) board set in the base stadium pack pc3001:
    'bg/common/bill/afcon_high/Meshes/T_bill_face_afcon_03_00_bsm': 'bill_efootball_512.png',  # 1XBET (betting)
    'bg/common/bill/afcon_high/Meshes/T_bill_face_afcon_17_00_bsm': 'bill_efootball_512.png',  # LONACI (lottery)
}
SOURCE = {'afcon_high': '3001'}   # stadium pack folder under review\\bet365\\px (default 3002)


def build_pc9301():
    names = {r['name'] for r in json.loads((LX / 'native-manifest.json').read_text())}
    utoc = LX / 'pc9301_mobile_ios.utoc'
    if 'pc9301_mobile_ios.utoc' in names and utoc.is_file() and all(r.encode() in utoc.read_bytes() for r in
                                                                     [k.rsplit('/', 1)[1] for k in BOARDS]):
        print('  pc9301 da co'); return
    if CHECK:
        print('  se dung pc9301 (%d bang LED)' % len(BOARDS)); return
    work = REV / 'pc9301-src'
    # files are overwritten in place (the folder only ever holds the BOARDS textures)
    for rel, img in BOARDS.items():
        pack = next((v for k, v in SOURCE.items() if '/' + k + '/' in rel), '3002')
        src = REV / 'px' / pack / (rel + '.uasset')
        assert src.is_file(), 'thieu %s: chay lay_san_tu_iphone.bat va giai nen lai' % src
        out = work / (rel + '.uasset'); out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(MODKIT), 'replace-image', str(src), str(REV / img), str(out), '--fit', 'stretch']
        if src.with_suffix('.ubulk').is_file(): cmd += ['--ubulk', str(src.with_suffix('.ubulk'))]
        subprocess.run(cmd, check=True)
    subprocess.run([sys.executable, str(MODKIT), 'pack', str(work), str(LX), '--name', 'pc9301'], check=True)
    man = LX / 'native-manifest.json'; m = json.loads(man.read_text())
    m = [r for r in m if not r['name'].startswith('pc9301_')]
    for e in ('pak', 'ucas', 'utoc'):
        b = (LX / ('pc9301_mobile_ios.' + e)).read_bytes()
        m.append({'name': 'pc9301_mobile_ios.' + e, 'size': len(b), 'sha256': sha(b),
                  'source': 'efootxi-ios: stadium LED boards without crypto/betting ads (bitpanda -> eFootball), BGRA8'})
    save(man, json.dumps(m, indent=1))


def main():
    print('1. gateway'); patch_gateway()
    print('2. dong_ipa_v17.py'); patch_dong()
    print('3. modkit'); patch_modkit()
    print('4. pc9301'); build_pc9301()
    print('xong' if not CHECK else 'kiem tra xong (chua ghi gi)')


if __name__ == '__main__':
    main()
