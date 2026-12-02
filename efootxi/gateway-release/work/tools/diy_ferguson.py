"""Register the exact two authored players and Ferguson after their media is installed."""
from __future__ import annotations

import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path


DATA_FILE = Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-diy-ferguson.json'
DATA_SHA = '2b2a7dee8c805b3571c4898f83681d31aa6ac95fce2ac49b42e2988d7480660b'
ALIGNED_PLAYER_CPK = '2412412a4bbaa530c93beed36426787443a77553e5f08c451629a6ecb83e2ae9'
SOURCE = 'efootxi:diy:ferguson-20261111:v1'
BACKUP_REVISION = 'diy-ferguson-20261111-v1'
LEGACY_COACH_ID = 18568485798020
PERSON_MASK = (1 << 22) - 1
PERSON_ID = 990011
COACH_ID = (LEGACY_COACH_ID & ~PERSON_MASK) | PERSON_ID
IDENTITY_KEY = 'efootxi_diy_ferguson_coach_id'
CPK = 'dt870_mobile_and.cpk'
SCOTTISH_TEAMS_RESTORED_CPK = '2eedd28312bfb61ed1ed60168c7cff7421bd9b220bf4c7fdf4b30ead96866ae9'
PFA_TEAM_RESTORED_CPK = '461d750d4615c34f5b5c933ecf15a455f407c6db78ff0aef2a7dfda4b3a3f0de'
# Nordahl, Spencer, and the independently numbered Ferguson are byte-identical
# to the r1706 native rows. The original two media banks still must match.
AUTHOR_DIY_CPK = '4bd36f00c267fa7528e99ad095d63b83cd9a49ac892501f96089616f3c836a73'
INDEPENDENT_MEDIA = {
    CPK: '8a859eb40630aa4dbe86ce993642aa6e09a4062f7af70595b34a0c52972486cb',
    'pc9817_mobile_and.utoc': '3ddaeb439419026a98137718d8c66243029b7b1e900e921e383489333bd95bc1',
    'pc9817_mobile_and.ucas': 'd2556298c59bf4e8596027cd6b675a4a8419de0862a64f34503dc08fe1ddaa53',
    'pc9817_mobile_and.pak': 'd45c7e996306eb562d1ba89cd62b5a3d63cda80c4ea54c241692ecbc2c3e1ab1',
}


@lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():
        return None
    raw = DATA_FILE.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(raw).hexdigest() != DATA_SHA:
        raise ValueError('Unreviewed Ferguson data')
    return json.loads(raw)


def _file_sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def resource_requirements(cpk, data):
    from diy_author_cards import compatible_cpk

    expected = {name: sha for name, sha in data['files'].items() if name != CPK}
    if (cpk in (INDEPENDENT_MEDIA[CPK], SCOTTISH_TEAMS_RESTORED_CPK, PFA_TEAM_RESTORED_CPK)
            or compatible_cpk(cpk, AUTHOR_DIY_CPK)):
        expected.update({name: sha for name, sha in INDEPENDENT_MEDIA.items() if name != CPK})
        return 2, expected
    if cpk in (data['files'][CPK], ALIGNED_PLAYER_CPK):
        return 1, expected
    return None, {}


def _resource_revision(root, data):
    revision, expected = resource_requirements(_file_sha(root / CPK), data)
    if revision is None:
        return None
    if all(_file_sha(root / name) == sha for name, sha in expected.items()):
        return revision
    return None


@lru_cache(maxsize=1)
def _client_resource_revision():
    data = load_data()
    if data is None:
        return None
    try:
        from java import jclass
        app = jclass('android.app.ActivityThread').currentApplication()
        return _resource_revision(Path(str(app.getFilesDir().getAbsolutePath())) / 'Download', data)
    except (AttributeError, ImportError, OSError):
        return None


def client_data_ready():
    return _client_resource_revision() is not None


def independent_id_installed(conn):
    return conn.execute('SELECT 1 FROM meta WHERE key=? AND value=?', (IDENTITY_KEY, str(COACH_ID))).fetchone() is not None


def remap_identity(value):
    if isinstance(value, list):
        return [remap_identity(item) for item in value]
    if isinstance(value, dict):
        out = {key: remap_identity(item) for key, item in value.items()}
        if out.get('id') == LEGACY_COACH_ID and type(out.get('serial')) is int:
            out['id'] = COACH_ID
        if out.get('coach_id') == LEGACY_COACH_ID:
            out['coach_id'] = COACH_ID
        return out
    return value


