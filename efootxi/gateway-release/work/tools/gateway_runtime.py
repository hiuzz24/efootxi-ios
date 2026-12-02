"""Keep Python live-data URLs on the same dynamically bound Java listener."""
import functools
import json
import os
import sys
import re
import threading
import time
from pathlib import Path
import offline_legal

FEEDBACK_FILE = Path(__file__).resolve().parents[2] / 'outputs/efootball/startup-network-feedback.json'
_feedback_enabled = False
_feedback_lock = threading.RLock()
_feedback_events = None
_feedback_incomplete = False
FEEDBACK_COMMANDS = frozenset(('CMD_GET_SERVER_ENV', 'CMD_GET_USER_EULA_INFO',
    'CMD_SET_USER_EULA_INFO', 'CMD_GET_COUNTRY_LIST', 'CMD_GET_AGE_GATE_REQUIREMENTS',
    'CMD_GET_MAINMENU_INFO', 'CMD_GET_MYCLUB_MAINMENU_INFO', 'CMD_GET_GAME_CONFIG',
    'CMD_GET_PRODUCT_LIST', 'CMD_SET_TRACKRECORD'))


def _startup_command(command):
    return command in FEEDBACK_COMMANDS or isinstance(command, str) and command.startswith(('CMD_LOGIN', 'CMD_AUTH'))


def _sprint_market(command):
    return isinstance(command, str) and command.startswith('CMD_GET_ML_EVENT_MARKET_')


def _trace_command(command):
    return _startup_command(command) or _sprint_market(command) or command == 'CMD_GET_ML_EVENT_INFO'


def _label(value, fallback='UNRESOLVED'):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_]{1,96}', value) else fallback


def _feedback(phase, *, command='', result='', error_type='', elapsed_ms=0,
              request_bytes=0, response_bytes=0, market_rows=None, market_total=None):
    """A bounded metadata-only trace. Diagnostic failures never affect gameplay."""
    global _feedback_events, _feedback_incomplete
    if not _feedback_enabled:
        return
    try:
        with _feedback_lock:
            if _feedback_events is None:
                _feedback_events = []
                if FEEDBACK_FILE.is_file() and FEEDBACK_FILE.stat().st_size <= 32768:
                    previous = json.loads(FEEDBACK_FILE.read_text('utf-8'))
                    if previous.get('schema') == 1 and isinstance(previous.get('events'), list):
                        # Old text is not copied: accept only our closed metadata fields.
                        for row in previous['events'][-31:]:
                            if not isinstance(row, dict):
                                continue
                            safe = {k: _label(row[k]) for k in ('phase', 'command', 'result', 'error_type')
                                    if k in row and isinstance(row[k], str) and row[k]}
                            safe.update({k: max(0, min(row[k], 2**31-1)) for k in
                                         ('elapsed_ms', 'request_bytes', 'response_bytes', 'market_rows', 'market_total')
                                         if type(row.get(k)) is int})
                            if safe.get('phase'):
                                _feedback_events.append(safe)
            if phase == 'received':
                _feedback_incomplete = True
            elif phase in ('encoded', 'transport_error'):
                _feedback_incomplete = False
            row = dict(phase=_label(phase), command=_label(command))
            for key, value in (('result', result), ('error_type', error_type)):
                if value:
                    row[key] = _label(value)
            row.update(elapsed_ms=max(0, min(int(elapsed_ms), 2**31-1)),
                       request_bytes=max(0, min(int(request_bytes), 2**31-1)),
                       response_bytes=max(0, min(int(response_bytes), 2**31-1)))
            for key, value in (('market_rows', market_rows), ('market_total', market_total)):
                if type(value) is int and 0 <= value < 2**31:
                    row[key] = value
            _feedback_events = (_feedback_events + [row])[-32:]
            data = json.dumps(dict(schema=1, events=_feedback_events,
                                   incomplete=_feedback_incomplete), separators=(',', ':'))
            FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
            temporary = FEEDBACK_FILE.with_suffix('.json.tmp')
            temporary.write_text(data, encoding='utf-8')
            os.replace(temporary, FEEDBACK_FILE)
    except Exception:
        pass


