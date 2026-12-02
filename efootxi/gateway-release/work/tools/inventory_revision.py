"""Account-bound owned-list content versions, independent of UI lifecycles.

Install once after the store schema/migrations, then call ``refresh`` on the
gateway's existing business FIFO after a command's transaction has finished.
Java can publish this tiny result for a synchronous native getter: no HTTP,
player-list scan, per-card JSON parsing, or per-frame Python call is needed.
The caller must discard its cache when ``cacheable`` is false.

SQL triggers cover writes from all handlers, including same-length training
and exact-copy moves. Trigger increments participate in the writer's SQLite
transaction, so rolled-back edits do not dirty a committed list. They never
write gameplayers, plans, currency, or the O2 lifecycle generation.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid

TABLE = 'efootxi_inventory_revision_v1'
PREFIX = 'efootxi_invrev_v1_'
MAX_REVISION = (1 << 63) - 1

# Compare visible values, not row count, JSON length, acquired_at or source.
# An internal-only JSON edit may invalidate conservatively; a genuine no-op
# and bookkeeping-only updates do not invalidate a reusable native list.
WATCHED = {
    'gameplayers': ('id', 'serial', 'json'),
    'warehouse': ('id', 'serial'),
    'careerplan': ('id', 'serial', 'category', 'points'),
    'squads': ('squad_id', 'json'),
    'rentals': ('id', 'serial', 'item_id', 'cost', 'expiration_date', 'rented_at'),
    # Optional GP/registry definitions can affect displayed card facts without
    # inserting/removing an owned copy. Old four-column registries are valid.
    'managed_cards': ('card_id', 'fingerprint', 'payload', 'card_type'),
    'player_pool': ('id', 'serial', 'json', 'rarity'),
}
REQUIRED = frozenset(('gameplayers', 'warehouse', 'careerplan', 'squads'))
META_KEYS = ('main_squad_id',)
SIGNATURE = hashlib.sha256(json.dumps([WATCHED, META_KEYS], sort_keys=True).encode()).hexdigest()


def _unavailable(reason):
    return dict(cacheable=False, scope='', revision=0, reason=reason)


def _cookie(conn):
    return conn.execute('PRAGMA schema_version').fetchone()[0]


def _record(conn):
    return conn.execute(f'SELECT epoch, revision, schema_cookie, complete, signature '
                        f'FROM {TABLE} WHERE singleton=1').fetchone()


def _increment():
    # Rotation at signed-long exhaustion prevents counter wrap from falsely
    # matching an old Java/native token. Both SET expressions see the old row.
    return (f'UPDATE {TABLE} SET '
            f'epoch=CASE WHEN revision>={MAX_REVISION} THEN lower(hex(randomblob(16))) ELSE epoch END, '
            f'revision=CASE WHEN revision>={MAX_REVISION} THEN 0 ELSE revision+1 END '
            'WHERE singleton=1;')


def _columns(conn, table):
    # Identifiers come only from the static WATCHED map, never from a request.
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}


def install(conn):
    """Install/repair our triggers atomically without committing caller work.

    A changed schema invalidates the previous epoch even if it proves benign.
    Missing or incompatible required tables produce a non-cacheable snapshot;
    do not pretend that a partial store is a complete observed inventory.
    """
    cookie = _cookie(conn)
    try:
        previous = _record(conn)
    except sqlite3.DatabaseError:
        previous = None
    if previous and previous[2] == cookie and previous[4] == SIGNATURE:
        return bool(previous[3])
    savepoint = 'inventory_revision_' + uuid.uuid4().hex
    conn.execute('SAVEPOINT ' + savepoint)
    try:
        conn.execute(f'CREATE TABLE IF NOT EXISTS {TABLE}('
                     'singleton INTEGER PRIMARY KEY CHECK(singleton=1),'
                     'epoch TEXT NOT NULL, revision INTEGER NOT NULL,'
                     'schema_cookie INTEGER NOT NULL,complete INTEGER NOT NULL,'
                     'signature TEXT NOT NULL)')
        conn.execute(f'INSERT OR IGNORE INTO {TABLE} VALUES(1,?,0,0,0,?)',
                     (uuid.uuid4().hex, SIGNATURE))
        existing = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name GLOB ?", (PREFIX + '*',))]
        for name in existing:
            conn.execute('DROP TRIGGER "' + name.replace('"', '""') + '"')
        complete = True
        for table, columns in WATCHED.items():
            available = _columns(conn, table)
            if not set(columns).issubset(available):
                complete = complete and not available and table not in REQUIRED
                continue
            changed = ' OR '.join(f'OLD."{column}" IS NOT NEW."{column}"' for column in columns)
            for action in ('INSERT', 'DELETE', 'UPDATE'):
                condition = ' WHEN ' + changed if action == 'UPDATE' else ''
                conn.execute(f'CREATE TRIGGER "{PREFIX}{table}_{action.lower()}" '
                             f'AFTER {action} ON "{table}"{condition} BEGIN {_increment()} END')
        # Selecting another saved plan changes the picker without rewriting
        # its squad row. Watch that key only, leaving currency/notifications
        # independent. Account identity is included in every token below.
        has_meta = {'key', 'value'}.issubset(_columns(conn, 'meta'))
        complete = complete and has_meta
        if has_meta:
            keys = ','.join("'"+key+"'" for key in META_KEYS)
            for action, condition in (
                ('INSERT', f'NEW.key IN ({keys})'),
                ('DELETE', f'OLD.key IN ({keys})'),
                ('UPDATE', f'(OLD.key IN ({keys}) OR NEW.key IN ({keys})) '
                           'AND (OLD.key IS NOT NEW.key OR OLD.value IS NOT NEW.value)')):
                conn.execute(f'CREATE TRIGGER "{PREFIX}meta_{action.lower()}" '
                             f'AFTER {action} ON meta WHEN {condition} BEGIN {_increment()} END')
        conn.execute(f'UPDATE {TABLE} SET epoch=?,schema_cookie=?,complete=?,signature=? WHERE singleton=1',
                     (uuid.uuid4().hex, _cookie(conn), int(complete), SIGNATURE))
        conn.execute('RELEASE ' + savepoint)
        return complete
    except Exception:
        conn.execute('ROLLBACK TO ' + savepoint)
        conn.execute('RELEASE ' + savepoint)
        raise


def snapshot(conn):
    """Read a committed version with two constant-size indexed SQL reads.

    Never publishes uncommitted contents. The scope uses both a random database
    epoch and this store's current account binding, so a different DB, restored
    pre-migration store or switched user cannot reuse another player's cache.
    """
    if conn.in_transaction:
        return _unavailable('transaction_open')
    try:
        cookie = _cookie(conn)
        row = conn.execute(f'SELECT epoch,revision,schema_cookie,complete,signature,'
                           f'(SELECT value FROM meta WHERE key=?) FROM {TABLE} WHERE singleton=1',
                           ('user_id',)).fetchone()
    except sqlite3.DatabaseError:
        return _unavailable('not_installed')
    if not row or row[2] != cookie or row[4] != SIGNATURE:
        return _unavailable('schema_changed')
    if not row[3]:
        return _unavailable('incomplete_store')
    if (not isinstance(row[0], str) or len(row[0]) != 32
            or type(row[1]) is not int or not 0 <= row[1] <= MAX_REVISION):
        return _unavailable('invalid_version')
    account = row[5]
    if not isinstance(account, str) or not account.strip():
        return _unavailable('unbound_account')
    scope = hashlib.sha256(json.dumps([row[0], account], ensure_ascii=False,
                                     separators=(',', ':')).encode('utf8')).hexdigest()
    return dict(cacheable=True, scope=scope, revision=row[1])


def refresh(conn):
    """Business-FIFO boundary helper; repair only when the schema has changed."""
    if conn.in_transaction:
        return _unavailable('transaction_open')
    try:
        current = snapshot(conn)
        if current.get('reason') not in ('not_installed', 'schema_changed'):
            return current
        install(conn)
        return snapshot(conn)
    except (sqlite3.DatabaseError, ValueError, TypeError):
        return _unavailable('unavailable')


def dispatch():
    """Optional Chaquopy entry, called on EmbeddedGateway.business, not UI ticks."""
    try:
        import embedded_gateway
        logic = getattr(embedded_gateway, '_logic', None)
        result = refresh(logic.conn) if logic is not None else _unavailable('unavailable')
    except Exception:
        result = _unavailable('unavailable')
    return json.dumps(result, separators=(',', ':'))
