"""Dong 3 IPA V17 (25/10/2026) tu 2 IPA Final. IPA nguon KHONG bi sua.

  Efootxi-China-V17-Buff.ipa          offline, buff (co legend_cards_buffed.json)
  Efootxi-China-V17-Goc.ipa           offline, chi so goc (khong co legend_cards_buffed.json)
  Efootxi-Online-PRIVATE-V17-Buff.ipa online, buff

Thay/them (moi file khac giu nguyen tung byte):
  efootxi/livedata/*  (dt870 + 6 the BT V17, pc9298 anh the V17, pc9299 neu Codex da lam 11 the) + native-manifest.json
  efootxi/{,bridge/}efootxi_livedata.py   REVISION 2026102601 (game nap lai Live Update)
  efootxi/{,bridge/}efootxi_catalogue.py  buff 1 cong thuc (max 122, keo gian theo goc) + 183 the V17 + 6 the BT V17
  efootxi/{,bridge/}efootxi_panel_ios.py  bang dieu khien trong game (nut EFX)
  efootxi/ml_players.json.gz  doi hinh goc cac CLB My League (doi may ra san bang the)
  efootxi/{,bridge/}efootxi_ios.py  dong bo tools gateway sang ban sao trong may (khi cap nhat IPA);
                                    Documents/BinhLuan/*.cpk: moi lan mo game chon ngau nhien 1 bo binh luan
  efootxi/panel/index.html, coach_shop.json, player_names_latin.json.gz, extra_cards_v17.json, legend_cards*.json
  efootxi/gateway-release/work/tools/player_parameters.py  style chon trong bang dieu khien
  efootxi/gateway-release/work/tools/opponent_squad.py     cau thu AI du 10 skill (chi ban Buff)
  Frameworks/ZiruOffline.dylib  ban moi co nut EFX (offline: --dylib-offline, online: --dylib-online)

  python tools\\dong_ipa_v17.py --dylib-offline <ZiruOffline.dylib offline> --dylib-online <ZiruOffline.dylib online>
  python tools\\dong_ipa_v17.py --kiem-tra --dylib-offline ... --dylib-online ...   chi kiem tra dau vao
"""
import hashlib, json, os, shutil, sys, time, zipfile
from pathlib import Path

if os.name == 'nt':
    EF, ON, MOD = Path(r'D:\Efootxi2027-iOS'), Path(r'D:\Efootxi2027-Online'), Path(r'D:\PES2027\pes2027-mod')
else:
    M = Path.home() / 'mnt'
    EF, ON, MOD = M / 'Efootxi2027-iOS', M / 'Efootxi2027-Online', M / 'PES2027' / 'pes2027-mod'
