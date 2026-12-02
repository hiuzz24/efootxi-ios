"""Restore missing base definitions without importing any seed account state.

The bundled data contains only registry rows and known pending definitions.
Existing registry rows are opaque: bootstrap never updates or replaces them.
"""
from __future__ import annotations

import functools
import gzip
import hashlib
import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-base-registry.json.gz'
MARKER = 'efootxi_base_registry_applied'
BACKUP_REVISION = 'base-registry-v1'
COLUMNS = ('card_id', 'fingerprint', 'payload', 'card_type', 'subtype', 'evidence')
CORE = frozenset(COLUMNS[:4])
MAX_BYTES = 32 * 1024 * 1024


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(compact(value).encode('utf-8')).hexdigest()


def _hex(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _definition(cid, row, base):
    if (not isinstance(row, dict) or set(row) != set(COLUMNS[1:]) or not _hex(row['fingerprint'])
            or row['card_type'] != base['cards'][cid][0]
            or row['subtype'] is not None and not isinstance(row['subtype'], str)):
        raise ValueError('invalid base registry metadata: ' + cid)
    payload, evidence = json.loads(row['payload']), json.loads(row['evidence'])
    if (not isinstance(payload, dict) or not isinstance(evidence, dict)
            or payload.get('gameplayer_id') != {'id': int(cid), 'serial': 0}
            or len(payload.get('parameters') or []) != 147
            or any(type(v) is not int for v in payload['parameters'])
            or (payload.get('level_info') or {}).get('level') != 1
            or payload.get('additional_skill_id') or payload.get('additional_position')):
        raise ValueError('invalid base registry definition: ' + cid)


def validate_data(data, base=None):
    import player_parameters
    base = player_parameters.base_policy() if base is None else player_parameters.validate_policy(base)
    if (not isinstance(data, dict)
            or set(data) != {'schema', 'registry', 'columns', 'source', 'cards', 'pending', 'revision'}
            or data.get('schema') != 1 or data.get('registry') != 'efootxi-base-registry-v1'
            or data.get('columns') != list(COLUMNS)
            or not isinstance(data.get('cards'), dict) or not isinstance(data.get('pending'), dict)
            or not 1 <= len(data['cards']) <= 20000
            or set(data['cards']) & set(data['pending'])
            or set(data['cards']) | set(data['pending']) != set(base['cards'])
            or data.get('revision') != digest({k: v for k, v in data.items() if k != 'revision'})):
        raise ValueError('invalid base registry data/integrity')
    source = data.get('source')
    if (not isinstance(source, dict) or set(source) != {'release_id', 'seed_sha256', 'base_policy_sha256'}
            or not isinstance(source['release_id'], str) or not source['release_id']
            or not _hex(source['seed_sha256']) or source['base_policy_sha256'] != digest(base)):
        raise ValueError('base registry source/policy mismatch')
    for cid, row in data['cards'].items():
        _definition(cid, row, base)
    for cid, pending in data['pending'].items():
        if (not isinstance(pending, dict) or set(pending) != {'reason', 'registry_row'}
                or not isinstance(pending['reason'], str) or not pending['reason']
                or base['cards'][cid][1] != 1):
            raise ValueError('invalid pending base definition: ' + cid)
        row = json.loads(pending['registry_row'])
        if not isinstance(row, list) or len(row) != len(COLUMNS) or row[0] != cid:
            raise ValueError('invalid pending base registry row: ' + cid)
        _definition(cid, dict(zip(COLUMNS[1:], row[1:])), base)
    return data


@functools.lru_cache(maxsize=1)
def load_data():
    with gzip.open(DATA_FILE, 'rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('base registry decompression size limit exceeded')
    return validate_data(json.loads(raw))


def effective_policy(document, data):
    """Apply only packaged, already-reviewed incomplete level-one exclusions."""
    excluded = {cid for cid in data['pending']
                if cid in document['cards'] and document['cards'][cid][1] <= 1}
    result = dict(document, cards={cid: row for cid, row in document['cards'].items() if cid not in excluded})
    if 'labels' in result:
        result['labels'] = {cid: row for cid, row in result['labels'].items() if cid not in excluded}
    return result


def _columns(conn, table, required, allowed):
    entry = conn.execute('SELECT type FROM sqlite_master WHERE name=?', (table,)).fetchone()
    if entry is None:
        return None
    rows = conn.execute('PRAGMA table_info("' + table + '")').fetchall()
    names = {r[1] for r in rows}
    if (entry[0] != 'table' or not required <= names <= allowed
            or any(r[2].upper() != 'TEXT' for r in rows)
            or [r[1] for r in rows if r[5]] != ['card_id']):
        raise ValueError('unsupported ' + table + ' schema; existing data preserved')
    return names


def pending(conn, data=None):
    data = load_data() if data is None else data
    columns = _columns(conn, 'managed_cards', CORE, set(COLUMNS))
    pending_columns = _columns(conn, 'efootxi_pending_cards',
                               {'card_id', 'reason', 'registry_row'}, {'card_id', 'reason', 'registry_row'})
    row = conn.execute('SELECT value FROM meta WHERE key=?', (MARKER,)).fetchone()
    if columns != set(COLUMNS) or pending_columns is None or not row or row[0] != data['revision']:
        return True
    # A marker is not proof that a table or its rows survived an older install.
    existing = {row[0] for row in conn.execute('SELECT card_id FROM managed_cards')}
    excluded = {row[0] for row in conn.execute('SELECT card_id FROM efootxi_pending_cards')}
    return not set(data['cards']) <= existing or not set(data['pending']) <= excluded


def migrate(conn, data=None, *, fail_after=None):
    if conn.in_transaction:
        raise ValueError('finish transaction before base registry migration')
    data = load_data() if data is None else validate_data(data)
    if not pending(conn, data):
        return {'already_applied': True, 'inserted': 0, 'pending_inserted': 0, 'gift_skips': 0}
    conn.execute('BEGIN IMMEDIATE')
    try:
        if not pending(conn, data):
            conn.rollback()
            return {'already_applied': True, 'inserted': 0, 'pending_inserted': 0, 'gift_skips': 0}
        columns = _columns(conn, 'managed_cards', CORE, set(COLUMNS))
        if columns is None:
            conn.execute('CREATE TABLE managed_cards(card_id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,'
                         'payload TEXT NOT NULL,card_type TEXT NOT NULL,subtype TEXT,evidence TEXT NOT NULL)')
        else:
            if 'subtype' not in columns:
                conn.execute('ALTER TABLE managed_cards ADD COLUMN subtype TEXT')
            if 'evidence' not in columns:
                conn.execute("ALTER TABLE managed_cards ADD COLUMN evidence TEXT NOT NULL DEFAULT '{}'")
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_pending_cards('
                     'card_id TEXT PRIMARY KEY,reason TEXT NOT NULL,registry_row TEXT NOT NULL)')
        # Use the same exclusion ledger already respected by player_migration.
        # A restored definition must not resurrect a previously released base
        # card even when that old save has no factory gift receipt for its ID.
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_catalog_gift_skips('
                     'card_id TEXT PRIMARY KEY,revision TEXT,reason TEXT)')
        if fail_after == 0:
            raise RuntimeError('injected base registry interruption')
        existing = {row[0] for row in conn.execute('SELECT card_id FROM managed_cards')}
        inserted = 0
        for n, (cid, row) in enumerate(sorted(data['cards'].items(), key=lambda item: int(item[0])), 1):
            if cid not in existing:
                conn.execute('INSERT INTO managed_cards(' + ','.join(COLUMNS) + ') VALUES(?,?,?,?,?,?)',
                             (cid, *(row[name] for name in COLUMNS[1:])))
                inserted += 1
            if fail_after == n:
                raise RuntimeError('injected base registry interruption')
        pending_inserted = 0
        for cid, row in data['pending'].items():
            pending_inserted += conn.execute('INSERT OR IGNORE INTO efootxi_pending_cards VALUES(?,?,?)',
                                            (cid, row['reason'], row['registry_row'])).rowcount
        gift_skips = 0
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_released_players'").fetchone():
            released = {str(row[0]) for row in conn.execute('SELECT DISTINCT id FROM efootxi_released_players')}
            for cid in set(data['cards']) & released:
                gift_skips += conn.execute('INSERT OR IGNORE INTO efootxi_catalog_gift_skips VALUES(?,?,?)',
                                          (cid, data['revision'], 'prior_release_tombstone')).rowcount
        conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)', (MARKER, data['revision']))
        conn.commit()
        return {'already_applied': False, 'inserted': inserted, 'pending_inserted': pending_inserted,
                'gift_skips': gift_skips}
    except Exception:
        conn.rollback()
        raise
