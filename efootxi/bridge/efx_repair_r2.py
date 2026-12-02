"""Versioned native entry points: load this bundle's source, then attest data.

No save resets, migration bypasses, or fallback to an older repair release.
The original Python APIs own game behavior. This module controls where their
source comes from and verifies the CPK installed before entering the game.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types

BUILD = 'EFX-20261028-R2'
BUNDLE = Path(__file__).resolve().parent.parent
BRIDGE = BUNDLE / 'bridge'
TOOLS = BUNDLE / 'gateway-release/work/tools'
HAN_SHA256 = 'cd5ad0868c2b6876b053f803a02d58729b3a7d7dbba8a9d589218a428265719d'  # V18 CPK + HAN booster 777 (28 Oct)
_loaded = {}
_configured = False


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load_source(name, path, require_build=True):
    if name in _loaded:
        return _loaded[name]
    if not path.is_file():
        raise RuntimeError('R2 thiếu file trong ứng dụng: '+str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    module = types.ModuleType(name)
    module.__file__, module.__package__ = str(path), ''
    module.__spec__, module.__loader__ = spec, spec.loader
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        # Deliberately compile source bytes. Do not reuse a cached module or pyc.
        exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
        if require_build and getattr(module, 'REPAIR_BUILD', None) != BUILD:
            raise RuntimeError('R2 nạp nhầm phiên bản module: '+name)
    except BaseException:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise
    _loaded[name] = module
    return module


def backend():
    # These modules must be selected before embedded_gateway imports its tools.
    load_source('efootxi_livedata', BRIDGE/'efootxi_livedata.py')
    load_source('efootxi_form_ios', BRIDGE/'efootxi_form_ios.py')
    load_source('efootxi_resources', BRIDGE/'efootxi_resources.py')
    load_source('player_parameters', TOOLS/'player_parameters.py')
    # Keep the user's skill labels editable; no immutable hash/name mapping here.
    load_source('player_skills', TOOLS/'player_skills.py', require_build=False)
    return load_source('efootxi_ios', BRIDGE/'efootxi_ios.py')


def configure(bundle, support, session):
    global _configured
    if Path(bundle).resolve() != BUNDLE.resolve():
        raise RuntimeError('R2: đường dẫn bundle từ loader không khớp: '+str(bundle))
    manifest = json.loads((BUNDLE/'livedata/native-manifest.json').read_text(encoding='utf-8'))
    record = next((r for r in manifest if r['name'] == 'dt870_mobile_ios.cpk'), None)
    cpk = BUNDLE/'livedata/dt870_mobile_ios.cpk'
    expected_hash = record.get('sha256') if record else HAN_SHA256
    if not record or digest(cpk) != expected_hash:
        raise RuntimeError('R2: bộ CPK trong ứng dụng không đúng bản manifest.')
    api = backend()
    result = api.configure(bundle, support, session)
    _configured = True
    api.event('python.jsonl', event='repair_r2_loaded', build=BUILD,
              modules={name: {'path': mod.__file__, 'sha256': digest(Path(mod.__file__))}
                       for name, mod in _loaded.items()}, dt870_sha256=expected_hash)
    return result


def prepare_data(mode, root, original_documents):
    if not _configured:
        raise RuntimeError('R2: chưa hoàn tất khởi tạo bộ sửa.')
    api = backend()
    result = api.prepare_data(mode, root, original_documents)
    manifest = json.loads((BUNDLE/'livedata/native-manifest.json').read_text(encoding='utf-8'))
    record = next((r for r in manifest if r['name'] == 'dt870_mobile_ios.cpk'), None)
    expected_hash = record.get('sha256') if record else HAN_SHA256
    try:
        # x35: a verified manual data import may supply a newer dt870 (efx_import).
        import efx_import
        imported = efx_import.records(root).get('dt870_mobile_ios.cpk')
        if imported:
            expected_hash = imported['sha256']
    except ImportError:
        pass
    actual = {}
    for folder in ('livedata', 'cpk', 'Download'):
        path = Path(root)/folder/'dt870_mobile_ios.cpk'
        actual[folder] = digest(path)
    if any(value != expected_hash for value in actual.values()):
        raise RuntimeError('R2: CPK đang dùng còn khác bản manifest; chưa cho qua bước kiểm tra dữ liệu.')
    api.event('resource-install.jsonl', event='repair_r2_native_verified', build=BUILD,
              dt870_sha256=actual)
    return result


def serve(method, path, body):
    if not _configured:
        raise RuntimeError('R2: bộ sửa chưa được khởi tạo.')
    return backend().serve(method, path, body)


def dispatch(command, request_json='{}'):
    if not _configured:
        return json.dumps(dict(ok=False, error='R2 chưa sẵn sàng. Hãy chờ game khởi tạo xong.'),
                          ensure_ascii=False)
    panel = load_source('efootxi_panel_ios', BRIDGE/'efootxi_panel_ios.py')
    return panel.dispatch(command, request_json)