LX = EF / 'livedata-extra'
SRC = MOD / 'ios' / 'efootxi'
TOOLS = EF / 'source' / 'gateway-release' / 'work' / 'tools'
APP = 'Payload/PESmobile.app/efootxi/'
DYLIB = 'Payload/PESmobile.app/Frameworks/ZiruOffline.dylib'
REV = b'REVISION = 2026102601'
MACHO = (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca', b'\xfe\xed\xfa\xcf',
         b'\xfe\xed\xfa\xce', b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca')


def arg(name):
    if name in sys.argv:
        i = sys.argv.index(name)
        return Path(sys.argv[i + 1]) if i + 1 < len(sys.argv) else None
    return None


def sha(b): return hashlib.sha256(b).hexdigest()


def common_files():
    manifest = json.loads((LX / 'native-manifest.json').read_bytes())
    files = {}
    for r in manifest:
        b = (LX / r['name']).read_bytes()
        assert len(b) == r['size'] and sha(b) == r['sha256'], 'livedata-extra lech manifest: ' + r['name']
        files[APP + 'livedata/' + r['name']] = b
    files[APP + 'livedata/native-manifest.json'] = (LX / 'native-manifest.json').read_bytes()
    names = {r['name'] for r in manifest}
    assert {'pc9298_mobile_ios.utoc', 'pc9298_mobile_ios.ucas', 'pc9298_mobile_ios.pak'} <= names, 'thieu pc9298 (anh the V17)'
    live = (SRC / 'efootxi_livedata.py').read_bytes(); assert REV in live, 'efootxi_livedata.py chua co REVISION 2026102601'
    cat = (SRC / 'efootxi_catalogue.py').read_bytes()
    assert b"POWER_REVISION = 'efootxi-power-v2'" in cat and b'def _install_extra_cards' in cat, 'efootxi_catalogue.py chua dung ban V17'
    panel = (SRC / 'efootxi_panel_ios.py').read_bytes(); assert b'def dispatch' in panel
    for sub in ('', 'bridge/'):
        files[APP + sub + 'efootxi_livedata.py'] = live
        files[APP + sub + 'efootxi_catalogue.py'] = cat
        files[APP + sub + 'efootxi_panel_ios.py'] = panel
        for n in ('old_ipa_creative_info.json', 'old_ipa_event_list.json'):
            p = EF / 'stage/Payload/PESmobile.app/efootxi' / sub / n
            if p.is_file():
                files[APP + sub + n] = p.read_bytes()
    for n in ('panel/index.html', 'coach_shop.json', 'player_names_latin.json.gz', 'extra_cards_v17.json', 'legend_cards.json',
              'ml_team_strength.json', 'ml_players.json.gz'):
        files[APP + n] = (SRC / n).read_bytes()
    base, buff = json.loads(files[APP + 'legend_cards.json']), json.loads((SRC / 'legend_cards_buffed.json').read_bytes())
    assert list(base) == list(buff) and len(base) >= 97, 'legend_cards: so the sai (%d)' % len(base)
    assert '89136409128283' in base and '650979871619204' in base, 'legend_cards.json chua co the V17'
    extra = json.loads(files[APP + 'extra_cards_v17.json'])['cards']; assert len(extra) >= 183, 'extra_cards_v17.json thieu the'
    assert {'pc9301_mobile_ios.utoc', 'pc9301_mobile_ios.ucas', 'pc9301_mobile_ios.pak'} <= names, 'thieu pc9301 (bang LED khong crypto, chay tools/go_quang_cao.py)'
    pp = (TOOLS / 'player_parameters.py').read_bytes(); assert b'_efootxi_style' in pp and b'def style_pair' in pp
    files[APP + 'gateway-release/work/tools/player_parameters.py'] = pp
    sk = (TOOLS / 'player_skills.py').read_bytes(); assert b"'SCISSORS_FEINT'" in sk, 'player_skills.py chua co ten skill moi'
    files[APP + 'gateway-release/work/tools/player_skills.py'] = sk   # 26 Oct: English skill names (member build)
    assert b'def _booster_options' in panel, 'efootxi_panel_ios.py chua co Booster/Style 2 (chay tools/gop_efx_member.py)'
    ml = (TOOLS / 'my_league.py').read_bytes(); assert b'def league_fixtures' in ml, 'my_league.py chua va My League+ v2'
    assert b'def build_team' in (TOOLS / 'opponent_squad.py').read_bytes(), 'opponent_squad.py chua co doi may My League'
    assert b'def merge_cups' in (TOOLS / 'my_league_plus.py').read_bytes(), 'my_league_plus.py chua phai v2'
    assert b'def cmd_ml_sell' in panel, 'efootxi_panel_ios.py chua co Master League'
    files[APP + 'gateway-release/work/tools/my_league.py'] = ml
    files[APP + 'gateway-release/work/tools/my_league_plus.py'] = (TOOLS / 'my_league_plus.py').read_bytes()
    op = (TOOLS / 'opponent_squad.py').read_bytes(); assert b'_fill_ai_skills' in op, 'opponent_squad.py chua va skill AI'
    files[APP + 'gateway-release/work/tools/opponent_squad.py'] = op
    # Native Master League is a separate MlEvent career; keep its compiled
    # adapters and corrected protocol layer beside the gateway tools.
    for n in ('gate_logic.py', 'efootxi_master_league.py', 'efx_ml_compat.py', 'ml_rosters.json.gz',
              'ml_event.pyc', 'ml_event_entry.pyc', 'ml_event_match.pyc', 'ml_career.pyc',
              'ml_super_league.pyc', 'league_sim_data.pyc', 'vscom_result.pyc', 'player_match_stats.pyc'):
        data = (TOOLS / n).read_bytes()
        if n.endswith('.pyc'): assert data[:4] == bytes.fromhex('cb0d0d0a'), n + ': wrong Python version'
        files[APP + 'gateway-release/work/tools/' + n] = data
    # BLV theo tran (Codex 25 Oct): cue lookup patch in PESmobile + per-match voice selection in the gateway.
    files[APP + 'gateway-release/work/tools/efootxi_commentary.py'] = (TOOLS / 'efootxi_commentary.py').read_bytes()
    gl = files.get(APP + 'gateway-release/work/tools/gate_logic.py') or (TOOLS / 'gate_logic.py').read_bytes()
    assert b'def _no_ads(' in gl, 'gate_logic.py chua tat quang cao (chay tools/go_quang_cao.py)'
    assert b'efootxi_commentary.on_reply' in gl, 'gate_logic.py chua goi efootxi_commentary (chay tools/apply_blv_theo_tran.py)'
    files[APP + 'gateway-release/work/tools/gate_logic.py'] = gl
    if '--co-blv' in sys.argv:                 # 26 Oct: BLV theo tran bo qua; --co-blv de dung lai file chay da va
        exe = (EF / 'native-v17' / 'PESmobile').read_bytes()
        assert sha(exe) == 'bad2e28444519254347fb186ebcef790a29253fd84bdc36b82078472e7566cdf', 'native-v17/PESmobile sai ban va'
        files['Payload/PESmobile.app/PESmobile'] = exe
    return manifest, files, (SRC / 'legend_cards_buffed.json').read_bytes()


KEEP_DYLIB = '--giu-dylib' in sys.argv   # chua build duoc dylib moi: giu dylib cu (khong co nut EFX), phan con lai van vao


def jobs():
    src_off, src_on = EF / 'out' / 'Efootxi-China-Final.ipa', ON / 'out' / 'Efootxi-Online-PRIVATE-Final.ipa'
    if KEEP_DYLIB:
        print('!! --giu-dylib: giu ZiruOffline.dylib cu trong IPA nguon, KHONG co nut EFX / bang dieu khien')
        return [('Offline-Buff', src_off, EF / 'out' / 'Efootxi-China-V17-Buff.ipa', True, None),
                ('Offline-Goc', src_off, EF / 'out' / 'Efootxi-China-V17-Goc.ipa', False, None),
                ('Online-Buff', src_on, ON / 'out' / 'Efootxi-Online-PRIVATE-V17-Buff.ipa', True, None)]
    off, on = arg('--dylib-offline'), arg('--dylib-online')
    for p, what in ((off, '--dylib-offline'), (on, '--dylib-online')):
        assert p and p.is_file(), 'thieu %s <duong dan ZiruOffline.dylib>' % what
        assert p.read_bytes()[:4] in MACHO, '%s khong phai Mach-O' % p
    d_off, d_on = off.read_bytes(), on.read_bytes()
    assert b'efootxi_panel_ios' in d_off and b'efootxi_panel_ios' in d_on, 'dylib chua co bang dieu khien (build lai tu source moi)'
    assert b'Zero??' in d_on, 'dylib online phai la ban PES_NO_PUBLIC (co chuoi Zero??)'
    return [('Offline-Buff', src_off, EF / 'out' / 'Efootxi-China-V17-Buff.ipa', True, d_off),
            ('Offline-Goc', src_off, EF / 'out' / 'Efootxi-China-V17-Goc.ipa', False, d_off),
            ('Online-Buff', src_on, ON / 'out' / 'Efootxi-Online-PRIVATE-V17-Buff.ipa', True, d_on)]


SYNC_OLD = """        os.replace(staging, target)
    bundle_tools = _bundle / "gateway-release" / "work" / "tools"
"""
SYNC_NEW = """        os.replace(staging, target)
    # efootxi 25 Oct: the support copy is made on the first launch only. An updated IPA ships new gateway tools in
    # the bundle; bring the copy up to date so a module imported from either path is the new one.
    try:
        _src_tools, _dst_tools = _bundle / "gateway-release" / "work" / "tools", target / "work" / "tools"
        _synced = []
        for _f in _src_tools.glob("*.py"):
            _d = _dst_tools / _f.name
            if not _d.exists() or _d.read_bytes() != _f.read_bytes():
                shutil.copyfile(_f, _d)
                _synced.append(_f.name)
                for _c in (_dst_tools / "__pycache__").glob(_f.stem + ".*.pyc"):
                    _c.unlink()
        if _synced:
            event("python.jsonl", event="tools_synced", files=_synced[:60], count=len(_synced))
    except Exception as _exc:
        event("python.jsonl", event="tools_sync_failed", error=repr(_exc))
    bundle_tools = _bundle / "gateway-release" / "work" / "tools"
"""


ROTATE_FUNC = """
def _rotate_commentary(root, original_documents, emit):
    \"\"\"efootxi 25 Oct: Documents/BinhLuan/*.cpk are commentary packs (dt510_eng). Each launch links a random one
    (not the previous one) as <root>/Download/dt510_eng_mobile_all.cpk, so a session plays with one voice.\"\"\"
    import random
    folder = Path(original_documents) / "BinhLuan"
    if not folder.is_dir():
        return
    download = Path(root) / "Download"
    download.mkdir(parents=True, exist_ok=True)
    target = download / "dt510_eng_mobile_all.cpk"
    if target.exists() and not target.is_symlink():
        keep, n = folder / "dt510_dang_dung.cpk", 1
        while keep.exists():
            n += 1
            keep = folder / ("dt510_dang_dung_%d.cpk" % n)
        os.replace(target, keep)
        emit("commentary_kept", file=keep.name)
    packs = sorted(p for p in folder.glob("*.cpk") if p.is_file() and p.stat().st_size > 1000000)
    if not packs:
        return
    state = download / ".efootxi-commentary.json"
    try:
        last = json.loads(state.read_text()).get("last")
    except Exception:
        last = None
    pick = random.choice([p for p in packs if p.name != last] or packs)
    if target.is_symlink():
        target.unlink()
    os.symlink(pick, target)
    state.write_text(json.dumps({"last": pick.name, "choices": [p.name for p in packs]}))
    emit("commentary_selected", file=pick.name, choices=len(packs))


def prepare_data(mode, root, original_documents):
"""
ROTATE_OLD_DEF = "\ndef prepare_data(mode, root, original_documents):\n"
ROTATE_OLD_CALL = """        try:
            _stage_stadiums(root, original_documents, emit)
"""
ROTATE_NEW_CALL = """        try:
            _rotate_commentary(root, original_documents, emit)
        except Exception as error:
            event("python.jsonl", event="commentary_rotate_error", error=repr(error))
        try:
            _stage_stadiums(root, original_documents, emit)
"""


# 26 Oct: the native Master League (event 100004) is described by the gateway itself. The bootstrap's captured
# templates (old_ipa_event_list / old_ipa_creative_info) used to overwrite it with a SQUAD_CHALLENGE "My League
# Sprint" entry and an empty ml_event_info, so the client's ML screens (squad reinforcement, season story) had no data.
MLEV_A1 = """                    if k in ("season_root_info", "league_division_info", "league_info") and k in resp:
                        continue
"""
MLEV_B1 = """                    if k == "ml_event_info":
                        event("python.jsonl", event="creative_ml_event_info", gateway_keys=sorted((resp.get(k) or {}).keys())[:30] if isinstance(resp.get(k), dict) else str(type(resp.get(k))))
                        if isinstance(resp.get(k), dict):
                            resp[k]["event_id"] = 1030006
                            if not resp[k].get("banner_file_name"):
                                resp[k]["banner_file_name"] = "/banner/event/100004/89c1529a6c9a55511a98ad1a5560509983e6a030c3697741d73a9df30646979a"
                        continue
                    if k in ("season_root_info", "league_division_info", "league_info") and k in resp:
                        continue
"""
MLEV_A2 = """                t_data = json.loads(event_template_path.read_text(encoding="utf-8"))
                resp["event_list"] = copy.deepcopy(t_data["event_list"])
                resp["event_log_list"] = copy.deepcopy(t_data["event_log_list"])
"""
MLEV_B2 = """                t_data = json.loads(event_template_path.read_text(encoding="utf-8"))
                # efootxi 26 Oct: the native Master League is the gateway's own event 1030006 (category ML);
                # keep it, with its log, next to the captured Vietnamese event list.
                _ml_events = [e for e in (resp.get("event_list") or []) if isinstance(e, dict)
                              and (e.get("event_id") == 1030006 or e.get("major_category") == "ML")]
                for _mlev in _ml_events:
                    if not _mlev.get("banner_file_name"):
                        _mlev["banner_file_name"] = "/banner/event/100004/89c1529a6c9a55511a98ad1a5560509983e6a030c3697741d73a9df30646979a"
                        _mlev["announce_banner_file_name"] = _mlev["banner_file_name"]
                        _mlev["event_menu_banner_file_name"] = _mlev["banner_file_name"]
                _ml_ids = {e.get("event_id") for e in _ml_events}
                _ml_logs = [e for e in (resp.get("event_log_list") or []) if isinstance(e, dict) and e.get("event_id") in _ml_ids]
                resp["event_list"] = copy.deepcopy(t_data["event_list"])
                resp["event_log_list"] = copy.deepcopy(t_data["event_log_list"])
                resp["event_list"] = [e for e in resp["event_list"] if e.get("event_id") not in _ml_ids and e.get("event_id") != 100004] + copy.deepcopy(_ml_events)
                resp["event_log_list"] = [e for e in resp["event_log_list"] if e.get("event_id") not in _ml_ids and e.get("event_id") != 100004] + copy.deepcopy(_ml_logs)
                event("python.jsonl", event="event_list_master_league", events=sorted(i for i in _ml_ids if i is not None),
                      logs=len(_ml_logs))
"""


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


GADSME = 'Payload/PESmobile.app/Frameworks/gadsme.framework/gadsme'
# 26 Oct: the 3D ad cubes (bet365, crypto.com, FedEx, Mastercard) are Gadsme ads fetched live by the SDK's own
# network stack, whatever the server flags say. Point its two endpoints at a closed local port (same length,
# so the Haxe string table and the Mach-O stay intact; eSign re-signs the framework).
GADSME_HOSTS = ((b'https://ads-privacy.gadsme.com', b'https://127.0.0.1:9/disabled00'),
                (b'https://ads.gadsme.com', b'https://127.0.0.1:9/xx'))


def no_ads_files(z, files):
    out = {}
    names = set(z.namelist())
    if GADSME in names:
        g = z.read(GADSME)
        for old, new in GADSME_HOSTS:
            assert len(old) == len(new)
            if g.count(old) == 1:
                g = g.replace(old, new)
            else:
                assert g.count(new) == 1, 'gadsme: khong tim thay dia chi ' + old.decode()
        out[GADSME] = g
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
    # 26 Oct: inventory of cached media outside the game data (finding cached ad creatives, e.g. Gadsme).
    try:
        home = Path.home(); rows = []
        for base in (home / 'Library', home / 'tmp'):
            for top, dirs, names in os.walk(base):
                if top[len(str(base)):].count(os.sep) >= 6:
                    dirs[:] = []
                for n in names:
                    fp = os.path.join(top, n)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    with open(fp, 'rb') as fh:
                        head = fh.read(12)
                    kind = ('png' if head[:4] == b'\\x89PNG' else 'jpg' if head[:3] == b'\\xff\\xd8\\xff'
                            else 'webp' if head[8:12] == b'WEBP' else 'gif' if head[:3] == b'GIF'
                            else 'mp4' if head[4:8] == b'ftyp' else 'json' if head[:1] in (b'{', b'[') else '')
                    low = fp.lower()
                    if kind or any(k in low for k in ('ad', 'cache', 'creative', 'banner', 'gads')):
                        rows.append(dict(path=fp[len(str(home)):], size=st.st_size, mtime=int(st.st_mtime), kind=kind))
        logs = home / 'Documents' / 'Efootxi-China-logs'
        logs.mkdir(parents=True, exist_ok=True)
        (logs / 'library-inventory.json').write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding='utf-8')
        emit('library_inventory', files=len(rows))
    except Exception as error:
        emit('library_inventory_error', error=repr(error))


