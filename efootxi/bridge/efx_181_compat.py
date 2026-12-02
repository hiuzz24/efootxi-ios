"""iOS x35 (efootxi 1.8.1 gateway): save repairs that must run before the gateway's own migration."""
import json
import sqlite3
from pathlib import Path


def repair_special_pool_extras(db):
    """1.8 rotates Newest into the regular pools and requires managed_members (weight>0) to equal each
    pool's published member list. Older iOS saves carry a few extra captured cards in 91000/91001/91002/91005
    (the 1.5 gateway tolerated them). Hide only those extras from the draw (weight 0); card definitions,
    other packs and owned players are unchanged."""
    db = Path(db)
    if not db.is_file():
        return dict(skipped='no save')
    conn = sqlite3.connect(db)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_special_pools'").fetchone():
            return dict(skipped='no pools')
        hidden = {}
        with conn:
            for aid, raw in conn.execute('SELECT agent_id,metadata FROM efootxi_special_pools').fetchall():
                members = set(json.loads(raw).get('member_card_ids') or [])
                actual = {c for c, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0', (aid,))}
                if members <= actual and actual - members:
                    extra = sorted(actual - members, key=int)
                    conn.executemany('UPDATE managed_members SET weight=0 WHERE agent_id=? AND card_id=?',
                                     [(aid, c) for c in extra])
                    hidden[str(aid)] = extra
            if hidden:
                conn.execute('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)')
                conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('efx_x35_pool_extras_hidden',?)",
                             (json.dumps(hidden),))
        return dict(hidden=hidden)
    finally:
        conn.close()


ARTLESS_KEY = 'efx_x35_artless_unhidden'


def _artless_ids():
    from efootxi_catalogue import ARTLESS_CARDS
    return tuple(ARTLESS_CARDS)


def unhide_artless_pool_members(db):
    """hide_artless_cards (iOS) sets weight 0 for cards without iOS art. 1.8 pool rotations compare the
    published member lists with weight>0 rows, so restore those rows only for the gateway migration;
    rehide_artless() puts them back to weight 0 right after it."""
    db = Path(db)
    if not db.is_file():
        return dict(skipped='no save')
    ids = set(_artless_ids())
    conn = sqlite3.connect(db)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_special_pools'").fetchone():
            return dict(skipped='no pools')
        rows = []
        for aid, raw in conn.execute('SELECT agent_id,metadata FROM efootxi_special_pools').fetchall():
            for cid in (json.loads(raw).get('member_card_ids') or []):
                if cid in ids and conn.execute('SELECT 1 FROM managed_members WHERE agent_id=? AND card_id=? AND weight=0',
                                               (aid, cid)).fetchone():
                    rows.append((aid, cid))
        with conn:
            conn.executemany('UPDATE managed_members SET weight=1 WHERE agent_id=? AND card_id=?', rows)
        return dict(unhidden=len(rows))
    finally:
        conn.close()


def rehide_artless(target):
    db = Path(target) / 'outputs' / 'efootball' / 'local-club.sqlite3'
    ids = _artless_ids()
    conn = sqlite3.connect(db)
    try:
        with conn:
            n = conn.execute('UPDATE managed_members SET weight=0 WHERE weight>0 AND card_id IN (%s)' % ','.join('?' * len(ids)),
                             ids).rowcount
        return dict(rehidden=n)
    finally:
        conn.close()


STASH = 'efx_x35_power_stash'


def unbuff_definitions(db):
    """Buff build: managed_cards holds stretched definitions, originals in efootxi_power_backup. 1.8 migrations
    verify the reviewed (original) definition digests, so they run on the originals; rebuff_definitions()
    restores the Buff afterwards. Owned copies are not touched."""
    db = Path(db)
    if not db.is_file():
        return dict(skipped='no save')
    conn = sqlite3.connect(db)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_power_backup'").fetchone():
            return dict(skipped='no power backup')
        with conn:
            conn.execute('CREATE TABLE IF NOT EXISTS %s(card_id TEXT PRIMARY KEY, original TEXT NOT NULL, buffed TEXT NOT NULL)' % STASH)
            n = 0
            for cid, original in conn.execute('SELECT card_id,payload FROM efootxi_power_backup').fetchall():
                row = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
                if not row or row[0] == original:
                    continue
                conn.execute('INSERT OR REPLACE INTO %s VALUES(?,?,?)' % STASH, (cid, original, row[0]))
                conn.execute('UPDATE managed_cards SET payload=? WHERE card_id=?', (original, cid))
                n += 1
        return dict(unbuffed=n)
    finally:
        conn.close()


def rebuff_definitions(target):
    db = Path(target) / 'outputs' / 'efootball' / 'local-club.sqlite3'
    conn = sqlite3.connect(db, timeout=30)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (STASH,)).fetchone():
            return dict(skipped='nothing stashed')
        restored = updated = 0
        with conn:
            for cid, original, buffed in conn.execute('SELECT card_id,original,buffed FROM %s' % STASH).fetchall():
                row = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
                if not row:
                    continue
                if row[0] == original:
                    conn.execute('UPDATE managed_cards SET payload=? WHERE card_id=?', (buffed, cid))
                    restored += 1
                    continue
                # 1.8 replaced the reviewed definition: it is the new original; stretch it by the same rule.
                conn.execute('UPDATE efootxi_power_backup SET payload=? WHERE card_id=?', (row[0], cid))
                try:
                    import native_overall
                    from efootxi_catalogue import power_card
                    stretched = power_card(json.loads(row[0]), native_overall.rating)
                except Exception:
                    stretched = None
                if stretched is not None:
                    conn.execute('UPDATE managed_cards SET payload=? WHERE card_id=?',
                                 (json.dumps(stretched, ensure_ascii=False), cid))
                updated += 1
            conn.execute('DROP TABLE %s' % STASH)
        return dict(restored=restored, updated=updated)
    finally:
        conn.close()


def before_gateway(target):
    db = Path(target) / 'outputs' / 'efootball' / 'local-club.sqlite3'
    artless = unhide_artless_pool_members(db)
    return dict(artless=artless, pools=repair_special_pool_extras(db), power=unbuff_definitions(db))