def feedback_logic(command, response=None, error=None, *, elapsed_ms=0):
    result = response.get('result', '') if isinstance(response, dict) else ''
    if _feedback_enabled and (_trace_command(command) or error is not None or result not in ('', 'NOERR')):
        market_rows = market_total = None
        if _sprint_market(command) and isinstance(response, dict):
            field, total = ('market_coach_list', 'marketcoach_list_total') if command.endswith('COACHLIST') else (
                'gameplayer_list', 'gameplayer_list_total')
            rows = response.get(field)
            market_rows = len(rows) if isinstance(rows, list) else None
            market_total = response.get(total)
        _feedback('logic_error' if error is not None else 'logic_return', command=command,
                  result=result,
                  error_type=type(error).__name__ if error is not None else (
                      response.get('cup_error', '') if isinstance(response, dict) else ''),
                  elapsed_ms=elapsed_ms,
                  market_rows=market_rows, market_total=market_total)


def feedback_lan_failure(command, label):
    _feedback('lan_rendezvous_failure', command=command, error_type=label)


def _install_request_feedback(module):
    global _feedback_enabled
    original = getattr(module, 'handle', None)
    if not callable(original) or getattr(original, '_efootxi_feedback', False):
        return
    @functools.wraps(original)
    def handle(path, body):
        match = re.search(r'(?:^|/)(?:gate_)?(CMD_[A-Z0-9_]{1,92})(?:\.php)?(?:[/?]|$)', path) if isinstance(path, str) else None
        command = match[1] if match else ''
        track = not command or _trace_command(command)
        began = time.monotonic()
        try:
            request_size = len(body)
        except Exception:
            request_size = 0
        if track:
            _feedback('received', command=command, request_bytes=request_size)
        try:
            response = original(path, body)
        except Exception as error:
            _feedback('transport_error', command=command, error_type=type(error).__name__,
                      elapsed_ms=int((time.monotonic()-began)*1000))
            raise
        if track:
            _feedback('encoded', command=command, response_bytes=len(response) if isinstance(response, (bytes, bytearray)) else 0,
                      elapsed_ms=int((time.monotonic()-began)*1000))
        return response
    handle._efootxi_feedback = True
    module.handle = handle
    _feedback_enabled = True


def _android_port():
    from java import jclass
    port = int(jclass('org.efootballrevival.bootstrap.GatewayGuard').port())
    if not 1 <= port <= 65535:
        raise RuntimeError('local gateway listener is not ready')
    return port


def rewrite_live_urls(value, port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('invalid local listener port')
    if isinstance(value, dict):
        result = {key: rewrite_live_urls(item, port) for key, item in value.items()}
        banner = result.get('banner_file_name')
        if isinstance(banner, str) and re.fullmatch(
                r'/livedata/efootxi-home-(?:players|coaches|editor|indicators|diy|skills|trending|boosters|search|plans|stadium|shop|kits|patches|fps|cups|links|lan)\.jpg\?rev=[0-9a-f]{16}', banner):
            result['banner_file_name'] = 'http://127.0.0.1:' + str(port) + banner
        # Competition image fields are native CDN-relative names. Its loader
        # prepends /prd; a complete URL becomes /prdhttp://127.0.0.1:... and
        # cannot reach the JPEG. Keep these values relative so DEX7 can
        # serve each of the six revisioned cup images through its file route.
        if isinstance(result.get('livedata_list'), list):
            for item in result['livedata_list']:
                if isinstance(item, dict) and item.get('name'):
                    item['url'] = 'http://127.0.0.1:' + str(port) + '/livedata/' + Path(item['name']).name
        return offline_legal.rewrite(result, port)
    if isinstance(value, list):
        return [rewrite_live_urls(item, port) for item in value]
    return value


def install(module=None, port_reader=None):
    """Called after save migration, before the first game request.

    The upstream bridge's recursive live-data transformation is retained
    with a listener-derived prefix. This mirrors the shipped Python 3.12 bytecode
    (_local_urls), while resolving the port only once per response. Host-side seed
    construction has no embedded_gateway module and installs no Android hook.
    """
    module = module if module is not None else sys.modules.get('embedded_gateway')
    if module is None:
        return False
    original = getattr(module, '_local_urls', None)
    if not callable(original):
        raise RuntimeError('embedded bridge live-data entry missing')
    if getattr(original, '_efootxi_dynamic_port', False):
        _install_request_feedback(module)
        return False
    reader = port_reader or _android_port
    @functools.wraps(original)
    def local_urls(value):
        return rewrite_live_urls(value, reader())
    local_urls._efootxi_dynamic_port = True
    module._local_urls = local_urls
    _install_request_feedback(module)
    return True
