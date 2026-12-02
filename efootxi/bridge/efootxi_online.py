"""PES - No Public (PRIVATE build only): Friend Match through a self-hosted server.

Only shipped inside Efootxi-Online-PRIVATE.ipa. The offline Efootxi IPA never contains this file or
efootxi/online.json, so it stays fully offline.

The local Efootxi gateway keeps answering myClub. Room / matching / TURN / match-progress commands are sent
unchanged (game encoding) to the server named in efootxi/online.json over HTTPS, with its self-signed
certificate pinned by SHA-256. Every phone runs the same local account id, so the server tells phones apart by a
random per-install id (X-Ziru-Uid) and maps it back to the game's own id (X-Pnp-Local-Uid) in its replies.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import random
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

ALWAYS = frozenset("""
CMD_CREATEJOIN_ROOM CMD_JOIN_ROOM CMD_GET_ROOM_INFO CMD_GET_ROOM_LIST CMD_LEAVE_ROOM CMD_SET_ROOM_MATCH_READY
CMD_UNSET_ROOM_MATCH_READY CMD_SET_ROOM_SETTINGS CMD_SET_ROOM_USER_ENTRY_SIDE CMD_SET_ROOM_USER_SQUAD_ENABLE
CMD_SET_ROOM_USER_COMMENT CMD_RETURN_ROOM CMD_KICK_ROOM_USER CMD_SEND_JOIN_ROOM_REQUEST CMD_GET_REQUESTED_JOIN_ROOM_INFO
CMD_ADD_ROOM_GUEST CMD_DELETE_ROOM_GUEST CMD_GET_COMMUNITY_ROOM_LIST CMD_SEND_JOIN_COMMUNITY_ROOM_REQUEST
CMD_WATCH_ROOM_CONNECTION CMD_GET_TURN_SERVER_LIST CMD_SEND_TURN_ADDRESS_DATA CMD_GET_TURN_ADDRESS_DATA
CMD_WATCH_TURN_ADDRESS_DATA CMD_GET_GAME_SESSION CMD_GET_SESSION_ID CMD_SEND_SESSION_ID CMD_SET_GAME_SESSION_CHECK_RES
CMD_GET_GAME_SESSION_CHECK_RES CMD_SEND_SESSION_FAILED_NOTICE CMD_MATCH_SETTINGS""".split())
# Also used by offline matches: online only while this phone is in an online room.
IN_ROOM = frozenset("""
CMD_CHANGE_GAMEPHASE CMD_ADD_SCORE CMD_ADD_FOUL CMD_SET_GAME_RESULT CMD_GET_GAME_RESULT CMD_CHECK_GAME_RESULT
CMD_ALIGN_PROGRESS CMD_START_MATCHING CMD_GET_MATCHING_RESULT CMD_CANCEL_MATCHING CMD_SET_MATCHING_OPTION
CMD_GET_USER_SQUAD CMD_START_MATCH""".split())
# Before these the phone uploads its squad so the opponent can load it (CMD_GET_USER_SQUAD).
SNAPSHOT_BEFORE = frozenset(("CMD_CREATEJOIN_ROOM", "CMD_JOIN_ROOM", "CMD_SET_ROOM_MATCH_READY", "CMD_START_MATCHING"))

_cfg = None
_host = None
_bundle_cfg = None          # efootxi/online.json (self-hosted server, read-only in the IPA)
_server_file = None         # <support>/efx-online-server.json  (x37f: AWS default or a player's own server)
_identity = {}
_login = {}           # last local CMD_LOGIN response: pes_user_info + entry_info
_in_room = False
_lock = threading.Lock()
_event = lambda *a, **k: None
_pes_msg = None


def _load(bundle: Path, support: Path):
    global _bundle_cfg, _server_file
    path = bundle / "online.json"
    if not path.is_file():
        return False
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if not cfg.get("enabled", True) or not cfg.get("server") or not cfg.get("cert_sha256"):
        return False
    _bundle_cfg = cfg
    _server_file = support / "efx-online-server.json"
    _apply_choice()
    store = support / "pes-no-public-identity.json"
    try:
        _identity.update(json.loads(store.read_text()))
    except Exception:
        _identity["uid"] = random.randint(1_000_000_000, 1_999_999_999)
        store.write_text(json.dumps(_identity))
    return True


def normalize_server(value):
    """'1.2.3.4:8443', 'host.example:9000' or 'https://host:port' -> 'https://host:port'."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("Nhập địa chỉ server, ví dụ 1.2.3.4:8443")
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    if parts.scheme != "https" or not parts.hostname or (parts.path not in ("", "/")):
        raise ValueError("Địa chỉ server không hợp lệ (dạng 1.2.3.4:8443)")
    try:
        port = parts.port or 443
    except ValueError:
        raise ValueError("Cổng server không hợp lệ") from None
    if not all(c.isascii() and (c.isalnum() or c in ".-:") for c in parts.hostname):
        raise ValueError("Địa chỉ server không hợp lệ (dạng 1.2.3.4:8443)")
    if not 1 <= port <= 65535:
        raise ValueError("Cổng server không hợp lệ")
    host = parts.hostname if ":" not in parts.hostname else "[%s]" % parts.hostname
    return "https://%s:%d" % (host, port)


