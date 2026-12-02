"""Versioned finite pools and weekly newest rotation without resetting draws."""
from __future__ import annotations
import copy
import gzip
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path
import managed_card_pool as managed

DATA = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-special-pools.json.gz'
PENDING_DATA = DATA.with_name('efootxi-pending-card-definitions.json.gz')
REGULAR = ('BIG_TIME', 'SHOW_TIME', 'EPIC')
NEWEST_ONLY = ('TRENDING', 'HIGHLIGHT')
LABELS = {'BIG_TIME':'BT', 'SHOW_TIME':'ST', 'EPIC':'Epic'}
PENDING_LEGACY = ('387112918620463','387113187134317','387113187125106')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS efootxi_special_pools(
 pool_key TEXT PRIMARY KEY,agent_id INTEGER UNIQUE NOT NULL,category TEXT NOT NULL,
 generation TEXT NOT NULL,membership_hash TEXT NOT NULL,cover_card_ids TEXT NOT NULL,
 member_categories TEXT NOT NULL,metadata TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_pool_batches(
 generation TEXT PRIMARY KEY,agent_id INTEGER NOT NULL,digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_pool_revisions(revision TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS efootxi_pool_ratings(card_id TEXT PRIMARY KEY,json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_pool_merges(source_agent_id INTEGER PRIMARY KEY,target_agent_ids TEXT NOT NULL);
'''


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _batch_digest(pool):
    # Recommendation or cover updates can change presentation without changing
    # a weekly batch's acquisition identity.
    return _digest({k:pool[k] for k in ('generation','member_card_ids','member_categories','source_groups')})


def _full_id(value):
    return (isinstance(value, str) and value.isascii() and value.isdecimal()
            and str(int(value)) == value and 0 < int(value) < 2**63)


@lru_cache(maxsize=1)
def pending_definitions():
    if not PENDING_DATA.exists():return {cid:{'reason':'incomplete legacy Featured cap 1'} for cid in PENDING_LEGACY}
    with gzip.open(PENDING_DATA,'rb') as stream:raw=stream.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:raise ValueError('pending definition catalogue size limit')
    document=json.loads(raw)
    if (document.get('schema')!=1 or _digest({k:v for k,v in document.items() if k!='revision'})!=document.get('revision')
            or not isinstance(document.get('ids'),dict) or any(not _full_id(cid) for cid in document['ids'])):
        raise ValueError('pending definition catalogue integrity mismatch')
    return document['ids']


def _validate_pool(pool):
    category = pool.get('category')
    members = pool.get('member_card_ids')
    if (category not in REGULAR+('NEWEST',) or not isinstance(members, list)
            or not 1 <= len(members) <= 300 or len(set(members)) != len(members)
            or any(not _full_id(cid) for cid in members)):
        raise ValueError('invalid finite pool membership or category')
    if pool.get('pool_size') != len(members):
        raise ValueError('finite pool count mismatch')
    covers = pool.get('cover_card_ids', [])
    if len(covers) != min(3, len(members)) or len(set(covers)) != len(covers) or set(covers)-set(members):
        raise ValueError('invalid pool representative cards')
    if category == 'NEWEST':
        if (not pool.get('generation') or pool.get('title') != 'newest'
                or set(pool.get('member_categories', {})) != set(members)
                or any(c not in REGULAR+NEWEST_ONLY for c in pool['member_categories'].values())
                or not pool.get('source_groups')):
            raise ValueError('newest requires completed source groups and exact member types')
        for cid, kind in pool['member_categories'].items():
            # UE4 class96 is Highlight; it does not acquire POTW's category
            # merely because both families leave gacha after weekly rotation.
            if (kind == 'HIGHLIGHT') != (((int(cid) >> 40) & 255) == 96):
                raise ValueError('newest Highlight classification disagrees with native class96')
        source_members = {str(cid) for group in pool['source_groups'] for cid in group.get('card_ids', [])}
        if source_members != set(members):
            raise ValueError('newest source membership mismatch')
        if any(g.get('complete') is not True or g.get('released') is not True for g in pool['source_groups']):
            raise ValueError('newest source group is incomplete or unreleased')
    return pool


def validate(document):
    if document.get('schema') != 1 or document.get('maximum_pool_size') != 300:
        raise ValueError('unsupported special pool plan')
    if _digest({k:v for k,v in document.items() if k != 'revision'}) != document.get('revision'):
        raise ValueError('special pool revision mismatch')
    seen_keys, seen_agents, seen_cards = set(), set(), set()
    for pool in document.get('pools', []):
        _validate_pool(pool)
        if (not pool.get('pool_key') or pool['pool_key'] in seen_keys
                or type(pool.get('agent_id')) is not int or pool['agent_id'] < 90000
                or pool['agent_id'] in seen_agents):
            raise ValueError('duplicate or invalid special pool identity')
        if seen_cards.intersection(pool['member_card_ids']):
            raise ValueError('duplicate initial pool card')
        seen_keys.add(pool['pool_key']);seen_agents.add(pool['agent_id']);seen_cards.update(pool['member_card_ids'])
    if not document.get('pools') or document['pools'][0]['category'] != 'NEWEST':
        raise ValueError('newest must be the first pool')
    if sum(p['category'] == 'NEWEST' for p in document['pools']) != 1:
        raise ValueError('exactly one newest pool is required')
    ratings = document.get('all_member_ratings', {})
    if not seen_cards.issubset(ratings) or any(type(ratings[c].get('rating')) is not int for c in seen_cards):
        raise ValueError('missing developed card ratings')
    return document


@lru_cache(maxsize=1)
def load_data():
    if not DATA.exists():return None
    compressed = DATA.read_bytes()
    if len(compressed) > 8*1024*1024:raise ValueError('compressed pool plan limit')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(32*1024*1024+1)
    if len(raw) > 32*1024*1024:raise ValueError('expanded pool plan limit')
    return validate(json.loads(raw))


def _schema(conn):
    # Called only with a clean connection; schema creation does not own live writes.
    conn.executescript(managed.SCHEMA + SCHEMA)


def _check_registry(conn, pool):
    import pending_cards
    blocked = set(pool['member_card_ids']) & pending_cards.ids(conn)
    if blocked:
        raise ValueError('pool references pending cards: ' + ','.join(sorted(blocked, key=int)))
    for cid in pool['member_card_ids']:
        row = conn.execute('SELECT payload,card_type FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
        if not row or row[1] in ('Standard','UNKNOWN'):
            raise ValueError('pool references unavailable or ordinary card '+cid)
        payload = json.loads(row[0])
        if int(payload.get('gameplayer_id',{}).get('id',0)) != int(cid):
            raise ValueError('pool card identity mismatch '+cid)


def _template(conn):
    row = conn.execute('SELECT json FROM agents WHERE agent_id=7000').fetchone()
    if not row:row = conn.execute('SELECT json FROM agents ORDER BY agent_id LIMIT 1').fetchone()
    if not row:raise ValueError('native finite-agent template is absent')
    return json.loads(row[0])


def _put_pool(conn, pool):
    _check_registry(conn, pool)
    members_hash = _digest(sorted(pool['member_card_ids'], key=int))
    existing = conn.execute('SELECT agent_id,membership_hash,metadata FROM efootxi_special_pools WHERE pool_key=?',
                            (pool['pool_key'],)).fetchone()
    if existing:
        if existing[0] != pool['agent_id']:
            raise ValueError('published pool boundaries cannot be rewritten')
        actual = {r[0] for r in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0', (pool['agent_id'],))}
        current = json.loads(existing[2])
        if (current.get('initial_membership_hash') == members_hash
                and set(pool['member_card_ids']) <= actual
                and actual == set(current['member_card_ids'])
                and existing[1] == _digest(sorted(actual, key=int))):
            # Reinstalling the original data cannot undo a permitted rollover.
            return False
        if existing[1] != members_hash:
            raise ValueError('published pool boundaries cannot be rewritten')
        if actual != set(pool['member_card_ids']):raise ValueError('published pool membership was modified')
        conn.execute('UPDATE efootxi_special_pools SET cover_card_ids=?,metadata=? WHERE pool_key=?',
                     (canonical(pool['cover_card_ids']),canonical(pool),pool['pool_key']))
        return False
    aid = pool['agent_id']
    if conn.execute('SELECT 1 FROM agents WHERE agent_id=?', (aid,)).fetchone():
        raise ValueError('special agent id conflicts with an existing agent')
    native = copy.deepcopy(_template(conn))
    native.update(agent_id=aid, title=pool['title'], description='本期已完整收录的特殊球员。可单次或十连抽取，支持重置卡池。',
                  note_text='efootxi · https://github.com/maxlzyver/efootxi', acquired_list=[],use_count=0,
                  player_list_total=len(pool['member_card_ids']), can_reset='YES',agent_type='BOX_AGENT',
                  pickup_list=[],banner_a_pickup_list=[],banner_c_pickup_list=[],pickup_cardtype_list=[],
                  expiration_date=2147483647,start_date=0)
    counts=[0]*5
    for cid in pool['member_card_ids']:
        raw,=conn.execute('SELECT payload FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
        rarity=int(json.loads(raw).get('default_rarity',1))
        if not 1<=rarity<=5:raise ValueError('invalid native rarity')
        counts[rarity-1]+=1
    native.update(base_player_count=counts,remaining_player_count=list(counts))
    conn.execute('INSERT INTO agents VALUES(?,?)',(aid,canonical(native)))
    conn.execute('INSERT INTO managed_agents VALUES(?,?,1,0,?)',(aid,pool['title'],'LEAGUE_POSITION'))
    conn.executemany('INSERT INTO managed_members VALUES(?,?,1)',[(aid,cid) for cid in pool['member_card_ids']])
    types=pool.get('member_categories') or {cid:pool['category'] for cid in pool['member_card_ids']}
    conn.execute('INSERT INTO efootxi_special_pools VALUES(?,?,?,?,?,?,?,?)',
                 (pool['pool_key'],aid,pool['category'],pool.get('generation','v13'),members_hash,
                  canonical(pool['cover_card_ids']),canonical(types),canonical(pool)))
    return True


def _order_agents(conn, active):
    order = {category: index for index, category in enumerate(REGULAR)}
    category_by_agent = dict(conn.execute('SELECT agent_id,category FROM efootxi_special_pools'))
    return sorted(active, key=lambda aid: order.get(category_by_agent.get(aid), -1))


def _activate(conn, newest_id):
    import club_store as store
    import diy_cards
    retired = set()
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootxi_pool_merges'").fetchone():
        retired = {r[0] for r in conn.execute('SELECT source_agent_id FROM efootxi_pool_merges')}
    regular=[r[0] for r in conn.execute("SELECT agent_id FROM efootxi_special_pools WHERE category!='NEWEST' ORDER BY agent_id") if r[0] not in retired]
    # DIY stays first across future weekly newest rotations; draw ledgers and
    # the regular/newest membership boundaries remain separate.
    active=_order_agents(conn, dict.fromkeys(diy_cards.active_agent_ids(conn)+[newest_id]+regular))
    # Old definitions, members, consumed cards and receipts remain intact; only
    # the currently offered entry points are replaced.
    conn.execute('UPDATE managed_agents SET enabled=0')
    conn.executemany('UPDATE managed_agents SET enabled=1 WHERE agent_id=?',[(aid,) for aid in active])
    store.set_meta(conn,'league_position_agent_ids',canonical(active))
    prices=[]
    newest_size=conn.execute('SELECT count(*) FROM managed_members WHERE agent_id=?',(newest_id,)).fetchone()[0]
    for aid in active:
        entries=[]
        counts=((1,100),) if aid==newest_id and newest_size<10 else ((1,100),(10,900))
        for count,coin in counts:
            entries.append({'multiple_count':count,'price':{'can_use_coin':'YES','can_use_gp':'NO',
                'coin_price':coin,'coin_price_base':coin,'gp_price':0,'gp_price_base':0}})
        prices.append({'agent_id':aid,'discount_limit_count':0,'discount_use_count':0,'price_list':entries})
    store.set_meta(conn,'agent_price_list',canonical(prices))
    store.set_meta(conn,'agent_bonus_list','[]')
    store.set_meta(conn,'efootxi_newest_agent_id',str(newest_id))
    return active


def _regular_pools(conn, category, *, exclude=()):
    retired = {aid for aid, in conn.execute('SELECT source_agent_id FROM efootxi_pool_merges')}
    retired.update(exclude)
    return [json.loads(raw) for aid, raw in conn.execute(
        'SELECT agent_id,metadata FROM efootxi_special_pools WHERE category=? ORDER BY agent_id', (category,))
        if aid not in retired]


def _regular_metadata(conn, pool, members):
    ratings = {}
    for cid in members:
        row = conn.execute('SELECT json FROM efootxi_pool_ratings WHERE card_id=?', (cid,)).fetchone()
        if row is None:
            raise ValueError('missing developed rating for regular pool member ' + cid)
        ratings[cid] = json.loads(row[0])
    covers = sorted(members, key=lambda cid: (-ratings[cid]['rating'], int(cid)))[:3]
    label = pool['title'].split('（', 1)[0]
    return dict(pool, title=f'{label}（{len(members)}人）', member_card_ids=members,
                pool_size=len(members), cover_card_ids=covers, cover_ratings={cid: ratings[cid] for cid in covers})


def _append_regular(conn, pool, additions):
    aid = pool['agent_id']
    old = pool['member_card_ids']
    actual = {cid for cid, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0', (aid,))}
    if set(old) != actual or len(old) != len(actual) or actual.intersection(additions):
        raise ValueError('regular pool membership changed before rollover')
    initial_hash = pool.get('initial_membership_hash', _digest(sorted(old, key=int)))
    updated = _regular_metadata(conn, dict(pool, initial_membership_hash=initial_hash), old + additions)
    _validate_pool(updated)
    _check_registry(conn, updated)
    conn.executemany('INSERT INTO managed_members VALUES(?,?,1)', [(aid, cid) for cid in additions])
    categories = {cid: pool['category'] for cid in updated['member_card_ids']}
    conn.execute('UPDATE efootxi_special_pools SET membership_hash=?,cover_card_ids=?,member_categories=?,metadata=? WHERE agent_id=?',
                 (_digest(sorted(categories, key=int)), canonical(updated['cover_card_ids']),
                  canonical(categories), canonical(updated), aid))
    conn.execute('UPDATE managed_agents SET name=? WHERE agent_id=?', (updated['title'], aid))
    return updated


def _merge_into_regular(conn, category, candidates, consumed, generation, *, exclude=()):
    """Fill earlier eligible pools in order, retaining each existing agent ID."""
    import pending_cards

    blocked = pending_cards.ids(conn)
    candidates = set(candidates) - blocked
    pools = _regular_pools(conn, category, exclude=exclude)
    already_by_pool = {pool['agent_id']: set(pool['member_card_ids']) & candidates for pool in pools}
    for already in already_by_pool.values():
        candidates.difference_update(already)
    targets = []
    for pool in pools:
        # A quarantined old member already closes that pool. Do not put fresh
        # cards into it. Existing duplicate identities still stay unique.
        old = set(pool['member_card_ids'])
        capacity = 300 - len(old)
        additions = sorted(candidates, key=int)[:capacity] if not old & blocked else []
        if additions:
            pool = _append_regular(conn, pool, additions)
            candidates.difference_update(additions)
        if already_by_pool[pool['agent_id']] or additions:
            targets.append(pool)
    remaining = sorted(candidates, key=int)
    for offset in range(0, len(remaining), 300):
        members = remaining[offset:offset + 300]
        aid = max(91000, conn.execute('SELECT coalesce(max(agent_id),0)+1 FROM agents').fetchone()[0])
        pool = _regular_metadata(conn, dict(pool_key=f'regular-{category}-{aid}', agent_id=aid,
            category=category, generation=generation,
            title=f'{LABELS[category]} · {len(pools) + offset // 300 + 1:02d}'), members)
        _put_pool(conn, pool)
        targets.append(pool)
    for pool in targets:
        aid = pool['agent_id']
        conn.executemany('INSERT OR IGNORE INTO managed_consumed VALUES(?,?)',
                         [(aid, cid) for cid in pool['member_card_ids'] if cid in consumed])
        _refresh_pool_counts(conn,pool)
    return [pool['agent_id'] for pool in targets]


def add_regular_cards(conn, categories, ratings, generation):
    """Append restored historical cards within their catalogue transaction."""
    import club_store as store

    newest = int(store.get_meta(conn, 'efootxi_newest_agent_id', '0'))
    current = {cid for cid, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=?', (newest,))}
    conn.executemany('INSERT OR IGNORE INTO efootxi_pool_ratings VALUES(?,?)',
                     [(cid, canonical(value)) for cid, value in ratings.items()])
    targets = set()
    for category in REGULAR:
        members = {cid for cid, kind in categories.items() if kind == category} - current
        if members:
            targets.update(_merge_into_regular(conn, category, members, (), generation))
    active = set(json.loads(store.get_meta(conn, 'league_position_agent_ids', '[]')))
    if targets - active:
        _activate(conn, newest)


def _undo_followup_rollover(conn, anchor, previous_memberships):
    """Remove only proven appended suffixes, leaving existing receipts intact."""
    consumed=set()
    for aid,(previous_size,previous_hash) in previous_memberships.items():
        row=conn.execute('SELECT metadata,membership_hash FROM efootxi_special_pools WHERE agent_id=?',(aid,)).fetchone()
        if not row:
            continue
        pool=json.loads(row[0]); members=pool['member_card_ids']
        original,appended=members[:previous_size],members[previous_size:]
        category=pool['category']
        expected=sorted((cid for cid,kind in anchor['member_categories'].items()
                         if kind==category and cid not in original),key=int)
        if (category not in REGULAR or not appended or appended!=expected
                or _digest(original)!=previous_hash or row[1]!=_digest(sorted(members,key=int))):
            continue
        actual={cid for cid, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0',(aid,))}
        if actual!=set(members):
            continue
        consumed.update(cid for cid, in conn.execute('SELECT card_id FROM managed_consumed WHERE agent_id=?',(aid,))
                        if cid in appended)
        conn.executemany('DELETE FROM managed_members WHERE agent_id=? AND card_id=?',[(aid,cid) for cid in appended])
        restored=_regular_metadata(conn,pool,original)
        categories={cid:category for cid in original}
        conn.execute('UPDATE efootxi_special_pools SET membership_hash=?,cover_card_ids=?,member_categories=?,metadata=? WHERE agent_id=?',
                     (_digest(sorted(original,key=int)),canonical(restored['cover_card_ids']),
                      canonical(categories),canonical(restored),aid))
        conn.execute('UPDATE managed_agents SET name=? WHERE agent_id=?',(restored['title'],aid))
        _refresh_pool_counts(conn,restored)
    return consumed


def _refresh_pool_counts(conn,pool):
    aid=pool['agent_id']
    native=json.loads(conn.execute('SELECT json FROM agents WHERE agent_id=?',(aid,)).fetchone()[0])
    native.update(title=pool['title'],player_list_total=pool['pool_size'],
                  base_player_count=managed.counts(conn,aid,remaining=False),
                  remaining_player_count=managed.counts(conn,aid))
    conn.execute('UPDATE agents SET json=? WHERE agent_id=?',(canonical(native),aid))


def _repair_archives(conn):
    """Move previously published r1601 archive-only offers into earlier pools."""
    import pending_cards

    blocked = pending_cards.ids(conn)
    retired = {aid for aid, in conn.execute('SELECT source_agent_id FROM efootxi_pool_merges')}
    sources = [(aid, category, json.loads(raw)) for aid, category, raw in conn.execute(
        "SELECT agent_id,category,metadata FROM efootxi_special_pools WHERE pool_key LIKE 'archive-%' ORDER BY agent_id")
        if aid not in retired]
    excluded = {aid for aid, _, _ in sources}
    repaired = False
    for aid, category, pool in sources:
        if blocked.intersection(pool['member_card_ids']):
            continue
        consumed = {cid for cid, in conn.execute('SELECT card_id FROM managed_consumed WHERE agent_id=?', (aid,))}
        targets = _merge_into_regular(conn, category, pool['member_card_ids'], consumed, pool['generation'], exclude=excluded)
        conn.execute('INSERT INTO efootxi_pool_merges VALUES(?,?)', (aid, canonical(targets)))
        repaired = True
    return repaired


def repair_archive_pools(conn):
    """Resume migration on an installed save even when newest is unchanged."""
    import club_store as store

    if conn.in_transaction:
        raise ValueError('archive repair requires a clean transaction')
    _schema(conn)
    conn.execute('BEGIN IMMEDIATE')
    try:
        repaired = _repair_archives(conn)
        if repaired:
            _activate(conn, int(store.get_meta(conn, 'efootxi_newest_agent_id')))
        conn.commit()
        return repaired
    except Exception:
        conn.rollback()
        raise


def consolidate_regular(conn):
    """Merge project category fragments into <=300 pools, retaining old ledgers.

    Published source pools remain immutable and addressable by old receipts.
    Replacement pools inherit the union of consumed card identities. Only the
    active menu changes; this never resets an old draw or grants a player.
    """
    import pending_cards
    import club_store as store
    if conn.in_transaction:raise ValueError('pool merge requires a clean transaction')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_pool_merges(source_agent_id INTEGER PRIMARY KEY,target_agent_ids TEXT NOT NULL)')
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    try:
        retired={r[0] for r in conn.execute('SELECT source_agent_id FROM efootxi_pool_merges')}
        blocked=pending_cards.ids(conn)
        merged=[]
        for category in ('EPIC','SHOW_TIME'):
            pools=[(aid,json.loads(raw)) for aid,raw in conn.execute(
                'SELECT agent_id,metadata FROM efootxi_special_pools WHERE category=? ORDER BY agent_id',(category,)) if aid not in retired]
            fragments=[(aid,p) for aid,p in pools if p['pool_size']<300]
            if len(fragments)<2:continue
            members=sorted({cid for aid,p in fragments for cid in p['member_card_ids']} - blocked,key=int)
            consumed={cid for aid,p in fragments for cid, in conn.execute('SELECT card_id FROM managed_consumed WHERE agent_id=?',(aid,))}
            full=sum(p['pool_size']==300 for aid,p in pools)
            targets=[]
            source_ids=[aid for aid,p in fragments]
            for offset in range(0,len(members),300):
                chunk=members[offset:offset+300]
                aid=max(91000,int(conn.execute('SELECT coalesce(max(agent_id),0)+1 FROM agents').fetchone()[0]))
                ranks={cid:json.loads(conn.execute('SELECT json FROM efootxi_pool_ratings WHERE card_id=?',(cid,)).fetchone()[0]) for cid in chunk}
                covers=sorted(chunk,key=lambda cid:(-ranks[cid]['rating'],int(cid)))[:3]
                pool={'pool_key':'merge-'+_digest([source_ids,chunk]),'agent_id':aid,'category':category,
                    'generation':'20261030-consolidation','title':f'{LABELS[category]} · {full+offset//300+1:02d}（{len(chunk)}人）',
                    'member_card_ids':chunk,'pool_size':len(chunk),'cover_card_ids':covers,
                    'cover_ratings':{cid:ranks[cid] for cid in covers},'merged_source_agent_ids':source_ids}
                _put_pool(conn,pool)
                conn.executemany('INSERT OR IGNORE INTO managed_consumed VALUES(?,?)',[(aid,cid) for cid in chunk if cid in consumed])
                targets.append(aid)
            for aid in source_ids:
                conn.execute('INSERT INTO efootxi_pool_merges VALUES(?,?)',(aid,canonical(targets)))
            merged.append({'category':category,'sources':source_ids,'targets':targets,'cards':len(members),'consumed':len(consumed&set(members))})
        newest=int(store.get_meta(conn,'efootxi_newest_agent_id','0'))
        if merged:_activate(conn,newest)
        conn.commit()
        return {'merged':merged}
    except Exception:
        conn.rollback();raise


def install(conn, document=None):
    document=load_data() if document is None else validate(document)
    if document is None:return {'already_applied':True,'pools':0}
    if conn.in_transaction:raise ValueError('pool installation requires a clean transaction')
    _schema(conn)
    conn.execute('BEGIN IMMEDIATE')
    try:
        if conn.execute('SELECT 1 FROM efootxi_pool_revisions WHERE revision=?',(document['revision'],)).fetchone():
            import club_store as store
            active = json.loads(store.get_meta(conn, 'league_position_agent_ids', '[]'))
            ordered = _order_agents(conn, active)
            if ordered != active:
                store.set_meta(conn, 'league_position_agent_ids', canonical(ordered))
            conn.commit();return {'already_applied':True,'pools':len(document['pools'])}
        for cid,rating in document['all_member_ratings'].items():
            conn.execute('INSERT INTO efootxi_pool_ratings VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET json=excluded.json',(cid,canonical(rating)))
        for pool in document['pools']:_put_pool(conn,pool)
        newest=document['pools'][0]
        batch=_batch_digest(newest)
        previous=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',(newest['generation'],)).fetchone()
        if previous and previous!=(newest['agent_id'],batch):raise ValueError('newest generation was reused for different content')
        conn.execute('INSERT OR IGNORE INTO efootxi_pool_batches VALUES(?,?,?)',(newest['generation'],newest['agent_id'],batch))
        latest=conn.execute('SELECT agent_id FROM efootxi_pool_batches ORDER BY rowid DESC LIMIT 1').fetchone()[0]
        active=_activate(conn,latest)
        conn.execute('INSERT INTO efootxi_pool_revisions VALUES(?)',(document['revision'],))
        conn.commit()
        return {'already_applied':False,'pools':len(active),'newest_agent_id':latest,
                'cards':sum(p['pool_size'] for p in document['pools'])}
    except Exception:
        conn.rollback();raise


def rotate_newest(conn, batch, *, ratings):
    """Publish one verified weekly batch; archive only prior BT/ST/Epic cards.

    The collector supplies exact member types and completed source groups.
    Existing category pools retain their IDs, members and draw counters as
    old newest cards are appended. Prior POTW/UCL leave gacha.
    """
    batch=copy.deepcopy(batch)
    _validate_pool(batch)
    if batch['category']!='NEWEST':raise ValueError('rotation requires newest')
    if conn.in_transaction:raise ValueError('finish pending transaction before rotation')
    _schema(conn)
    digest=_batch_digest(batch)
    conn.execute('BEGIN IMMEDIATE')
    try:
        import club_store as store
        repaired = _repair_archives(conn)
        prior=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',(batch['generation'],)).fetchone()
        if prior:
            if prior[1]!=digest:raise ValueError('weekly generation changed after publication')
            if repaired:
                _activate(conn, int(store.get_meta(conn, 'efootxi_newest_agent_id')))
            conn.commit();return {'already_applied':True,'newest_agent_id':prior[0]}
        _check_registry(conn,batch)
        if not set(batch['member_card_ids']).issubset(ratings):raise ValueError('newest developed ratings missing')
        for cid,rating in ratings.items():
            if type(rating.get('rating')) is not int:raise ValueError('invalid developed rating')
            conn.execute('INSERT INTO efootxi_pool_ratings VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET json=excluded.json',(cid,canonical(rating)))
        old_id=int(store.get_meta(conn,'efootxi_newest_agent_id','0'))
        old=conn.execute('SELECT generation,member_categories FROM efootxi_special_pools WHERE agent_id=?',(old_id,)).fetchone()
        archived=[]
        if old:
            categories=json.loads(old[1])
            consumed={cid for cid, in conn.execute(
                'SELECT card_id FROM managed_consumed WHERE agent_id=?',(old_id,))}
            for category in REGULAR:
                candidates = [cid for cid, kind in categories.items() if kind == category]
                archived.extend(_merge_into_regular(conn, category, candidates, consumed, old[0]))
        next_id=max(91000,int(conn.execute('SELECT coalesce(max(agent_id),0)+1 FROM agents').fetchone()[0]))
        batch['agent_id']=next_id
        _put_pool(conn,batch)
        active=_activate(conn,next_id)
        conn.execute('INSERT INTO efootxi_pool_batches VALUES(?,?,?)',(batch['generation'],next_id,digest))
        conn.commit()
        return {'already_applied':False,'newest_agent_id':next_id,'archive_agent_ids':archived,'active_agent_ids':active}
    except Exception:
        conn.rollback();raise


def extend_newest(conn, batch, *, anchor_generation, ratings, previous_memberships=None):
    """Append a follow-up within one release while keeping the original box ID."""
    import club_store as store

    _validate_pool(batch)
    if batch['category']!='NEWEST' or batch['generation']==anchor_generation or conn.in_transaction:
        raise ValueError('newest extension requires a distinct batch and clean transaction')
    digest=_batch_digest(batch)
    additions=batch['member_card_ids']
    conn.execute('BEGIN IMMEDIATE')
    try:
        anchor=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',
                            (anchor_generation,)).fetchone()
        previous=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',
                              (batch['generation'],)).fetchone()
        if not anchor or previous and previous[1]!=digest:
            raise ValueError('unreviewed newest extension boundaries')
        aid,anchor_digest=anchor
        stored=conn.execute("SELECT metadata,membership_hash FROM efootxi_special_pools WHERE agent_id=? AND category='NEWEST'", (aid,)).fetchone()
        if not stored:
            raise ValueError('newest anchor box is missing')
        pool=json.loads(stored[0]); members=pool['member_card_ids']
        actual={cid for cid, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0',(aid,))}
        if actual!=set(members) or stored[1]!=_digest(sorted(actual,key=int)):
            raise ValueError('newest anchor membership changed')
        if previous and previous[0]==aid and set(additions)<=actual:
            conn.commit();return {'already_applied':True,'newest_agent_id':aid}
        original_digest=pool.get('initial_batch_digest') or _batch_digest(pool)
        if original_digest!=anchor_digest or actual.intersection(additions):
            raise ValueError('newest anchor or extension was modified')
        old_aid=previous[0] if previous else aid
        if int(store.get_meta(conn,'efootxi_newest_agent_id','0'))!=old_aid:
            raise ValueError('extension cannot reopen an unrelated newest box')
        if previous:
            # r1602 incorrectly rotated this same follow-up into its own box.
            # Retain its receipts and transfer only its consumed entries.
            old=conn.execute("SELECT metadata FROM efootxi_special_pools WHERE agent_id=? AND category='NEWEST'", (old_aid,)).fetchone()
            if not old or _batch_digest(json.loads(old[0]))!=digest:
                raise ValueError('unexpected previous follow-up box')
            consumed={cid for cid, in conn.execute('SELECT card_id FROM managed_consumed WHERE agent_id=?',(old_aid,))}
            conn.executemany('INSERT OR IGNORE INTO managed_consumed VALUES(?,?)',
                             [(aid,cid) for cid in additions if cid in consumed])
            restored_consumed=_undo_followup_rollover(conn,pool,previous_memberships or {})
            conn.executemany('INSERT OR IGNORE INTO managed_consumed VALUES(?,?)',
                             [(aid,cid) for cid in restored_consumed])
        members=members+additions
        categories=dict(pool['member_categories'],**batch['member_categories'])
        covers=pool['cover_card_ids']
        if len(covers)<3:
            covers=covers+batch['cover_card_ids'][:3-len(covers)]
        updated=dict(pool,member_card_ids=members,pool_size=len(members),member_categories=categories,
                     initial_batch_digest=anchor_digest,
                     source_groups=pool['source_groups']+batch['source_groups'],cover_card_ids=covers,
                     cover_ratings={cid:pool['cover_ratings'][cid] if cid in pool['cover_ratings'] else ratings[cid] for cid in covers})
        _validate_pool(updated)
        _check_registry(conn,updated)
        conn.executemany('INSERT INTO managed_members VALUES(?,?,1)',[(aid,cid) for cid in additions])
        conn.executemany('INSERT INTO efootxi_pool_ratings VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET json=excluded.json',
                         [(cid,canonical(ratings[cid])) for cid in additions])
        conn.execute('UPDATE efootxi_special_pools SET membership_hash=?,cover_card_ids=?,member_categories=?,metadata=? WHERE agent_id=?',
                     (_digest(sorted(members,key=int)),canonical(covers),canonical(categories),canonical(updated),aid))
        _refresh_pool_counts(conn,updated)
        conn.execute('INSERT OR REPLACE INTO efootxi_pool_batches VALUES(?,?,?)',(batch['generation'],aid,digest))
        active=_activate(conn,aid)
        conn.commit();return {'already_applied':False,'newest_agent_id':aid,'archive_agent_ids':[],'active_agent_ids':active}
    except Exception:
        conn.rollback();raise


def representatives(conn, agent_id):
    row = None
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootxi_special_pools'").fetchone():
        row=conn.execute('SELECT cover_card_ids FROM efootxi_special_pools WHERE agent_id=?',(agent_id,)).fetchone()
    if row:
        return json.loads(row[0])
    import diy_cards
    return diy_cards.representatives(conn, agent_id)


def quarantine_incomplete_seed(conn, *, fresh_seed=False):
    """Build-time only: quarantine incomplete non-POTW/UCL placeholders.

    The complete primary-source records are still capped at one and are not
    POTW/UCL. Their original rows are retained in a pending table. This function
    is deliberately absent from runtime startup. Only factory receipts for
    unpublished gifts are removed, so a future verified completion can arrive.
    """
    if not fresh_seed:raise ValueError('placeholder quarantine requires an explicit fresh build seed')
    if conn.in_transaction:raise ValueError('finish the seed transaction first')
    import club_store as store
    pending=pending_definitions()
    def references(value):
        if isinstance(value,dict):
            ident=value.get('gameplayer_id')
            if isinstance(ident,dict) and str(ident.get('id')) in pending:return True
            return any(references(v) for v in value.values())
        return isinstance(value,list) and any(references(v) for v in value)
    if any(references(squad) for squad in store.squads(conn)):
        raise ValueError('pending placeholder is referenced by the fresh starting squad')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_pending_cards(card_id TEXT PRIMARY KEY,reason TEXT NOT NULL,registry_row TEXT NOT NULL)')
    conn.execute('BEGIN IMMEDIATE')
    try:
        removed={'definitions':0,'owned':0,'reserve':0,'memberships':0,'factory_gift_receipts':0}
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in tables:
            if table.endswith('_receipts') and table!='efootxi_weekly_receipts' and conn.execute('SELECT 1 FROM "'+table.replace('"','""')+'" LIMIT 1').fetchone():
                raise ValueError('fresh quarantine refuses a save with live operation receipts')
        for cid,definition in pending.items():
            owned=list(conn.execute('SELECT json,source FROM gameplayers WHERE id=?',(int(cid),)))
            for raw,source in owned:
                player=json.loads(raw)
                if source!='efootxi:reserve-gift:v1' or any(player.get(field,0) for field in ('games','goal','assist','red_card')) or player.get('additional_skill_id'):
                    raise ValueError('pending card is not an untouched factory gift: '+cid)
            if 'efootxi_released_players' in tables and conn.execute('SELECT 1 FROM efootxi_released_players WHERE id=?',(int(cid),)).fetchone():
                raise ValueError('fresh quarantine refuses a live release tombstone')
            row=conn.execute('SELECT * FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
            if row:
                conn.execute('INSERT OR IGNORE INTO efootxi_pending_cards VALUES(?,?,?)',
                             (cid,definition['reason'],canonical(list(row))))
            else:
                conn.execute('INSERT OR IGNORE INTO efootxi_pending_cards VALUES(?,?,?)',
                             (cid,definition['reason'],canonical(definition)))
            removed['memberships']+=conn.execute('DELETE FROM managed_members WHERE card_id=?',(cid,)).rowcount
            removed['owned']+=conn.execute('DELETE FROM gameplayers WHERE id=?',(int(cid),)).rowcount
            if 'player_pool' in tables:
                removed['reserve']+=conn.execute('DELETE FROM player_pool WHERE id=?',(int(cid),)).rowcount
            removed['definitions']+=conn.execute('DELETE FROM managed_cards WHERE card_id=?',(cid,)).rowcount
            if 'efootxi_reserve_gifts' in tables:
                removed['factory_gift_receipts']+=conn.execute('DELETE FROM efootxi_reserve_gifts WHERE card_id=?',(cid,)).rowcount
        # Two inherited UNKNOWN definitions have no verified policy. They may
        # be starter instances, so keep owned copies and remove only acquisition
        # entries. Ordinary verified one-level POTW/UCL are never selected here.
        unknown=list(conn.execute("SELECT card_id FROM managed_cards WHERE card_type='UNKNOWN'"))
        for cid, in unknown:
            row=conn.execute('SELECT * FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
            conn.execute('INSERT OR IGNORE INTO efootxi_pending_cards VALUES(?,?,?)',
                         (cid,'inherited UNKNOWN definition without verified native policy',canonical(list(row))))
            removed['memberships']+=conn.execute('DELETE FROM managed_members WHERE card_id=?',(cid,)).rowcount
            removed['definitions']+=conn.execute('DELETE FROM managed_cards WHERE card_id=?',(cid,)).rowcount
        removed['unknown_definitions']=len(unknown)
        conn.commit();return removed
    except Exception:
        conn.rollback();raise


def effective_policy(conn, document):
    """Exclude only explicitly quarantined definitions from new gift requirements."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootxi_pending_cards'").fetchone():return document
    excluded={r[0] for r in conn.execute('SELECT card_id FROM efootxi_pending_cards')
              if r[0] not in document['cards'] or document['cards'][r[0]][1]<=1}
    if not excluded.intersection(document['cards']):return document
    result=copy.deepcopy(document)
    result['cards']={cid:row for cid,row in document['cards'].items() if cid not in excluded}
    if 'labels' in result:result['labels']={cid:row for cid,row in result['labels'].items() if cid not in excluded}
    return result
