"""Combine reviewed DIY releases into one box and retain the Argentina box.

Source definitions, gifts and draw receipts retain their original identities.
Only a first merge (or newly admitted members) imports old consumed state, so
resetting the combined box cannot be undone by a later startup.
"""
from __future__ import annotations

import json

import diy_author_cards
import diy_cards as diy
import diy_ferguson
import diy_nov08

PACK_KEY = 'diy-combined-v1'
BINDING = 'efootxi_diy_combined_agent_id_v1'
BACKUP_REVISION = 'diy-combined-20261109'
SOURCE_AGENT_IDS = (diy.AGENT_ID, diy_nov08.AGENT_ID)
SCHEMA = '''
CREATE TABLE IF NOT EXISTS efootxi_diy_pool_merges(
 target_agent_id INTEGER PRIMARY KEY,membership_sha256 TEXT NOT NULL,
 source_agent_ids TEXT NOT NULL);
'''


def _document(conn):
    sources = (diy.load_data(), diy_nov08.load_data())
    if any(source is None for source in sources):
        return None
    if set(sources[0]['cards']) & set(sources[1]['cards']):
        raise ValueError('combined DIY source identities overlap')
    cards = dict(sources[0]['cards'], **sources[1]['cards'])
    for pack in (diy_ferguson, diy_author_cards):
        authored = pack.load_data()
        if authored is None or not pack.registered(conn, authored):
            continue
        if cards.keys() & authored['cards'].keys():
            raise ValueError('combined DIY source identities overlap')
        for cid, row in authored['cards'].items():
            stored = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
            if stored is None or json.loads(stored[0]) != row['payload']:
                raise ValueError('combined DIY authored definition is missing or differs')
        cards.update(authored['cards'])
    return dict(pack_key=PACK_KEY, title='DIY卡包',
                cards=cards, cover_card_ids=sources[1]['cover_card_ids']), sources


def agent_id(conn):
    """Read the persisted identity; normal reads never allocate a new agent."""
    import club_store as store

    value = store.get_meta(conn, BINDING, '')
    if not value:
        return None
    if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
            or str(int(value)) != value or not 0 < int(value) < 2**31):
        raise ValueError('invalid combined DIY agent binding')
    return int(value)


def _allocate_agent_id(conn):
    # Weekly pools also allocate from the local agent namespace. Include
    # retained histories even when their presentation row has been removed.
    highest = 0
    for table, in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        quoted = '"' + table.replace('"', '""') + '"'
        if any(row[1] == 'agent_id' for row in conn.execute('PRAGMA table_info(' + quoted + ')')):
            value, = conn.execute('SELECT coalesce(max(CAST(agent_id AS INTEGER)),0) FROM ' + quoted).fetchone()
            highest = max(highest, int(value))
    if not 0 < highest + 1 < 2**31:
        raise ValueError('combined DIY agent ID range exhausted')
    return highest + 1


def installed(conn):
    aid = agent_id(conn)
    return (aid is not None and diy._table(conn, 'efootxi_diy_pool_merges') and bool(conn.execute(
        'SELECT 1 FROM efootxi_diy_pool_merges WHERE target_agent_id=?',
        (aid,)).fetchone()))


def pending(conn):
    package = _document(conn)
    if package is None:
        return False
    if not installed(conn):
        return True
    expected = diy.digest(sorted(package[0]['cards'], key=int))
    recorded, = conn.execute('SELECT membership_sha256 FROM efootxi_diy_pool_merges '
                             'WHERE target_agent_id=?', (agent_id(conn),)).fetchone()
    return expected != recorded


def activate(conn):
    """Repair presentation after source import without touching pool history."""
    import club_store as store

    aid = agent_id(conn)
    if aid is None:
        raise ValueError('combined DIY agent binding is missing')
    diy._activate_prefix(conn, aid)
    active = json.loads(store.get_meta(conn, 'league_position_agent_ids', '[]'))
    store.set_meta(conn, 'league_position_agent_ids', diy.compact(
        [aid for aid in active if aid not in SOURCE_AGENT_IDS]))
    prices = json.loads(store.get_meta(conn, 'agent_price_list', '[]'))
    store.set_meta(conn, 'agent_price_list', diy.compact(
        [row for row in prices if row.get('agent_id') not in SOURCE_AGENT_IDS]))
    conn.executemany('UPDATE managed_agents SET enabled=0 WHERE agent_id=?',
                     [(aid,) for aid in SOURCE_AGENT_IDS])


def _validate_sources(conn, sources):
    for source in sources:
        aid = source['agent_id']
        expected = set(source['cards'])
        registered = conn.execute('SELECT agent_id,membership_sha256 FROM efootxi_diy_packs '
                                  'WHERE pack_key=?', (source['pack_key'],)).fetchone()
        actual = conn.execute('SELECT card_id,weight FROM managed_members WHERE agent_id=?',
                              (aid,)).fetchall()
        if (registered != (aid, diy.digest(sorted(expected, key=int)))
                or {cid for cid, _ in actual} != expected
                or any(weight != 1 for _, weight in actual)):
            raise ValueError('install reviewed DIY source packs before combining')
        if any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',
                                (cid,)).fetchone() for cid in expected):
            raise ValueError('combined DIY source definition is missing')