def _stage_stadiums(root, original_documents, emit):
"""
NOADS_BOOT_ANCHOR = "\ndef _stage_stadiums(root, original_documents, emit):\n"
NOADS_CALL_OLD = "            _stage_stadiums(root, original_documents, emit)\n"
NOADS_CALL_NEW = "            _efx_no_ads(emit)\n" + NOADS_CALL_OLD


def ios_bootstrap(z):
    """The source IPA's own efootxi_ios.py (offline/online differ) with the gateway tools sync."""
    out = {}
    for sub in ('', 'bridge/'):
        s = z.read(APP + sub + 'efootxi_ios.py').decode('utf-8')
        if 'tools_synced' not in s:
            assert s.count(SYNC_OLD) == 1, 'efootxi_ios.py: khong tim thay cho chen dong bo tools'
            s = s.replace(SYNC_OLD, SYNC_NEW)
        if '_rotate_commentary' not in s:
            assert s.count(ROTATE_OLD_DEF) == 1 and s.count(ROTATE_OLD_CALL) == 1, 'efootxi_ios.py: khong tim thay cho chen binh luan'
            s = s.replace(ROTATE_OLD_DEF, ROTATE_FUNC, 1).replace(ROTATE_OLD_CALL, ROTATE_NEW_CALL, 1)
        # File swapping at launch is superseded by per-match commentary.
        s = s.replace('            _rotate_commentary(root, original_documents, emit)',
                      '            pass  # commentary is selected once per match')
        sys.path.insert(0, str(EF / 'tools' / 'master_league'))
        from install_native_ml import patch_bootstrap
        s = patch_bootstrap(s)
        if MLEV_B1 not in s:
            assert s.count(MLEV_A1) == 1, 'efootxi_ios.py: khong tim thay creative template'
            s = s.replace(MLEV_A1, MLEV_B1, 1)
        if '_gw_events' not in s:
            assert s.count(MLEV_A2) == 1, 'efootxi_ios.py: khong tim thay event template'
            s = s.replace(MLEV_A2, MLEV_B2, 1)
        if '_efx_no_ads' not in s:
            assert s.count(NOADS_BOOT_ANCHOR) == 1 and s.count(NOADS_CALL_OLD) == 1, 'efootxi_ios.py: khong tim thay cho chen xoa quang cao'
            s = s.replace(NOADS_BOOT_ANCHOR, NOADS_BOOT_DEF, 1).replace(NOADS_CALL_OLD, NOADS_CALL_NEW, 1)
        compile(s, 'efootxi_ios.py', 'exec')
        out[APP + sub + 'efootxi_ios.py'] = s.encode('utf-8')
    return out