def _choice():
    try:
        value = json.loads(_server_file.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _apply_choice():
    """AWS (online.json) unless the player saved their own server in the EFX tool."""
    global _cfg, _host
    choice = _choice()
    cfg = dict(_bundle_cfg or {})
    if choice.get("use") == "custom" and choice.get("server"):
        cfg = {"server": choice["server"], "token": choice.get("token", ""),
               "cert_sha256": (choice.get("cert_sha256") or "").lower(), "custom": True,
               "stun_host": choice.get("stun_host") or urlsplit(choice["server"]).hostname,
               "stun_port": int(choice.get("stun_port") or 3478)}
    _cfg, _host = cfg, urlsplit(cfg["server"])
    return cfg


def server_status():
    choice = _choice()
    custom = choice.get("server") or ""
    return {"use": "custom" if choice.get("use") == "custom" and custom else "aws",
            "aws": "%s:%s" % (urlsplit(_bundle_cfg["server"]).hostname, urlsplit(_bundle_cfg["server"]).port or 443)
                   if _bundle_cfg else "",
            "custom_server": custom.replace("https://", ""), "custom_token_set": bool(choice.get("token")),
            "custom_pinned": bool(choice.get("cert_sha256"))}


def set_server(use, server="", token=None, cert_sha256=None):
    choice = _choice()
    if use == "aws":
        choice["use"] = "aws"
    elif use == "custom":
        address = normalize_server(server or choice.get("server"))
        if address != choice.get("server"):
            choice.pop("cert_sha256", None)        # a new server gets pinned again on first contact
        choice.update(use="custom", server=address)
        if token is not None:
            choice["token"] = str(token).strip()
        if cert_sha256:
            pin = str(cert_sha256).strip().lower().replace(":", "")
            if len(pin) != 64 or any(c not in "0123456789abcdef" for c in pin):
                raise ValueError("Mã SHA-256 chứng chỉ phải có 64 ký tự hex")
            choice["cert_sha256"] = pin
    else:
        raise ValueError("Chọn server AWS hoặc server tùy chỉnh")
    _server_file.write_text(json.dumps(choice), encoding="utf-8")
    _apply_choice()
    _event("online.jsonl", event="server_selected", use=choice["use"], server=_host.hostname, port=_host.port)
    return server_status()


def _check_pin(der):
    """Pinned SHA-256; a custom server without a pin is trusted on first use and pinned from then on."""
    digest = hashlib.sha256(der or b"").hexdigest()
    pin = (_cfg.get("cert_sha256") or "").lower()
    if not pin and _cfg.get("custom"):
        choice = _choice()
        choice["cert_sha256"] = digest
        _server_file.write_text(json.dumps(choice), encoding="utf-8")
        _cfg["cert_sha256"] = digest
        _event("online.jsonl", event="custom_server_pinned", server=_host.hostname)
        return
    if digest != pin:
        raise ssl.SSLError("server certificate does not match the pinned SHA-256")


def health(timeout=8):
    """GET /health on the selected server (same pin rule). Returns ok, ms, detail."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    start = time.monotonic()
    conn = http.client.HTTPSConnection(_host.hostname, _host.port or 443, timeout=timeout, context=ctx)
    try:
        conn.connect()
        _check_pin(conn.sock.getpeercert(binary_form=True))
        conn.request("GET", "/health", headers={"X-Ziru-Token": _cfg.get("token", "")})
        resp = conn.getresponse()
        body = resp.read(300).decode("utf-8", "replace")
        return {"ok": resp.status == 200, "ms": round((time.monotonic() - start) * 1000),
                "detail": "HTTP %d %s" % (resp.status, body[:120])}
    except Exception as error:
        return {"ok": False, "ms": round((time.monotonic() - start) * 1000), "detail": repr(error)[:200]}
    finally:
        conn.close()


def observe(method, path, body, status, mime, data):
    """x37f: LAN mode still learns the account id and squad, so switching to Online needs no restart."""
    if status == 200 and mime == "application/x-msgpack" and "/gate/gate_" in path and _pes_msg is not None:
        try:
            if path.endswith("gate_CMD_LOGIN.php"):
                _learn({}, _pes_msg.decode_response(data))
            elif "SQUAD" in path:
                _learn(_pes_msg.decode_request(body), {})
        except Exception:
            pass


def _post(cmd: str, body: bytes, local_uid: int):
    """One HTTPS POST to the server; the certificate must match the pinned SHA-256."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE   # self-signed; trust comes from the pin below
    conn = http.client.HTTPSConnection(_host.hostname, _host.port or 443, timeout=12, context=ctx)
    try:
        conn.connect()
        _check_pin(conn.sock.getpeercert(binary_form=True))
        name = _cfg.get("name") or _identity.get("name") or ("Player%04d" % (_identity["uid"] % 10000))
        conn.request("POST", "/pes22/gate/gate_%s.php" % cmd, body, {
            "Content-Type": "application/x-msgpack", "X-Ziru-Uid": str(_identity["uid"]), "X-Ziru-Name": quote(name),
            "X-Ziru-Ver": "pnp-1", "X-Ziru-Platform": "IOS", "X-Ziru-Token": _cfg.get("token", ""),
            "X-Pnp-Local-Uid": str(local_uid)})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, resp.getheader("X-Ziru-In-Room"), data
    finally:
        conn.close()


def _snapshot():
    """team_data / squad_data / coach_list / player_list of the main squad, from the last local CMD_LOGIN."""
    entry = _login.get("entry_info") or {}
    user = _login.get("pes_user_info") or {}
    squads = entry.get("squad_list") or []
    main = entry.get("main_squad_id")
    squad = next((s for s in squads if s.get("squad_id") == main), squads[0] if squads else None)
    if not squad or not isinstance(squad.get("squad_data"), dict):
        return None
    data = squad["squad_data"]
    ids = {json.dumps(p.get("gameplayer_id"), sort_keys=True) for p in data.get("player_list") or [] if isinstance(p, dict)}
    players = [p for p in entry.get("gameplayer_list") or [] if json.dumps(p.get("gameplayer_id"), sort_keys=True) in ids]
    blob = json.dumps(data)
    coaches = [c for c in entry.get("coach_list") or []
               if any(str(v) in blob for k, v in c.items() if k in ("coach_id", "id", "serial") and v)]
    team = {k: user[k] for k in ("team_name", "team_name_short", "base_team_id", "base_team_license", "national",
                                  "user_name", "home_town_name", "home_stadium_name", "team_power") if k in user}
    return {"msgid": "PNP_SET_SQUAD", "rqid": 0, "team_data": team, "squad_data": data,
            "coach_list": coaches, "player_list": players}


def _learn(request: dict, response: dict):
    """Keep the local account id/name and the latest squad from local traffic (never sent anywhere else)."""
    mid = (response or {}).get("msgid") or (request or {}).get("msgid")
    if mid == "CMD_LOGIN" and isinstance(response, dict):
        _login["pes_user_info"] = response.get("pes_user_info") or {}
        _login["entry_info"] = response.get("entry_info") or {}
        uid = _login["pes_user_info"].get("user_id")
        if isinstance(uid, int) and uid > 0:
            _identity["local_uid"] = uid
        if _login["pes_user_info"].get("user_name"):
            _identity["name"] = _login["pes_user_info"]["user_name"]
    elif isinstance(request, dict) and isinstance(request.get("squad_data"), dict) and _login.get("entry_info"):
        sid = request.get("squad_id", _login["entry_info"].get("main_squad_id"))
        for s in _login["entry_info"].get("squad_list") or []:
            if s.get("squad_id") == sid:
                s["squad_data"] = request["squad_data"]


def _forward(cmd: str, request: dict, body: bytes):
    global _in_room
    local_uid = _identity.get("local_uid") or request.get("user_id") or 0
    if not local_uid:
        raise RuntimeError("online: local account id unknown (log in first)")
    if cmd in SNAPSHOT_BEFORE:
        snap = _snapshot()
        if snap:
            try:
                _post("PNP_SET_SQUAD", _pes_msg.encode_request(snap), local_uid)
            except Exception as error:
                _event("online.jsonl", event="snapshot_failed", error=repr(error))
    start = time.monotonic()
    status, in_room, data = _post(cmd, body, local_uid)
    if in_room in ("YES", "NO"):
        _in_room = in_room == "YES"
    _event("online.jsonl", event="forward", cmd=cmd, status=status, bytes=len(data), in_room=_in_room,
           ms=round((time.monotonic() - start) * 1000))
    if status != 200:
        raise RuntimeError("online server HTTP %d for %s" % (status, cmd))
    return data


def _own_relays(data):
    """The relay quality check must not ping Konami's relays: point every region at our own server."""
    try:
        resp = _pes_msg.decode_response(data)
        own = "%s:%d" % (_cfg.get("stun_host") or _host.hostname, int(_cfg.get("stun_port") or 3478))
        for item in resp.get("quality_check_data_list") or []:
            if isinstance(item, dict) and "address" in item:
                item["address"] = own
        _event("online.jsonl", event="relay_list_rewritten", address=own,
               regions=len(resp.get("quality_check_data_list") or []))
        return _pes_msg.encode_response(resp)
    except Exception as error:
        _event("online.jsonl", event="relay_list_failed", error=repr(error))
        return data


_trace_n = 0


def _trace(module, cmd, request, data):
    """Keep the decoded online request/response next to the session logs (online-requests/NNNN-CMD.json)."""
    global _trace_n
    try:
        folder = Path(getattr(module, "_session")) / "online-requests"
        folder.mkdir(exist_ok=True)
        _trace_n += 1
        resp = _pes_msg.decode_response(data)
        (folder / ("%04d-%s.json" % (_trace_n, cmd))).write_text(
            json.dumps({"cmd": cmd, "request": request, "response": resp}, ensure_ascii=False, default=repr, indent=1),
            encoding="utf-8")
    except Exception as error:
        _event("online.jsonl", event="trace_failed", cmd=cmd, error=repr(error))


def install(module, bundle, support):
    """Wrap efootxi_ios.serve: online commands go to the server (outside the gateway lock), the rest stay local."""
    global _event, _pes_msg
    if not _load(Path(bundle), Path(support)):
        return False
    _event = getattr(module, "event", _event)
    import pes_msg
    _pes_msg = pes_msg
    local_serve = module.serve

    def serve(method, path, body):
        if method.upper() == "POST" and "/gate/gate_" in path:
            cmd = path.rsplit("/", 1)[-1][5:-4] if path.endswith(".php") else ""
            if cmd in ALWAYS or (_in_room and cmd in IN_ROOM):
                try:
                    request = pes_msg.decode_request(body)
                except Exception:
                    request = {}
                try:
                    data = _forward(request.get("msgid") or cmd, request, body)
                    _trace(module, cmd, request, data)
                    return 200, "application/x-msgpack", data
                except Exception as error:
                    _event("online.jsonl", event="forward_failed", cmd=cmd, error=repr(error))
                    msg = {"msgid": request.get("msgid") or cmd, "result": "ERR_NETWORK"}
                    if "rqid" in request:
                        msg["rqid"] = request["rqid"]
                    return 200, "application/x-msgpack", pes_msg.encode_response(msg)
        status, mime, data = local_serve(method, path, body)
        if status == 200 and path.endswith("gate_CMD_GET_GAMERELAY_QUALITYCHECK_LIST.php"):
            data = _own_relays(data)
        if status == 200 and mime == "application/x-msgpack" and "/gate/gate_" in path:
            try:   # only CMD_LOGIN responses are decoded a second time (they carry the squad and account id)
                if path.endswith("gate_CMD_LOGIN.php"):
                    _learn({}, pes_msg.decode_response(data))
                elif "SQUAD" in path:
                    _learn(pes_msg.decode_request(body), {})
            except Exception:
                pass
        return status, mime, data

    module.serve = serve
    _event("online.jsonl", event="installed", server=_host.hostname, port=_host.port, uid=_identity["uid"])
    return True