def install(conn):
    import club_store as store
    import managed_card_pool as managed

    package = _document(conn)
    if package is None:
        return dict(available=False, already_applied=True)
    data, sources = package
    if conn.in_transaction:
        raise ValueError('combined DIY install requires a clean transaction')
    members = set(data['cards'])
    membership = diy.digest(sorted(members, key=int))
    source_ids = diy.compact(list(SOURCE_AGENT_IDS))
    conn.execute('BEGIN IMMEDIATE')
    try:
        diy._schema(conn)
        conn.execute(SCHEMA)
        _validate_sources(conn, sources)
        aid = agent_id(conn)
        if aid is None:
            if (conn.execute('SELECT 1 FROM efootxi_diy_packs WHERE pack_key=?',
                             (PACK_KEY,)).fetchone()
                    or conn.execute('SELECT 1 FROM efootxi_diy_pool_merges').fetchone()):
                raise ValueError('combined DIY agent binding is missing')
            aid = _allocate_agent_id(conn)
            store.set_meta(conn, BINDING, str(aid))
            is_new = True
        else:
            is_new = False
        data = dict(data, agent_id=aid)
        previous = conn.execute('SELECT membership_sha256,source_agent_ids '
                                'FROM efootxi_diy_pool_merges WHERE target_agent_id=?',
                                (aid,)).fetchone()
        if previous is None:
            # _put_pool checks all retained agent-id histories as well as live
            # agents, so an unrelated retired box cannot be silently reused.
            if not is_new or conn.execute('SELECT 1 FROM efootxi_diy_packs WHERE pack_key=?',
                                          (PACK_KEY,)).fetchone():
                raise ValueError('combined DIY migration ledger is missing')
            diy._put_pool(conn, data)
            additions = members
        else:
            registered = conn.execute('SELECT agent_id,membership_sha256 '
                                      'FROM efootxi_diy_packs WHERE pack_key=?',
                                      (PACK_KEY,)).fetchone()
            actual = conn.execute('SELECT card_id,weight FROM managed_members '
                                  'WHERE agent_id=?', (aid,)).fetchall()
            old_members = {cid for cid, _ in actual}
            config = conn.execute('SELECT name,replacement,mode FROM managed_agents '
                                  'WHERE agent_id=?', (aid,)).fetchone()
            if (previous[1] != source_ids or registered != (aid, previous[0])
                    or diy.digest(sorted(old_members, key=int)) != previous[0]
                    or any(weight != 1 for _, weight in actual)
                    or config != (data['title'], 0, 'LEAGUE_POSITION')
                    or not conn.execute('SELECT 1 FROM agents WHERE agent_id=?',
                                        (aid,)).fetchone()
                    or not old_members <= members):
                raise ValueError('published combined DIY pool identity changed')
            # Only additions already admitted by the reviewed source importers
            # can expand this pool. Existing consumption/reset state is retained.
            additions = members - old_members
            conn.executemany('INSERT INTO managed_members VALUES(?,?,1)',
                             [(aid, cid) for cid in sorted(additions, key=int)])
            conn.execute('UPDATE efootxi_diy_packs SET membership_sha256=?,cover_ids=? '
                         'WHERE pack_key=?',
                         (membership, diy.compact(data['cover_card_ids']), PACK_KEY))
        consumed = {cid for cid, in conn.execute(
            'SELECT card_id FROM managed_consumed WHERE agent_id IN (?,?)', SOURCE_AGENT_IDS)
                    if cid in additions}
        conn.executemany('INSERT INTO managed_consumed VALUES(?,?)',
                         [(aid, cid) for cid in sorted(consumed, key=int)])
        conn.execute('INSERT INTO efootxi_diy_pool_merges VALUES(?,?,?) '
                     'ON CONFLICT(target_agent_id) DO UPDATE SET membership_sha256=excluded.membership_sha256',
                     (aid, membership, source_ids))
        native = json.loads(conn.execute('SELECT json FROM agents WHERE agent_id=?',
                                         (aid,)).fetchone()[0])
        native.update(description='DIY · ' + str(len(members)), player_list_total=len(members),
                      base_player_count=managed.counts(conn, aid, remaining=False),
                      remaining_player_count=managed.counts(conn, aid))
        conn.execute('UPDATE agents SET json=? WHERE agent_id=?',
                     (diy.compact(native), aid))
        activate(conn)
        if additions:
            store.log_event(conn, 'diy_pool_combined', dict(agent_id=aid,
                added=len(additions), imported_consumed=len(consumed)))
        conn.commit()
        return dict(available=True, already_applied=not additions, agent_id=aid,
                    members=len(members), added=len(additions), imported_consumed=len(consumed))
    except Exception:
        conn.rollback()
        raise