def build(name, src, out, buffed, dylib, manifest, files, buff_json):
    files = dict(files)
    if dylib is not None:
        files[DYLIB] = dylib
    if buffed: files[APP + 'legend_cards_buffed.json'] = buff_json
    with zipfile.ZipFile(src) as z:
        files.update(ios_bootstrap(z))
        files.update(no_ads_files(z, files))
        before = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}
        assert sha(z.read('Payload/PESmobile.app/PESmobile')) == '436c19b4fd07ffe59cc153d4e5c771b4fae2ccbf4123391831c31973f263db02', \
            name + ': PESmobile trong IPA nguon khong phai ban ma ban va BLV danh cho'
        assert APP + 'efootxi_ios.py' in before and DYLIB in before, name + ': IPA nguon thieu file'
        new = {a: b for a, b in files.items() if a not in before or z.read(a) != b}
        drop = [] if buffed else [a for a in before if a == APP + 'legend_cards_buffed.json']
    tmp = out.with_suffix('.ipa.building')
    print('[%s] chep %s ...' % (name, src.name), flush=True)
    shutil.copyfile(src, tmp)
    z = zipfile.ZipFile(tmp, 'a')
    ref = z.getinfo(APP + 'legend_cards.json')
    for a in drop:
        z.filelist.remove(z.getinfo(a)); del z.NameToInfo[a]
    for arc, data in new.items():
        old = z.NameToInfo.get(arc)
        if old:
            z.filelist.remove(old); del z.NameToInfo[arc]
        base = old or ref
        zi = zipfile.ZipInfo(arc, time.localtime()[:6])
        zi.external_attr, zi.create_system, zi.compress_type = base.external_attr, base.create_system, zipfile.ZIP_DEFLATED
        z.writestr(zi, data, compresslevel=6)
        print('   %s %s' % ('thay' if old else 'them', arc[len('Payload/PESmobile.app/'):]), flush=True)
    for entry in z.infolist():
        if entry.filename.startswith('Payload/PESmobile.app/') and not entry.is_dir():
            with z.open(entry) as s: magic = s.read(4)
            if magic in MACHO and (entry.create_system != 3 or not (entry.external_attr >> 16 & 0o111)):
                entry.external_attr, entry.create_system = 0o100755 << 16, 3; z._didModify = True
    z.close()
    print('[%s] kiem tra ...' % name, flush=True)
    z = zipfile.ZipFile(tmp)
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)), 'trung ten file'
    assert set(names) == (set(before) - set(drop)) | set(new), 'danh sach file sai'
    for i in z.infolist():
        if i.filename not in new: assert (i.CRC, i.file_size) == before[i.filename], 'file khac bi doi: ' + i.filename
    for arc, data in files.items(): assert sha(z.read(arc)) == sha(data), 'SHA lech: ' + arc
    for r in manifest:
        b = z.read(APP + 'livedata/' + r['name']); assert len(b) == r['size'] and sha(b) == r['sha256'], r['name']
    assert (APP + 'legend_cards_buffed.json' in z.NameToInfo) == buffed
    for n in ('Payload/PESmobile.app/PESmobile', DYLIB):
        assert z.getinfo(n).external_attr >> 16 & 0o111, n + ' mat quyen chay'
    z.close()
    os.replace(tmp, out)
    data = out.read_bytes()
    (out.with_suffix('.ipa.sha256')).write_text('%s  %s\n' % (sha(data), out.name))
    print('[%s] XONG %s (%.0f MB) sha256 %s' % (name, out, len(data) / 1e6, sha(data)[:16]), flush=True)


def main():
    manifest, files, buff_json = common_files()
    js = jobs()
    for name, src, out, buffed, dylib in js:
        assert src.is_file(), 'thieu IPA nguon: %s' % src
        with zipfile.ZipFile(src) as z: ios_bootstrap(z)
        print('OK  %-13s %s -> %s' % (name, src.name, out.name))
    print('livedata: %d file, the V17: %d, the huyen thoai: %d' % (len(manifest),
          len(json.loads(files[APP + 'extra_cards_v17.json'])['cards']), len(json.loads(files[APP + 'legend_cards.json']))))
    if '--kiem-tra' in sys.argv:
        return
    for job in js:
        build(*job, manifest, files, buff_json)


if __name__ == '__main__':
    main()
