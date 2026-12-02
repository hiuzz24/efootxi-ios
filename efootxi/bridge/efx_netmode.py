"""x37 single build: Friend Match over LAN (same Wi-Fi, built-in efootxi LAN) or Online (self-hosted server).

efootxi_online wraps efootxi_ios.serve and sends every room command to the server. In the single build that
must only happen when the player chose Online in the EFX tool; otherwise the LAN gateway answers them.
Mode file: <support>/efx-net-mode.json  {"mode": "lan" | "online"}. Takes effect at once.
x37f: default Online (self-hosted server) when this IPA carries online.json; the EFX tool can switch to LAN
or point Online at a player's own server (efootxi_online.set_server).
"""
from __future__ import annotations

import json
from pathlib import Path

MODES = ('lan', 'online')
_file = None
_online_ready = False


def _default():
    return 'online' if _online_ready else 'lan'


def mode():
    try:
        value = json.loads(_file.read_text(encoding='utf-8')).get('mode')
        return value if value in MODES and (value == 'lan' or _online_ready) else _default()
    except Exception:
        return _default()


def set_mode(value):
    if value not in MODES:
        raise ValueError('Chế độ không hợp lệ')
    if value == 'online' and not _online_ready:
        raise ValueError('Bản cài này chưa có cấu hình server online')
    _file.write_text(json.dumps(dict(mode=value)), encoding='utf-8')
    return mode()


def status():
    out = dict(mode=mode(), online_available=_online_ready)
    if _online_ready:
        try:
            import efootxi_online
            out.update(efootxi_online.server_status())
        except Exception as error:
            out['server_error'] = repr(error)[:120]
    return out


def install(module, bundle, support):
    global _file, _online_ready
    _file = Path(support) / 'efx-net-mode.json'
    local_serve = module.serve
    try:
        import efootxi_online
        _online_ready = bool(efootxi_online.install(module, bundle, support))
    except Exception as error:
        getattr(module, 'event', lambda *a, **k: None)('python.jsonl', event='online_install_error', error=repr(error))
        _online_ready = False
    online_serve = module.serve if _online_ready else local_serve

    def serve(method, path, body):
        if _online_ready and mode() == 'online':
            return online_serve(method, path, body)
        status, mime, data = local_serve(method, path, body)
        if _online_ready:
            try:
                efootxi_online.observe(method, path, body, status, mime, data)
            except Exception:
                pass
        return status, mime, data

    module.serve = serve
    getattr(module, 'event', lambda *a, **k: None)('python.jsonl', event='netmode_installed', **status())
    return status()
