"""Host the supplied Efootxi gateway without changing its save/gameplay logic.

The game source/assets are packaged locally, never committed to this repository.
Every request has complete wire and decoded payloads under the launch log folder.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time
import traceback
from urllib.parse import urlsplit, unquote
from efootxi_livedata import build_version, cipher as _live_update_cipher, sync_installed_version

REPAIR_BUILD = 'EFX-20261028-R2'
_gateway = None
_bundle = None
_session = None
_serial = 0
_lock = threading.RLock()
_native_live = None
_country_names = json.loads(Path(__file__).with_name("country_names.json").read_text(encoding="utf-8"))
_CUP_BANNERS = tuple("efootxi-cup-%s-%s.jpg" % (cup, kind) for cup in ("ucl", "world-cup", "euro")
                     for kind in ("list", "announce"))  # x37h: offline cup artwork (Giải đấu cards)
_banner_names = frozenset(("efootxi-home-players.jpg", "efootxi-home-coaches.jpg") + _CUP_BANNERS)
_CUP_IMAGE_KEYS = ("banner_file_name", "announce_banner_file_name", "detail_banner_file_name",
                   "event_menu_banner_file_name", "bg_file_name")
_banner_hashes = {}
_agent_count = None


def _get_match_form():
    try:
        import embedded_gateway
        logic = getattr(embedded_gateway, '_logic', None)
        if logic and getattr(logic, 'conn', None):
            row = logic.conn.execute("SELECT value FROM meta WHERE key='efootxi-match-form'").fetchone()
            if row and row[0]:
                return row[0]
    except Exception:
        pass
    try:
        import sqlite3
        db_path = Path(__file__).resolve().parent / "gateway-release" / "outputs" / "efootball" / "local-club.sqlite3"
        if db_path.is_file():
            with sqlite3.connect(str(db_path)) as conn:
                row = conn.execute("SELECT value FROM meta WHERE key='efootxi-match-form'").fetchone()
                if row and row[0]:
                    return row[0]
    except Exception:
        pass
    return 'RANDOM'



def _resource_path(path):
    """Accept native CDN-relative banners and the old malformed CDN + URL form."""
    path = unquote(urlsplit(path).path)
    if path.startswith("/livedata/"):
        return path
    name = path.rsplit("/", 1)[-1]
    if name in _banner_hashes and path.startswith(("/prd/efootxi/", "/efootxi/")):
        return "/livedata/" + _banner_hashes[name]
    if name in _banner_names and (path.startswith("/prd/efootxi/") or
            path.startswith("/efootxi/") or
            path.startswith("/prdhttp://127.0.0.1:8085/livedata/")):
        return "/livedata/" + name
    return None


def _json(value):
    if isinstance(value, bytes):
        return {"$bytes_base64": base64.b64encode(value).decode()}
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json(v) for v in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return {"$repr": repr(value)}


def event(name, **value):
    value["time"] = time.time()
    with (_session / name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(_json(value), ensure_ascii=False) + "\n")


def write_json(path, value):
    with path.open("w", encoding="utf-8") as f:
        json.dump(_json(value), f, ensure_ascii=False)


def _manifest(value):
    """Use genuine iOS CDN containers and hashes of the bytes we actually serve."""
    if isinstance(value, dict):
        result = {k: _manifest(v) for k, v in value.items()}
        if isinstance(result.get("country_list"), list):
            # The Android release supplies CJK labels; the installed iOS font
            # replacement only covers Latin/Vietnamese. Preserve codes/policy.
            for country in result["country_list"]:
                if isinstance(country, dict):
                    code = country.get("country_code")
                    country["country_name"] = _country_names.get(code, code or country.get("country_name", ""))
        for _key in _CUP_IMAGE_KEYS:
            _value = result.get(_key)
            if isinstance(_value, str) and _value:
                _name = urlsplit(_value).path.rsplit("/", 1)[-1]
                if _name in _CUP_BANNERS:
                    _digest = next((h for h, n in _banner_hashes.items() if n == _name), None)
                    result[_key] = "/efootxi/" + (_digest or _name)
        banner = result.get("banner_file_name")
        if isinstance(banner, str):
            name = urlsplit(banner).path.rsplit("/", 1)[-1]
            if name in _banner_names and name not in _CUP_BANNERS:
                # iOS prepends its CDN root and /prd. Absolute URLs here are
                # concatenated literally, not resolved as a URL.
                digest = next((h for h, n in _banner_hashes.items() if n == name), None)
                # Native image caches treat the last URL component as a file
                # identity. Match the CDN's hash-only names, without ?rev text.
                result["banner_file_name"] = "/efootxi/" + (digest or name)
                if name == 'efootxi-home-players.jpg':
                    result.update(title_text='Cầu thủ đặc biệt', description_text='Các pack và cầu thủ mới nhất')
                else:
                    result.update(title_text='Huấn luyện viên', description_text='Các huấn luyện viên mới nhất')
                result['note_text'] = 'efootxi · https://t.me/efootxi'
        from efootxi_catalogue import LABELS
        if 'agent_num' in result and _agent_count is not None:
            result['agent_num'] = _agent_count
        if result.get('agent_id') in LABELS and 'title' in result:
            result['title'] = LABELS[result['agent_id']]
            if 'description' in result:
                result['description'] = 'Cầu thủ trong pack theo giải đấu và vị trí.'
        elif 'agent_id' in result and isinstance(result.get('title'), str):
            result['title'] = result['title'].replace('（', ' (').replace('人）', ' players)')
        if isinstance(result.get("livedata_list"), list) and "version_file" in result:
            version = build_version(_native_live, json.loads(result["version_file"]))
            result["version_file"] = json.dumps(version, separators=(",", ":"))
            result["livedata_list"] = [dict(name=n, size=r["size"], url="http://127.0.0.1:8085/livedata/" + n)
                                       for n, r in sorted(_native_live.items())]
            event("livedata.jsonl", event="manifest", version=version, files=result["livedata_list"])
        return result
    if isinstance(value, list):
        return [_manifest(v) for v in value]
    return value


def configure(bundle, support, session):
    global _bundle, _session, _gateway, _native_live, _banner_hashes, _agent_count, _support
    _bundle, _session = Path(bundle), Path(session)
    _support = Path(support)
    # x35: per-install LAN identity (efootxi 1.8 LAN; Android uses its no-backup folder).
    os.environ["EFX_IOS_LAN_ROOT"] = str(_support / "lan-identity")
    if (_support / "efx-import.json").is_file():
        # x35: the gateway's iOS DIY readiness check reads which Android files the import was converted from.
        os.environ["EFX_IMPORT_MANIFEST"] = str(_support / "efx-import.json")
    _session.mkdir(parents=True, exist_ok=True)
    (_session / "requests").mkdir(exist_ok=True)
    # Unbuffered stderr/stdout are also captured at the native file-descriptor level.
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
    if sys.stderr is not None:
        try:
            sys.stderr.reconfigure(line_buffering=True)
        except Exception:
            pass
    try:
        import faulthandler
        faulthandler.enable(all_threads=True)
    except BaseException:
        pass
    event("python.jsonl", event="initializing", python=sys.version, bundle=bundle)
    target = Path(support) / "release-1.3.2-r1303" / "gateway-release"
    global _achievement_store
    _achievement_store = Path(support) / "efootxi-achievements-received.json"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name("gateway-release.staging")
        # Resume an interrupted first copy, then atomically publish it.
        shutil.copytree(_bundle / "gateway-release", staging, dirs_exist_ok=True)
        os.replace(staging, target)
    # efootxi 1.5 (01 Nov): an updated IPA also ships new gateway data (reference tables, templates,
    # livedata, editor data). Sync every non-save file once per bundled release; the save is never touched.
    try:
        _src_root = _bundle / "gateway-release"
        _marker_src, _marker_dst = _src_root / "efx-bundle-release.txt", target / "efx-bundle-release.txt"
        _want = _marker_src.read_text(encoding="utf-8").strip() if _marker_src.is_file() else ""
        _have = _marker_dst.read_text(encoding="utf-8").strip() if _marker_dst.is_file() else ""
        if _want and _want != _have:
            _keep = {"outputs/efootball/local-club.sqlite3", "outputs/efootball/local-club.sqlite3-wal",
                     "outputs/efootball/local-club.sqlite3-shm", "efx-bundle-release.txt"}
            _copied = 0
            for _f in _src_root.rglob("*"):
                if not _f.is_file():
                    continue
                _rel = _f.relative_to(_src_root).as_posix()
                if _rel in _keep or "/__pycache__/" in "/" + _rel:
                    continue
                _d = target / _rel
                if _d.is_file() and _d.stat().st_size == _f.stat().st_size and _d.read_bytes() == _f.read_bytes():
                    continue
                _d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(_f, _d)
                _copied += 1
            # The 1.3.2 Master League core now ships as efx_ml_event_v16.pyc; 1.5 owns ml_event.py.
            (target / "work" / "tools" / "ml_event.pyc").unlink(missing_ok=True)
            shutil.rmtree(target / "work" / "tools" / "__pycache__", ignore_errors=True)
            _marker_dst.write_text(_want, encoding="utf-8")
            event("python.jsonl", event="gateway_release_synced", release=_want, copied=_copied)
    except Exception as _exc:
        event("python.jsonl", event="gateway_release_sync_failed", error=repr(_exc))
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
    # Native Master League upgrade: keep adapters and adjacent roster data together.
    _ml_names = ("efx_ml_event_v16.pyc", "ml_event_entry.pyc", "ml_event_match.pyc", "ml_career.pyc",
                 "ml_super_league.pyc", "league_sim_data.pyc", "vscom_result.pyc", "player_match_stats.pyc",
                 "efootxi_master_league.py", "efx_ml_compat.py", "ml_rosters.json.gz", "gate_logic.py")
    _ml_target = target / "work" / "tools"
    _ml_target.mkdir(parents=True, exist_ok=True)
    for _ml_name in _ml_names:
        _ml_source, _ml_dest = bundle_tools / _ml_name, _ml_target / _ml_name
        if _ml_source.is_file() and (not _ml_dest.exists() or _ml_dest.read_bytes() != _ml_source.read_bytes()):
            shutil.copyfile(_ml_source, _ml_dest)
            for _ml_cache in (_ml_target / "__pycache__").glob(Path(_ml_name).stem + ".*.pyc"):
                _ml_cache.unlink()
    if bundle_tools.is_dir():
        sys.path.insert(0, str(bundle_tools))
    sys.path.insert(1, str(target / "work" / "tools"))
    records = json.loads((_bundle / "livedata" / "native-manifest.json").read_text())
    _native_live = {}
    for record in records:
        p = _bundle / "livedata" / record["name"]
        if p.stat().st_size != record["size"] or hashlib.file_digest(p.open("rb"), "sha256").hexdigest() != record["sha256"]:
            raise RuntimeError("iOS resource integrity failed: " + p.name)
        _native_live[p.name] = record
    import gateway_runtime
    gateway_runtime._android_port = lambda: 8085
    try:
        import efx_181_compat
        event("python.jsonl", event="x35_pre_gateway", result=efx_181_compat.before_gateway(target))
    except Exception as _exc:
        event("python.jsonl", event="x35_pre_gateway_failed", error=repr(_exc))
    import embedded_gateway
    _gateway = embedded_gateway
    status = _gateway.initialize(str(target))
    try:
        event("python.jsonl", event="x35_rebuff", result=efx_181_compat.rebuff_definitions(target))
    except Exception as _exc:
        event("python.jsonl", event="x35_rebuff_failed", error=repr(_exc))
    # Restore per-card Live Update choices before any player screen is opened.
    import efootxi_form_ios
    event('python.jsonl', event='player_live_forms_restored',
          result=efootxi_form_ios.sync(_gateway._logic.conn))
    from efootxi_catalogue import install, active_count
    restored = install(target.resolve())
    _agent_count = active_count(target.resolve())
    event('python.jsonl', event='catalogue_restored', agent_ids=restored)
    try:
        from efootxi_catalogue import fix_coach_linkups
        event('python.jsonl', event='coach_linkups_fixed', coaches=fix_coach_linkups(target.resolve()))
    except Exception as error:
        event('python.jsonl', event='coach_linkup_fix_error', error=repr(error))
    try:
        from efootxi_catalogue import trim_factory_gifts
        event('python.jsonl', event='factory_gifts_trimmed', result=trim_factory_gifts(target.resolve()))
    except Exception as error:
        event('python.jsonl', event='factory_gift_trim_error', error=repr(error))
    try:
        from efootxi_catalogue import hide_artless_cards
        event('python.jsonl', event='artless_cards_hidden', result=hide_artless_cards(target.resolve()))
        _agent_count = active_count(target.resolve())
    except Exception as error:
        event('python.jsonl', event='factory_gift_trim_error', error=repr(error))
    try:
        from efootxi_catalogue import install_legends, LEGEND_CLASSES
        event('python.jsonl', event='legends_installed', result=install_legends(target.resolve(), _bundle))
        _agent_count = active_count(target.resolve())
        import entry_info
        entry_info.CARD_CLASSES.update(LEGEND_CLASSES)
        from efootxi_catalogue import wrap_legend_draws
        wrap_legend_draws()
    except Exception as error:
        event('python.jsonl', event='legends_install_error', error=repr(error))
    try:
        import efx_181_compat
        event('python.jsonl', event='x35_artless_rehidden', result=efx_181_compat.rehide_artless(target.resolve()))
        _agent_count = active_count(target.resolve())
    except Exception as error:
        event('python.jsonl', event='x35_artless_rehide_error', error=repr(error))
    _banner_hashes = {}
    for name in _banner_names:
        image = target / 'livedata' / name
        if image.is_file():
            _banner_hashes[hashlib.sha256(image.read_bytes()).hexdigest()] = name
    original = _gateway._local_urls
    _gateway._local_urls = lambda value: _manifest(original(value))
    try:  # x37 single build: Friend Match over LAN or Online (AWS), switch in the EFX tool
        import efx_netmode
        efx_netmode.install(sys.modules[__name__], _bundle, Path(support))
    except Exception as error:
        event('python.jsonl', event='netmode_install_error', error=repr(error))
    event("python.jsonl", event="ready", status=status, save=str(target))
    return status


_data_root = None
_support = None
_STADIUM_VERSION = 2026081300
_STADIUM_CACHE = ".efootxi-stadium-hashes.json"


def _stadium_name(name):
    """Native iOS stadium container parts only; pc3001/pc3011 belong to the base."""
    import re
    m = re.fullmatch(r"(pc30\d\d)_mobile_ios\.(pak|ucas|utoc)", name)
    return m and m.group(1) not in ("pc3001", "pc3011")


def _efx_no_ads(emit):
    """26 Oct: delete cached in-game ads (Gadsme ad cubes with betting / crypto sponsors)."""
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
                    kind = ('png' if head[:4] == b'\x89PNG' else 'jpg' if head[:3] == b'\xff\xd8\xff'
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
    """Collect user-supplied iOS stadium packs into <root>/Download and hash them once.

    iOS stadium packs are preferred; a stadium supplied only as Android data
    (pc30xx_mobile_and) is linked in under its iOS name, as the user wants it
    kept even though its Metal spectator shader may show white stands. Files
    dropped in the app's Documents folder (Files app) are moved; the
    international data's own Download files are linked, never moved.
    """
    download = Path(root) / "Download"
    download.mkdir(parents=True, exist_ok=True)
    docs = Path(original_documents)
    # Users copy stadium packs into whatever folder they see in Files (Documents,
    # Efootxi-China-Data, pak/, Download/, a folder of their own). Find every iOS
    # stadium part up to 4 levels below Documents; the international data's
    # Documents/Download is linked, everything else is moved into <root>/Download.
    import re
    found, android = [], []
    skip = {download.resolve(), (Path(root) / "livedata").resolve(), (Path(root) / "cpk").resolve()}
    for folder, dirs, files in os.walk(docs):
        here = Path(folder)
        depth = len(here.relative_to(docs).parts)
        dirs[:] = [d for d in dirs if depth < 4 and not d.startswith(".") and ".before-native-" not in d
                   and d not in ("Efootxi-China-logs", "ModBackups") and (here / d).resolve() not in skip]
        if here.resolve() in skip:
            continue
        for name in files:
            if _stadium_name(name):
                found.append(here / name)
            elif re.fullmatch(r"pc30\d\d_mobile_and\.(pak|ucas|utoc)", name) and name[:6] not in ("pc3001", "pc3011"):
                android.append(str(here / name))
    # The installer used to hard-link Android stadium parts under _mobile_ios names.
    # An "iOS" part that is the same file as, or the same size as, an Android part
    # of the same name is really Android data.
    android_sig = {}
    for a in android:
        try:
            st = os.stat(a)
        except OSError:
            continue
        name = Path(a).name.replace("_mobile_and", "_mobile_ios")
        android_sig.setdefault(name, set()).update({("ino", st.st_dev, st.st_ino), ("size", st.st_size)})
    def is_android(path):
        # .pak parts are identical 365-byte stubs on both platforms: judge the
        # container by its .ucas payload in the same folder.
        if path.suffix == ".pak":
            path = path.with_suffix(".ucas")
        try:
            st = path.stat()
        except OSError:
            return False
        sig = android_sig.get(path.name, ())
        return ("ino", st.st_dev, st.st_ino) in sig or ("size", st.st_size) in sig
    stem = lambda p: Path(p).name[:6]
    # Android aliases outside Download are just extra links to the Android files.
    for item in [p for p in found if is_android(p)]:
        found.remove(item)
        if item.parent.resolve() != download.resolve():
            try:
                item.unlink()
            except OSError:
                pass
    # A real iOS version (supplied now or already installed) wins over Android;
    # a stadium that only exists as Android data is used as Android (user's choice).
    ios_stems = {stem(p) for p in found if p.suffix == ".ucas"}
    ios_stems |= {stem(p) for p in download.glob("pc30*_mobile_ios.ucas") if _stadium_name(p.name) and not is_android(p)}
    plan = [(item, item.name, "symlink" if item.parent.resolve() == (docs / "Download").resolve() else "move")
            for item in found]
    android_used = set()
    for a in android:
        if stem(a) not in ios_stems:
            plan.append((Path(a), Path(a).name.replace("_mobile_and", "_mobile_ios"), "link"))
            android_used.add(stem(a))
    if android_used:
        emit("stadium_android_used", stadiums=sorted(android_used))
    emit("stadium_candidates", files=[str(p) + " (" + str(p.stat().st_size) + ")" for p, _, _ in plan])
    for item, name, how in plan:
        target = download / name
        if target.exists() or target.is_symlink():
            try:
                if target.is_file() and (os.path.samefile(target, item)
                                         or (how == "move" and target.stat().st_size == item.stat().st_size)):
                    continue
            except OSError:
                pass
            if target.is_file() and not target.is_symlink() and target.stat().st_nlink > 1:
                target.unlink()          # another link (the Android original) still holds the data
            else:
                os.replace(target, target.with_name(target.name + ".previous-" + str(time.time_ns())))
        if how == "move":
            os.replace(item, target)
        elif how == "symlink":
            os.symlink(item, target)
        else:
            try:
                os.link(item, target)
            except OSError:
                shutil.copyfile(item, target)
        emit("stadium_imported", file=name, source=str(item), mode=how)
    cache_path = download / _STADIUM_CACHE
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    fresh = {}
    for item in sorted(download.iterdir()):
        if not _stadium_name(item.name) or not item.is_file():
            continue
        st = item.stat()
        old = cache.get(item.name) or {}
        if old.get("size") == st.st_size and old.get("mtime_ns") == st.st_mtime_ns and len(old.get("sha256", "")) == 64:
            fresh[item.name] = old
            continue
        with item.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        fresh[item.name] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
    temporary = cache_path.with_name(_STADIUM_CACHE + ".tmp")
    temporary.write_text(json.dumps(fresh, indent=2), encoding="utf-8")
    os.replace(temporary, cache_path)
    stems = sorted({n.split("_mobile_ios.")[0] for n in fresh})
    complete = [s for s in stems if all(s + "_mobile_ios." + e in fresh for e in ("pak", "ucas", "utoc"))]
    _write_stadium_version(download, fresh, complete, emit)
    emit("stadiums_ready", stadiums=complete)


def _write_stadium_version(download, fresh, complete, emit):
    """Download/version_stadium.bin: AddStadiumDlTask ends before hash check and Bind
    (mount) when this file is missing, so installed stadium packs are never used.
    It records the same name/size/hash/version that CMD_GET_STADIUM_DATA serves."""
    path = download / "version_stadium.bin"
    try:  # self-check of the cipher against the engine's own version.bin
        plain = _live_update_cipher((download / "version.bin").read_bytes())
        emit("live_update_cipher_check", ok=plain.lstrip()[:1] in (b"{", b"["), head=plain[:40].decode("latin-1"))
    except OSError:
        pass
    rows = [{"hash": fresh[name]["sha256"], "name": name, "size": fresh[name]["size"],
             "version": _STADIUM_VERSION}
            for stem in complete for name in (stem + "_mobile_ios." + e for e in ("pak", "ucas", "utoc"))]
    if not rows:
        if path.is_file():
            path.unlink()
            emit("stadium_version_removed")
        return
    body = _live_update_cipher((json.dumps({"data_list": rows}, separators=(",", ":")) + "\n").encode())
    try:
        if path.read_bytes() == body:
            return
    except OSError:
        pass
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(body)
    os.replace(temporary, path)
    emit("stadium_version_written", files=len(rows))


def _stadium_list():
    """CMD_GET_STADIUM_DATA: exactly the complete, hashed iOS stadium triples installed."""
    if _data_root is None:
        return []
    download = Path(_data_root) / "Download"
    try:
        cache = json.loads((download / _STADIUM_CACHE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for stem in sorted({n.split("_mobile_ios.")[0] for n in cache}):
        parts = [stem + "_mobile_ios." + e for e in ("pak", "ucas", "utoc")]
        rows = []
        for name in parts:
            record, path = cache.get(name), download / name
            if not record or not path.is_file() or path.stat().st_size != record["size"]:
                rows = []
                break
            rows.append({"name": name, "size": record["size"], "hash": record["sha256"],
                         "version": _STADIUM_VERSION, "changelist_number": 0})
        out += rows
    return out


def _rotate_commentary(root, original_documents, emit):
    """efootxi 25 Oct: Documents/BinhLuan/*.cpk are commentary packs (dt510_eng). Each launch links a random one
    (not the previous one) as <root>/Download/dt510_eng_mobile_all.cpk, so a session plays with one voice."""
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
    global _data_root
    _data_root = root
    from efootxi_resources import install, prepare_global, install_native_live
    def emit(kind, **value):
        event('resource-install.jsonl', event=kind, **value)
        print('EFOOTXI_DATA', kind, json.dumps(value, ensure_ascii=False), flush=True)
        try:
            import _efootxi_native
            if kind == 'native_base_restart_required':
                _efootxi_native.restart_required()
            total = value.get('total') or value.get('count') or 0
            done = value.get('downloaded') or value.get('index') or 0
            descriptions = {'download_begin': 'Đang kết nối tải data China', 'download_progress': 'Đang tải data China',
                'download_verified': 'Đã kiểm tra gói tải', 'extract_verified': 'Đang cài tài nguyên',
                'checking_base': 'Đang kiểm tra dữ liệu có sẵn', 'global_copy': 'Đang chuẩn bị data quốc tế',
                'native_base_copy': 'Đang chuẩn bị đồ họa iOS gốc', 'native_base_ready': 'Đồ họa iOS đã sẵn sàng',
                'native_base_unavailable': 'Chưa tìm thấy bộ đồ họa iOS khớp với phiên bản này',
                'native_base_restart_required': 'Đồ họa iOS đã chuẩn bị xong; mở lại game để áp dụng',
                'installed': 'Đã cài data China; đang thử khả năng tương thích iOS', 'already_installed': 'Data đã sẵn sàng'}
            detail = descriptions.get(kind, kind)
            if value.get('file'):
                detail += '\n' + value['file']
            if total and kind.startswith('download'):
                detail += '\n%.1f / %.1f MB' % (done / 1e6, total / 1e6)
            _efootxi_native.progress(detail, done / total if total else 0.0)
        except ImportError:
            pass
    try:
        if mode == 'china-data':
            result = install(_bundle, root, emit)
        else:
            result = prepare_global(original_documents, root, emit)
        try:
            import efx_import
            efx_import.collect(original_documents, root, emit, support=_support)
            _imported = efx_import.records(root)
        except Exception as error:
            _imported = {}
            event("python.jsonl", event="import_error", error=repr(error))
        install_native_live(_bundle, Path(root), emit, skip=set(_imported))
        if _imported:
            efx_import.link(root, _imported, emit)
            _native_live.update(_imported)
        if mode == 'china-data':
            from efootxi_native_base import install as install_native_base
            install_native_base(_bundle, original_documents, root, emit)
        sync_installed_version(root, _native_live, emit)
        try:
            pass  # commentary is selected once per match
        except Exception as error:
            event("python.jsonl", event="commentary_rotate_error", error=repr(error))
        try:
            _efx_no_ads(emit)
            _stage_stadiums(root, original_documents, emit)
        except Exception as error:
            event("python.jsonl", event="stadium_stage_error", error=repr(error))
        event('resource-install.jsonl', event='ready', mode=mode, result=result)
        return True
    except BaseException:
        details = traceback.format_exc()
        event('resource-install.jsonl', event='failed', mode=mode, traceback=details)
        print(details, file=sys.stderr, flush=True)
        raise


def _resource(path):
    relative = path.removeprefix("/livedata/")
    root = (_bundle / "livedata").resolve()
    if _data_root is not None:
        try:
            import efx_import
            if relative in efx_import.records(_data_root):
                root = (Path(_data_root) / "livedata").resolve()
        except Exception:
            pass
    p = (root / relative).resolve()
    if not p.is_relative_to(root):
        return 403, "text/plain", b"Invalid resource path"
    if not p.is_file():
        # The release also serves generated banners from its outputs folder.
        for directory in ("livedata", "outputs/efootball", "outputs/reference"):
            candidate = (Path(_gateway._root) / directory / relative).resolve()
            if candidate.is_relative_to((Path(_gateway._root) / directory).resolve()) and candidate.is_file():
                p = candidate
                break
    if not p.is_file():
        event("livedata.jsonl", event="missing", path=path)
        return 404, "text/plain", ("Missing resource: " + relative).encode()
    data = p.read_bytes()
    event("livedata.jsonl", event="served", path=path, actual=str(p), size=len(data), sha256=hashlib.sha256(data).hexdigest())
    mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "application/octet-stream"
    return 200, mime, data


_VIETNAMESE_EVENTS = [
    {
        "event_id": 90002,
        "event_name": "UEFA Champions League - Cúp C1 Châu Âu",
        "event_list_disp_name": "UEFA Champions League - Cúp C1 Châu Âu",
        "major_category": "SQUAD_CHALLENGE",
        "is_vs_user": "NO",
        "is_custom_team": "YES",
        "event_start_time": 0,
        "event_end_time": 2147483647,
        "event_panel_open_time": 0,
        "event_panel_close_time": 0,
        "match_entry": [],
        "is_nonsupport": "NO",
        "description_text": "Tranh cúp vô địch các câu lạc bộ châu Âu đỉnh cao.",
        "rule_detail_text": "",
        "is_championship_pro": "NO",
        "is_official_competition": "NO",
        "esports_mode_kind": "NONE",
        "is_in_esports_menu": "NO",
        "link_title_list": [],
        "link_url_list": [],
        "achievement_name_list": ["European Club Championship"],
        "is_local_gamerelay": "NO",
        "has_ranking": "NO",
        "fame_id_list": [],
        "collabo_kind": "NONE"
    },
    {
        "event_id": 90003,
        "event_name": "FIFA World Cup - Cúp Vô Địch Thế Giới",
        "event_list_disp_name": "FIFA World Cup - Cúp Vô Địch Thế Giới",
        "major_category": "SQUAD_CHALLENGE",
        "is_vs_user": "NO",
        "is_custom_team": "YES",
        "event_start_time": 0,
        "event_end_time": 2147483647,
        "event_panel_open_time": 0,
        "event_panel_close_time": 0,
        "match_entry": [],
        "is_nonsupport": "NO",
        "description_text": "Đại hội bóng đá thế giới - Cúp vô địch các đội tuyển quốc gia.",
        "rule_detail_text": "",
        "is_championship_pro": "NO",
        "is_official_competition": "NO",
        "esports_mode_kind": "NONE",
        "is_in_esports_menu": "NO",
        "link_title_list": [],
        "link_url_list": [],
        "achievement_name_list": ["World Cup Championship"],
        "is_local_gamerelay": "NO",
        "has_ranking": "NO",
        "fame_id_list": [],
        "collabo_kind": "NONE"
    },
    {
        "event_id": 90004,
        "event_name": "Legend All-Stars Challenge - Thách Đấu Huyền Thoại",
        "event_list_disp_name": "Legend All-Stars Challenge - Thách Đấu Huyền Thoại",
        "major_category": "SQUAD_CHALLENGE",
        "is_vs_user": "NO",
        "is_custom_team": "YES",
        "event_start_time": 0,
        "event_end_time": 2147483647,
        "event_panel_open_time": 0,
        "event_panel_close_time": 0,
        "match_entry": [],
        "is_nonsupport": "NO",
        "description_text": "Thử thách đỉnh cao cùng đội hình huyền thoại bóng đá thế giới.",
        "rule_detail_text": "",
        "is_championship_pro": "NO",
        "is_official_competition": "NO",
        "esports_mode_kind": "NONE",
        "is_in_esports_menu": "NO",
        "link_title_list": [],
        "link_url_list": [],
        "achievement_name_list": ["Legend Challenge"],
        "is_local_gamerelay": "NO",
        "has_ranking": "NO",
        "fame_id_list": [],
        "collabo_kind": "NONE"
    },
    {
        "event_id": 90005,
        "event_name": "European Super Derbies - Siêu Kinh Điển El Clásico",
        "event_list_disp_name": "European Super Derbies - Siêu Kinh Điển El Clásico",
        "major_category": "SQUAD_CHALLENGE",
        "is_vs_user": "NO",
        "is_custom_team": "YES",
        "event_start_time": 0,
        "event_end_time": 2147483647,
        "event_panel_open_time": 0,
        "event_panel_close_time": 0,
        "match_entry": [],
        "is_nonsupport": "NO",
        "description_text": "Các trận cầu siêu kinh điển rực lửa của bóng đá châu Âu.",
        "rule_detail_text": "",
        "is_championship_pro": "NO",
        "is_official_competition": "NO",
        "esports_mode_kind": "NONE",
        "is_in_esports_menu": "NO",
        "link_title_list": [],
        "link_url_list": [],
        "achievement_name_list": ["Super Derbies"],
        "is_local_gamerelay": "NO",
        "has_ranking": "NO",
        "fame_id_list": [],
        "collabo_kind": "NONE"
    },
    {
        "event_id": 100004,
        "event_name": "My League Sprint - Đua Tốc Độ & Thử Thách",
        "event_list_disp_name": "My League Sprint - Đua Tốc Độ & Thử Thách",
        "major_category": "SQUAD_CHALLENGE",
        "is_vs_user": "NO",
        "is_custom_team": "YES",
        "event_start_time": 0,
        "event_end_time": 2147483647,
        "event_panel_open_time": 0,
        "event_panel_close_time": 0,
        "match_entry": [],
        "is_nonsupport": "NO",
        "description_text": "Sự kiện đồng hành cùng mùa giải My League.",
        "rule_detail_text": "",
        "is_championship_pro": "NO",
        "is_official_competition": "NO",
        "esports_mode_kind": "NONE",
        "is_in_esports_menu": "NO",
        "link_title_list": [],
        "link_url_list": [],
        "achievement_name_list": ["My League Sprint"],
        "is_local_gamerelay": "NO",
        "has_ranking": "NO",
        "fame_id_list": [],
        "collabo_kind": "NONE"
    }
]


def _second_style(position, first):
    """Secondary (defensive) playing style when the card data leaves it 0.

    Same position rule as the original PES2027 iOS server (z27GetDefensiveStyle),
    which matches the captured official account (e.g. Messi RWF [14, 23]).
    """
    if position == 0:
        return 33 if first in (16, 17) else 16
    if position == 1 or first in (16, 17):
        return 33
    by_position = {2: 30, 3: 28, 4: 28, 5: 25, 6: 25, 7: 27, 8: 27, 9: 23, 10: 23, 11: 23, 12: 26, 13: 26}
    if position in by_position:
        return by_position[position]
    if first in (1, 2, 3, 13, 22):
        return 26
    if first in (4, 6, 10, 14, 18, 19):
        return 23
    if first in (7, 8, 9, 20):
        return 25
    if first in (11, 12, 15, 21):
        return 28
    return 27


def _fill_second_styles(value):
    """Keep the displayed play_style equal to what the match uses (params 61/62).

    28 Oct: this used to invent a secondary style from the position when slot 62 was 0
    (e.g. Sweeper GK on centre-backs). The match engine never saw that style, a panel choice
    of "-" could not be shown, and official cards mostly have no secondary style."""
    if isinstance(value, dict):
        style = value.get("play_style")
        params = value.get("parameters")
        if (isinstance(style, list) and len(style) == 2 and isinstance(params, list)
                and len(params) == 147 and all(type(params[i]) is int for i in (61, 62))):
            value["play_style"] = [params[61], params[62]]
        for item in value.values():
            if isinstance(item, (dict, list)):
                _fill_second_styles(item)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                _fill_second_styles(item)
    return value


_achievement_store = None


def _received_achievements():
    try:
        return set(json.loads(_achievement_store.read_text(encoding="utf-8")))
    except (AttributeError, OSError, ValueError, TypeError):
        return set()


def _remember_achievements(ids):
    if _achievement_store is None or not ids:
        return
    done = _received_achievements() | set(ids)
    temporary = _achievement_store.with_name(_achievement_store.name + ".tmp")
    temporary.write_text(json.dumps(sorted(done)), encoding="utf-8")
    os.replace(temporary, _achievement_store)


def _mark_received_sheets(sheets):
    """Targets come from a static template; claimed ones must stay claimed."""
    done = _received_achievements()
    for sheet in sheets if isinstance(sheets, list) else []:
        if not isinstance(sheet, dict):
            continue
        pending = 0
        for ach in sheet.get("achievement_list") or []:
            for item in ach.get("item") or [] if isinstance(ach, dict) else []:
                if not isinstance(item, dict):
                    continue
                if item.get("state") == "NOT_RECEIVED" and ach.get("achievement_id") in done:
                    item["state"] = "RECEIVED"
                    item["recieve_date"] = item.get("recieve_date") or int(time.time())
                pending += item.get("state") == "NOT_RECEIVED"
        if "not_received_num" in sheet:
            sheet["not_received_num"] = pending


def _receive_achievements(request, resp):
    """CMD_RECV_MYCLUB_ACHIEVEMENT: the gateway only acknowledged, and the client
    crashed/errored on the bare reply. Answer with the receive result lists and
    persist the claim. Template rewards are not granted (no backing data)."""
    infos = request.get("achievement_item_info_list") if isinstance(request, dict) else None
    ids = [i.get("achievement_id") for i in infos or [] if isinstance(i, dict) and i.get("achievement_id")]
    _remember_achievements(ids)
    resp.update({
        "result": "NOERR",
        "achievement_item_info_list": [],
        "receive_result_list": [{"achievement_id": i, "is_success": "YES", "rev_result": "NONE"} for i in ids],
        "fame_receive_result_list": [],
        "fame_notification_list": [],
        "achievement_notification": [],
        "is_expired_item_included": "NO",
    })
    event("python.jsonl", event="achievements_received", ids=ids)


def _placeholder_card(row):
    try:
        values = (row.get("playerinfo") or row)["parameters"][14:33]
    except (AttributeError, KeyError, TypeError):
        return False
    return len(values) == 19 and min(values) >= 95 and len(set(values)) <= 2


# x37d: modes with real-time windows (season/event/achievement/campaign phases) must never be "over".
# Captured templates (old_ipa_*.json) carry 2026 end dates that have since passed on the device clock.
_WINDOW_END_KEYS = frozenset((
    "event_end_time", "end_time", "buy_end_time", "phase_end_time", "league_phase_end_time",
    "event_panel_close_time", "season_end_time", "expiration_date", "close_time", "sale_end_time",
    "display_end_time", "receive_end_time", "period_end_time", "campaign_end_time", "entry_end_time",
    "event_close_time", "tour_end_time", "limit_time"))
_WINDOW_MIDS = frozenset(("CMD_LOGIN", "CMD_LOGINBACKUP"))
_WINDOW_PREFIXES = ("CMD_GET_EVENT", "CMD_GET_MAINMENU", "CMD_GET_CAMPAIGN", "CMD_GET_ACHIEVEMENT",
                    "CMD_GET_SEASON", "CMD_GET_TOUR", "CMD_GET_ML_EVENT", "CMD_GET_MYCLUB_MAINMENU",
                    "CMD_GET_SHOP", "CMD_GET_LEAGUE", "CMD_SET_EVENT_ENTER", "CMD_SET_SEASON_ENTER")
_WINDOW_FAR = 2082758400   # 2036-01-01


def _extend_time_windows(mid, resp):
    if not isinstance(mid, str) or not (mid in _WINDOW_MIDS or mid.startswith(_WINDOW_PREFIXES)):
        return 0
    soon = int(time.time()) + 7 * 86400
    fixed = [0]

    def walk(node, key=None):
        if isinstance(node, dict):
            if key == "gameplayer":      # card data (acquisition dates etc.) is not a time window
                return
            for k, v in node.items():
                if k in _WINDOW_END_KEYS and type(v) is int and 0 < v < soon:
                    node[k] = _WINDOW_FAR
                    fixed[0] += 1
                elif isinstance(v, (dict, list)):
                    walk(v, k)
        elif isinstance(node, list):
            for item in node:
                walk(item, key)
    walk(resp)
    return fixed[0]


def _adapt_ios_response(request, resp):
    if not isinstance(resp, dict):
        return resp
    _fill_second_styles(resp)
    mid = resp.get("msgid") or (request.get("msgid") if isinstance(request, dict) else None)

    if mid in ("CMD_GET_MAINMENU_INFO", "CMD_GET_MYCLUB_MAINMENU_INFO"):
        banners = resp.get("banner_list")
        if isinstance(banners, list) and banners:
            for idx, b in enumerate(banners):
                if not isinstance(b, dict):
                    continue
                name = urlsplit(b.get("banner_file_name", "")).path.rsplit("/", 1)[-1]
                if "players" in name or idx == 0:
                    b.update(announcement_type="AGENT", entity_id=91000,
                             title_text="Cầu thủ đặc biệt", description_text="Các pack và cầu thủ mới nhất",
                             note_text="efootxi · https://t.me/efootxi", is_popup="NO")
                else:
                    b.update(announcement_type="AGENT", entity_id=91001,
                             title_text="Huấn luyện viên & Siêu sao", description_text="Các huấn luyện viên và thẻ Big Time mới nhất",
                             note_text="efootxi · https://t.me/efootxi", is_popup="NO")
        try:
            import club_store as store
            import managed_card_pool
            import sqlite3
            root = getattr(_gateway, '_root', None)
            if root:
                db_path = Path(root) / "outputs/efootball/local-club.sqlite3"
                if db_path.is_file():
                    with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
                        agents = store.agents(conn)
                        by_id = {a.get("agent_id"): a for a in agents}
                        banner_aids = [91000, 91001]
                        banner_agents = [by_id[aid] for aid in banner_aids if aid in by_id]
                        if banner_agents:
                            decorated = managed_card_pool.decorate_agents(conn, banner_agents)
                            resp["agent_list"] = _manifest(decorated)
                        prices_str = store.get_meta(conn, "agent_price_list", "[]")
                        if prices_str:
                            all_prices = json.loads(prices_str)
                            resp["agent_price_list"] = [p for p in all_prices if p.get("agent_id") in banner_aids]
                        read_str = store.get_meta(conn, "efootxi_news_read_v1", "[]")
                        seen = set(json.loads(read_str)) if read_str else set()
                        if 140001 not in seen:
                            resp["is_news_popup"] = "YES"
                            try:
                                with sqlite3.connect(db_path) as wconn:
                                    seen.add(140001)
                                    store.set_meta(wconn, "efootxi_news_read_v1", json.dumps(sorted(seen)))
                                    wconn.commit()
                            except Exception:
                                pass
                        else:
                            resp["is_news_popup"] = "NO"
        except Exception as e:
            event("python.jsonl", event="banner_adapt_error", error=str(e))

    elif mid == "CMD_GET_MAILBOX_INFO":
        try:
            news_list = resp.get("news_list")
            if isinstance(news_list, list):
                if not any(n.get("news_id") == 140001 for n in news_list if isinstance(n, dict)):
                    import club_store as store
                    import sqlite3
                    seen = set()
                    root = getattr(_gateway, '_root', None)
                    if root:
                        db_path = Path(root) / "outputs/efootball/local-club.sqlite3"
                        if db_path.is_file():
                            with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
                                read_str = store.get_meta(conn, "efootxi_news_read_v1", "[]")
                                seen = set(json.loads(read_str)) if read_str else set()
                    notice_140001 = {
                        "news_id": 140001,
                        "title": "Thông báo bản quyền & Chuyển đổi iOS",
                        "date": 1792634400,
                        "body": "Bản quyền thuộc về Efootxi và Zero?? chỉ là người biên dịch nó sang iOS theo yêu cầu của member.",
                        "readFlag": "YES" if 140001 in seen else "NO",
                        "type": "NEWS_TYPE_GLOBAL",
                        "priority": 0,
                        "frequency_type": "ONCE_POPUP_ONLY",
                        "category": "NEWS_CATEGORY_IMPORTANT",
                        "banner_name": "",
                        "link_list": [],
                        "surveyFlag": "NO"
                    }
                    news_list.insert(0, notice_140001)
                    resp["result"] = "NOERR"
        except Exception as e:
            event("python.jsonl", event="mailbox_adapt_error", error=str(e))

    elif mid == "CMD_SET_NEWSLIST":
        try:
            supplied = request.get("news_list") if isinstance(request, dict) else None
            if isinstance(supplied, list) and 140001 in supplied:
                import club_store as store
                import sqlite3
                root = getattr(_gateway, '_root', None)
                if root:
                    db_path = Path(root) / "outputs/efootball/local-club.sqlite3"
                    if db_path.is_file():
                        with sqlite3.connect(db_path) as conn:
                            read_str = store.get_meta(conn, "efootxi_news_read_v1", "[]")
                            seen = set(json.loads(read_str)) if read_str else set()
                            seen.add(140001)
                            store.set_meta(conn, "efootxi_news_read_v1", json.dumps(sorted(seen)))
                            conn.commit()
            resp["result"] = "NOERR"
        except Exception as e:
            event("python.jsonl", event="news_ack_error", error=str(e))

    elif mid == "CMD_GET_STADIUM_DATA":
        resp["data_list"] = _stadium_list()
        resp["result"] = "NOERR"

    elif mid == "CMD_RECV_MYCLUB_ACHIEVEMENT":
        _receive_achievements(request, resp)

    elif mid == "CMD_BUY_MYCLUB_PACK":
        # commandautomake::CmdBuyMyclubPackResult::UnPackMsgPack reads only result,
        # coin_info, present_list, achievement_notification, fame_notification_list
        # and fameIdList. The gateway's added_present_items_list is never read, so
        # the client saw an empty pack ("no players").
        if isinstance(resp.get("added_present_items_list"), list) and "present_list" not in resp:
            resp["present_list"] = resp["added_present_items_list"]
        resp.setdefault("achievement_notification", [])
        resp.setdefault("fame_notification_list", [])

    elif mid == "CMD_GET_MYCLUB_SCOUT_PLAYERLIST":
        # Cards with no real data carry the 95-everywhere placeholder (GK, 116 OVR,
        # no face) and topped the "Cầu thủ Thường" list. Leave them out.
        rows = resp.get("gameplayer_list")
        if isinstance(rows, list):
            keep = [r for r in rows if not _placeholder_card(r)]
            dropped = len(rows) - len(keep)
            if dropped:
                resp["gameplayer_list"] = keep
                if isinstance(resp.get("gameplayer_list_total"), int):
                    resp["gameplayer_list_total"] = max(0, resp["gameplayer_list_total"] - dropped)

    elif mid == "CMD_GET_MAINMENU_MATCH_CREATIVE_INFO":
        try:
            creative_template_path = Path(__file__).with_name("old_ipa_creative_info.json")
            if creative_template_path.is_file():
                import copy
                c_data = json.loads(creative_template_path.read_text(encoding="utf-8"))
                for k in ("event_info_list", "league_division_info", "league_info", "analyst_main_info",
                          "ml_event_info", "sheet_list", "empty_slot_info_list", "season_root_info"):
                    # season_root_info carries the chosen My League team (gateway
                    # my_league.root_view); the template's team_id=0/65535 made the
                    # client open the team picker after every match. Division info is
                    # live gateway state too. Template only fills what is missing.
                    if k == "ml_event_info":
                        event("python.jsonl", event="creative_ml_event_info", gateway_keys=sorted((resp.get(k) or {}).keys())[:30] if isinstance(resp.get(k), dict) else str(type(resp.get(k))))
                        if isinstance(resp.get(k), dict):
                            resp[k]["event_id"] = 1030006
                            if not resp[k].get("banner_file_name"):
                                resp[k]["banner_file_name"] = "/banner/event/100004/89c1529a6c9a55511a98ad1a5560509983e6a030c3697741d73a9df30646979a"
                        continue
                    if k in ("season_root_info", "league_division_info", "league_info") and k in resp:
                        continue
                    if k in c_data:
                        resp[k] = copy.deepcopy(c_data[k])
                _mark_received_sheets(resp.get("sheet_list"))
                resp["result"] = "NOERR"
            else:
                far_future = 2147483647
                if isinstance(resp.get("event_info_list"), list):
                    for item in resp["event_info_list"]:
                        if isinstance(item, dict):
                            item["event_end_time"] = far_future
                            if "event_start_time" in item:
                                item["event_start_time"] = 0
                if isinstance(resp.get("ml_event_info"), dict):
                    resp["ml_event_info"]["event_end_time"] = far_future
                    resp["ml_event_info"]["event_panel_close_time"] = far_future
                if isinstance(resp.get("league_info"), dict):
                    resp["league_info"]["league_phase_end_time"] = far_future
        except Exception as e:
            event("python.jsonl", event="creative_adapt_error", error=str(e))

    elif mid in ("CMD_GET_EVENT_LIST_AND_LOG", "CMD_GET_EVENT_LIST_AND_INFO"):
        try:
            event_template_path = Path(__file__).with_name("old_ipa_event_list.json")
            if event_template_path.is_file():
                import copy
                t_data = json.loads(event_template_path.read_text(encoding="utf-8"))
                # efootxi 26 Oct: the native Master League is the gateway's own event 1030006 (category ML);
                # keep it, with its log, next to the captured Vietnamese event list.
                # x35: the efootxi 1.8 cups (UCL / World Cup / EURO, both phases) are gateway events too.
                _cup18 = {1120106, 1120107, 1120110, 1120111, 1120112, 1120113}
                _ml_events = [e for e in (resp.get("event_list") or []) if isinstance(e, dict)
                              and (e.get("event_id") == 1030006 or e.get("major_category") == "ML"
                                   or e.get("event_id") in _cup18)]
                for _mlev in _ml_events:
                    if not _mlev.get("banner_file_name"):
                        _mlev["banner_file_name"] = "/banner/event/100004/89c1529a6c9a55511a98ad1a5560509983e6a030c3697741d73a9df30646979a"
                        _mlev["announce_banner_file_name"] = _mlev["banner_file_name"]
                        _mlev["event_menu_banner_file_name"] = _mlev["banner_file_name"]
                _ml_ids = {e.get("event_id") for e in _ml_events}
                _ml_logs = [e for e in (resp.get("event_log_list") or []) if isinstance(e, dict) and e.get("event_id") in _ml_ids]
                resp["event_list"] = copy.deepcopy(t_data["event_list"])
                resp["event_log_list"] = copy.deepcopy(t_data["event_log_list"])
                _cup18_vi = {1120106: "C1 châu Âu - Vòng phân hạng", 1120107: "C1 châu Âu - Loại trực tiếp",
                             1120110: "World Cup - Vòng bảng", 1120111: "World Cup - Loại trực tiếp",
                             1120112: "EURO - Vòng bảng", 1120113: "EURO - Loại trực tiếp"}
                for _cev in _ml_events:
                    if _cev.get("event_id") in _cup18_vi:
                        _cev["event_name"] = _cev["event_list_disp_name"] = _cup18_vi[_cev["event_id"]]
                resp["event_list"] = [e for e in resp["event_list"] if e.get("event_id") not in _ml_ids and e.get("event_id") != 100004] + copy.deepcopy(_ml_events)
                resp["event_log_list"] = [e for e in resp["event_log_list"] if e.get("event_id") not in _ml_ids and e.get("event_id") != 100004] + copy.deepcopy(_ml_logs)
                event("python.jsonl", event="event_list_master_league", events=sorted(i for i in _ml_ids if i is not None),
                      logs=len(_ml_logs))
                resp["event_num"] = len(resp["event_list"])
                for k in ("sp_rate_list", "cpu_level_rate_list", "result_rate_list", "default_member",
                          "event_recommend_kind", "event_recommend_str", "event_recommend_info_type"):
                    if k in t_data:
                        resp[k] = copy.deepcopy(t_data[k])
                resp["result"] = "NOERR"
            else:
                far_future = 2147483647
                event_list = resp.get("event_list")
                if isinstance(event_list, list) and event_list:
                    for ev in event_list:
                        if isinstance(ev, dict):
                            ev["event_start_time"] = 0
                            ev["event_end_time"] = far_future
                            eid = ev.get("event_id")
                            matched = next((ve for ve in _VIETNAMESE_EVENTS if ve["event_id"] == eid), None)
                            if matched:
                                ev["event_name"] = matched["event_name"]
                                ev["event_list_disp_name"] = matched["event_list_disp_name"]
                                ev["description_text"] = matched["description_text"]
                else:
                    import copy
                    resp["event_list"] = copy.deepcopy(_VIETNAMESE_EVENTS)
                    resp["event_num"] = len(_VIETNAMESE_EVENTS)
                resp["result"] = "NOERR"
            try:
                target_form = _get_match_form()
                COND_MAP = {
                    'EXCELLENT': 'CONDITION_EXCELLENT',
                    'A': 'CONDITION_EXCELLENT',
                    'GOOD': 'CONDITION_GOOD',
                    'B': 'CONDITION_GOOD',
                    'NORMAL': 'CONDITION_NORMAL',
                    'C': 'CONDITION_NORMAL',
                    'BAD': 'CONDITION_BAD',
                    'D': 'CONDITION_BAD',
                    'TERRIBLE': 'CONDITION_TERRIBLE',
                    'E': 'CONDITION_TERRIBLE',
                }
                cond_val = COND_MAP.get(str(target_form).upper())
                if cond_val:
                    for ev in resp.get("event_list") or []:
                        if isinstance(ev, dict) and isinstance(ev.get("match_env"), dict):
                            ev["match_env"]["condition_home"] = cond_val
            except Exception:
                pass
        except Exception as e:
            event("python.jsonl", event="event_adapt_error", error=str(e))

    try:
        extended = _extend_time_windows(mid, resp)
        if extended:
            event("python.jsonl", event="time_windows_extended", msgid=mid, count=extended)
    except Exception as e:
        event("python.jsonl", event="time_windows_error", error=repr(e))
    return resp


def serve(method, path, body):
    global _serial
    with _lock:
        _serial += 1
        prefix = _session / "requests" / ("%06d" % _serial)
        prefix.with_suffix(".request.bin").write_bytes(body)
        start = time.monotonic()
        event("network.jsonl", event="begin", id=_serial, method=method, path=path, bytes=len(body))
        try:
            resource = _resource_path(path)
            if resource is not None:
                status, mime, response = _resource(resource)
            elif method.upper() in ("GET", "HEAD") and "GateInfo" not in path:
                status, mime, response = 404, "text/plain", b"Unknown local resource"
            else:
                import pes_msg
                if "GateInfo" in path:
                    response_dict = dict(result="NOERR", msgid="GATE_GET_INFO", server_time=time.strftime("%Y-%m-%d %H:%M:%S"),
                                         gate_url="https://127.0.0.1:8085/pes22/gate/", base_url="https://127.0.0.1:8085")
                    response = pes_msg.encode_response(response_dict)
                else:
                    request = pes_msg.decode_request(body)
                    write_json(prefix.with_suffix(".request.json"), request)
                    response = _gateway.handle(path, body)
                    response_dict = pes_msg.decode_response(response)
                    response_dict = _adapt_ios_response(request, response_dict)
                    response = pes_msg.encode_response(response_dict)
                write_json(prefix.with_suffix(".response.json"), response_dict)
                status, mime = 200, "application/x-msgpack"
            prefix.with_suffix(".response.bin").write_bytes(response)
            event("network.jsonl", event="end", id=_serial, status=status, bytes=len(response), seconds=time.monotonic()-start)
            return status, mime, response
        except BaseException:
            details = traceback.format_exc()
            prefix.with_suffix(".exception.txt").write_text(details, encoding="utf-8")
            print(details, file=sys.stderr, flush=True)
            event("network.jsonl", event="failed", id=_serial, seconds=time.monotonic()-start, traceback=details)
            raise