def _rekey_existing_coach(conn, authored, projected):
    import diy_cards as diy

    old, new = str(LEGACY_COACH_ID), str(COACH_ID)
    owned = conn.execute('SELECT serial,json FROM coaches WHERE coach_id=?', (LEGACY_COACH_ID,)).fetchall()
    catalogue = (conn.execute('SELECT payload,metadata FROM efootxi_coach_catalogue WHERE coach_id=?', (old,)).fetchone()
                 if diy._table(conn, 'efootxi_coach_catalogue') else None)
    receipt = (conn.execute('SELECT 1 FROM efootxi_coach_grants WHERE coach_id=?', (old,)).fetchone()
               if diy._table(conn, 'efootxi_coach_grants') else None)
    if catalogue is None and receipt is None and not owned:
        return
    if (not catalogue or not receipt or json.loads(catalogue[0]) != authored['payload']
            or json.loads(catalogue[1]) != dict(authored, source=SOURCE)):
        raise ValueError('Unverified legacy DIY Ferguson registration')
    if conn.execute('SELECT 1 FROM coaches WHERE coach_id=?', (COACH_ID,)).fetchone():
        raise ValueError('Independent DIY Ferguson identity is already owned')
    for serial, raw in owned:
        payload = json.loads(raw)
        if payload.get('coach_id') != {'id': LEGACY_COACH_ID, 'serial': serial}:
            raise ValueError('Legacy DIY Ferguson coach reference differs')
        conn.execute('UPDATE coaches SET coach_id=?,json=? WHERE coach_id=? AND serial=?',
                     (COACH_ID, diy.compact(remap_identity(payload)), LEGACY_COACH_ID, serial))
    conn.execute('UPDATE efootxi_coach_catalogue SET coach_id=?,payload=?,metadata=? WHERE coach_id=?',
                 (new, diy.compact(projected['payload']), diy.compact(dict(projected, source=SOURCE)), old))
    conn.execute('UPDATE efootxi_coach_grants SET coach_id=? WHERE coach_id=?', (new, old))
    if diy._table(conn, 'efootxi_coach_shop_receipts'):
        for key, intent, payload in conn.execute('SELECT request_key,intent,payload FROM efootxi_coach_shop_receipts '
                                                 'WHERE coach_id=?', (LEGACY_COACH_ID,)).fetchall():
            conn.execute('UPDATE efootxi_coach_shop_receipts SET coach_id=?,intent=?,payload=? WHERE request_key=?',
                         (COACH_ID, diy.compact(remap_identity(json.loads(intent))),
                          diy.compact(remap_identity(json.loads(payload))), key))
    for table, key, field in (('squads', 'squad_id', 'json'), ('efootxi_ml_event', 'event_id', 'state'),
                              ('cup_competitions', 'mode', 'document'), ('cup_game_instances', 'game_id', 'document')):
        if diy._table(conn, table):
            for identity, raw in conn.execute(f'SELECT {key},{field} FROM {table} WHERE instr({field},?)>0', (old,)).fetchall():
                payload = json.loads(raw)
                updated = remap_identity(payload)
                if updated != payload:
                    conn.execute(f'UPDATE {table} SET {field}=? WHERE {key}=?', (diy.compact(updated), identity))


def _install_coach(conn, authored, revision):
    import diy_cards as diy

    if _client_resource_revision() != 2:
        if independent_id_installed(conn):
            return dict(gifted=0, already_applied=True)
        return diy.grant_authored_coach(conn, authored, revision, SOURCE)
    projected = dict(remap_identity(authored), id=str(COACH_ID))
    migrate = not independent_id_installed(conn)
    if migrate:
        _rekey_existing_coach(conn, authored, projected)
    result = diy.grant_authored_coach(conn, projected, revision, SOURCE)
    if migrate:
        conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)', (IDENTITY_KEY, str(COACH_ID)))
    return result


def registered(conn, data=None):
    import diy_cards
    data = data or load_data()
    if data is None or not diy_cards._table(conn, 'efootxi_diy_versions'):
        return False
    return conn.execute('SELECT 1 FROM efootxi_diy_versions WHERE revision=?',
                        (data['revision'],)).fetchone() is not None


def pending(conn):
    return client_data_ready() and (not registered(conn)
        or (_client_resource_revision() == 2 and not independent_id_installed(conn)))


def install(conn):
    import diy_cards
    data = load_data()
    if data is None or not client_data_ready():
        return dict(available=False, gifted=0, already_applied=registered(conn, data))
    return diy_cards._install_reviewed(conn, data, source=SOURCE, include_pool=False,
        install_extras=lambda target: _install_coach(target, data['coach'], data['revision']))


def extend_policy(base):
    import player_parameters
    data = load_data()
    if data is None:
        return base
    out = dict(base, cards=dict(base['cards']), labels=dict(base.get('labels') or {}))
    for cid, row in data['cards'].items():
        if cid in out['cards'] or cid in out['labels']:
            raise ValueError('Ferguson pack card identity collision: '+cid)
        out['cards'][cid] = copy.deepcopy(row['policy'])
        out['labels'][cid] = copy.deepcopy(row['label'])
    return player_parameters.validate_policy(out)
