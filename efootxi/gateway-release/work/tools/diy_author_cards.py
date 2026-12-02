"""Register reviewed author cards once their assembled native data is installed."""
from __future__ import annotations

from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re

import diy_cards as diy
import player_parameters
from selected_weekly import validate_definition


DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-diy-author-cards.json.gz'
BACKUP_REVISION = 'diy-authors-20261120'
SCHEMA = 'reviewed-author-diy-cards-v1'
CPK = 'dt870_mobile_and.cpk'
# The Beckham follow-up adds one official card and preserves every existing DIY row.
ADDITIVE_CPK_UPDATES = {
    '4bd36f00c267fa7528e99ad095d63b83cd9a49ac892501f96089616f3c836a73':
        '3489d7cc5009d8c7f337ffc22c0f6bce3ec271f960c05f3c6da407a9e2dcbeb9',
}
RESOURCE_NAME = re.compile(r'(?:pc[0-9]{4}_mobile_and\.(?:pak|utoc|ucas)|dt870_mobile_and\.cpk)')
CLASSES = {80: ('EPIC', 5), 81: ('BIG_TIME', 6)}


def validate_data(data):
    if (not isinstance(data, dict) or data.get('schema') != 1 or data.get('kind') != SCHEMA
            or data.get('revision') != diy.revision(data)
            or not isinstance(data.get('pack_key'), str)
            or not re.fullmatch(r'diy-author-[0-9]{8}-v[1-9][0-9]*', data['pack_key'])
            or not isinstance(data.get('cards'), dict) or not 1 <= len(data['cards']) <= 300):
        raise ValueError('Invalid authored DIY admission')
    resources = data.get('resources')
    if (not isinstance(resources, dict) or CPK not in resources
            or any(not isinstance(name, str) or not RESOURCE_NAME.fullmatch(name) or not diy._sha(sha)
                   for name, sha in resources.items())):
        raise ValueError('Invalid authored DIY resource hashes')
    for cid, row in data['cards'].items():
        if (not isinstance(cid, str) or not re.fullmatch('[1-9][0-9]{0,18}', cid)
                or not 0 < int(cid) < 2**63 or not isinstance(row, dict)):
            raise ValueError('Invalid authored DIY card identity')
        native_class = (int(cid) >> 40) & 255
        family, card_type = CLASSES.get(native_class, (None, None))
        if (card_type is None or row.get('native_card_type') != card_type
                or row.get('person_id') != (int(cid) & diy.PERSON_ID_MASK)
                or not row.get('person_id') or not diy._sha(row.get('source_sha256'))
                or not diy._sha(row.get('native_record_sha256'))
                or (row.get('evidence') or {}).get('source_sha256') != row['source_sha256']):
            raise ValueError('Invalid reviewed author card provenance: ' + cid)
        validate_definition(cid, row, 'Epic', family)
    return data


@lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():
        return None
    with gzip.open(DATA_FILE, 'rb') as stream:
        raw = stream.read(diy.MAX_BYTES + 1)
    if len(raw) > diy.MAX_BYTES:
        raise ValueError('Authored DIY admission exceeds the manifest size limit')
    return validate_data(json.loads(raw))


def client_downloads():
    from java import jclass

    app = jclass('android.app.ActivityThread').currentApplication()
    return Path(str(app.getFilesDir().getAbsolutePath())) / 'Download'


@lru_cache(maxsize=128)
def _file_sha(path, inode, modified, size):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def compatible_cpk(actual, expected):
    return actual == expected or ADDITIVE_CPK_UPDATES.get(expected) == actual


def resources_ready(data):
    try:
        download = client_downloads()
        for name, expected in data['resources'].items():
            path = download / name
            stat = path.stat()
            actual = _file_sha(path, stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if not (compatible_cpk(actual, expected) if name == CPK else actual == expected):
                return False
    except (ImportError, AttributeError, OSError):
        return _ios_import_ready(data)
    return True


def _ios_import_ready(data):
    """iOS (x35): there is no Android Download folder. The manual data import records the exact Android
    files its iOS packs and dt870 were converted from; the authored cards are ready when those match."""
    import os
    path = os.environ.get('EFX_IMPORT_MANIFEST')
    if not path:
        return False
    try:
        sources = json.loads(Path(path).read_text(encoding='utf-8')).get('android_sources') or {}
    except (OSError, ValueError):
        return False
    for name, expected in data['resources'].items():
        actual = sources.get(name)
        if not (compatible_cpk(actual, expected) if name == CPK else actual == expected):
            return False
    return True


def registered(conn, data):
    return diy._table(conn, 'efootxi_diy_versions') and conn.execute(
        'SELECT 1 FROM efootxi_diy_versions WHERE revision=?',
        (data['revision'],)).fetchone() is not None


def is_reserved_id(card_id):
    data = load_data()
    return data is not None and str(card_id) in data['cards']


def pending(conn):
    data = load_data()
    return data is not None and not registered(conn, data) and resources_ready(data)


def install(conn):
    data = load_data()
    if data is None:
        return dict(available=False, already_applied=True, inserted=0, gifted=0)
    if registered(conn, data):
        return dict(available=True, already_applied=True, inserted=0, gifted=0)
    if not resources_ready(data):
        return dict(available=False, already_applied=False, inserted=0, gifted=0)
    return diy._install_reviewed(conn, data, source='efootxi:' + data['pack_key'], include_pool=False)


def extend_policy(base):
    data = load_data()
    if data is None:
        return base
    cards, labels = dict(base['cards']), dict(base.get('labels') or {})
    for cid, row in data['cards'].items():
        if cid in cards or cid in labels:
            raise ValueError('Authored DIY card overlaps an existing policy: ' + cid)
        cards[cid] = row['policy'].copy()
        labels[cid] = row['label'].copy()
    return player_parameters.validate_policy(dict(base, cards=cards, labels=labels))
