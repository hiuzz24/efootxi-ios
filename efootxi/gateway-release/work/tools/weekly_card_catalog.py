"""Reviewed weekly definitions on top of the immutable r1525 catalogues.

This data-only importer never rewrites owned cards or old pool membership.
Official campaign labels are provenance only. Every complete admitted definition
uses the project's pools/GP shop and the existing special-card gift policy.
"""
from __future__ import annotations
import functools
import gzip
import json
import time
from pathlib import Path
import player_migration
import selected_weekly as selected

DATA_FILE=Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-weekly-cards-20261107.json.gz'
FOLLOWUP_FILE=DATA_FILE.with_name('efootxi-weekly-cards-20261109.json.gz')
COMPLETION_FILE=FOLLOWUP_FILE.with_name('efootxi-weekly-cards-20261109-completion.json.gz')
NOVEMBER_12_FILE=FOLLOWUP_FILE.with_name('efootxi-weekly-cards-20261112.json.gz')
NOVEMBER_19_FILE=FOLLOWUP_FILE.with_name('efootxi-weekly-cards-20261119.json.gz')
NOVEMBER_19_COMPLETION_FILE=FOLLOWUP_FILE.with_name('efootxi-weekly-cards-20261119-completion.json.gz')
NOVEMBER_19_BECKHAM_FILE=FOLLOWUP_FILE.with_name('efootxi-weekly-cards-20261119-beckham.json.gz')
REPAIR_FILE=FOLLOWUP_FILE.with_name('efootxi-reviewed-card-restorations.json.gz')
HISTORICAL_FILE=FOLLOWUP_FILE.with_name('efootxi-reviewed-historical-cards.json.gz')
JACKSON_CARD_ID = '52912655050310'
JACKSON_GRANT_REVISION = '8e6a917536232d372151f1607213adf94ba7a8edf00143d8d146237753491e5a'
MARKER='efootxi_weekly_cards_v1'
BACKUP_REVISION='weekly-cards-20261120-reward-and-grant-repair'
# Ordered regular-pool boundaries reproduced from the formal seed after the
# first 1.6 rotation, before r1602 mistakenly rotated the Monday supplement.
R1602_ROLLOVER_PREFIXES={
    98015:(255,'eceb69efc5f533effec41780a6c274608462690dc64596ddf8260d9f47b50ece'),
    98016:(72,'196db677cc366d77356e1e640d21cedb0778ef5f81a77d5cd43ee88d5990ba1d'),
}
SCHEMA='''
CREATE TABLE IF NOT EXISTS efootxi_weekly_card_versions(revision TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS efootxi_weekly_card_registry(
 card_id TEXT PRIMARY KEY,payload_sha256 TEXT NOT NULL,revision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_weekly_card_staging(
 card_id TEXT PRIMARY KEY,json TEXT NOT NULL,revision TEXT NOT NULL);
'''


def validate_data(data):
    if (not isinstance(data,dict)or data.get('schema')!=1
            or data.get('kind')!='reviewed-weekly-card-catalog-v1'
            or data.get('revision')!=selected.digest({k:v for k,v in data.items()if k!='revision'})
            or not isinstance(data.get('cards'),dict)
            or not isinstance(data.get('staging'),dict)
            or not isinstance(data.get('resolved_existing_ids'),list)):
        raise ValueError('invalid weekly card catalogue integrity')
    if set(data.get('resolved_existing_definitions',{}))!=set(data['resolved_existing_ids']):
        raise ValueError('missing resolved-definition evidence')
    standard = data.get('standard_cards', {})
    if (not isinstance(standard, dict) or len(standard) > 300
            or type(data.get('gift_to_warehouse', False)) is not bool
            or standard.keys() & (data['cards'].keys() | data['staging'].keys())):
        raise ValueError('invalid weekly standard card or warehouse partition')
    for cid, row in standard.items():
        if (not isinstance(cid, str) or not cid.isascii() or not cid.isdecimal()
                or str(int(cid)) != cid or not 0 < int(cid) < 1 << 40):
            raise ValueError('invalid weekly standard card identity')
        selected.validate_definition(cid, row, 'Standard', 'STANDARD')
    surrogate={k:data[k]for k in ('schema','generation','cards')}
    surrogate.update(kind='reviewed-selected-weekly-v1',selection_ids=list(data['cards']),pending={})
    surrogate['revision']=selected.digest(surrogate)
    selected.validate_data(surrogate)
    # Compatibility field only: official reward labels never gate admitted
    # cards, and every complete definition must use the project routes.
    available=data.get('acquisition_ids');rewards=data.get('deferred_reward_ids',[])
    if (not isinstance(available,list)or not available or len(available)>300
            or len(set(available))!=len(available)or set(available)!=set(data['cards'])
            or not isinstance(rewards,list)or rewards
            or set(data['staging'])&set(data['cards'])):
        raise ValueError('invalid weekly acquisition boundary')
    for cid,row in definitions(data).items():
        evidence=row['evidence']
        if (evidence.get('native_mapping_verified')is not True
                or evidence.get('level_cap_confirmed')is not True
                or evidence.get('exact_native_record')is not True
                or not selected._hex(evidence.get('native_record_sha256'))):
            raise ValueError('incomplete weekly evidence: '+cid)
        code=evidence.get('sourceDisplayRarityCode')
        if type(code)is not int or not 0<=code<=4:
            raise ValueError('missing exact native display rarity source: '+cid)
    return data


def definitions(data):
    return data['cards'] | data.get('standard_cards', {})


def resolved_existing_ids(conn,data=None):
    data=load_data()if data is None else data
    # Read-only callers can run before the catalogue schema is installed.
    # An absent registry supplies no proof for releasing a pending card.
    if data is None or not selected._table(conn,'managed_cards'):return set()
    result=set()
    for cid,evidence in data['resolved_existing_definitions'].items():
        row=conn.execute('SELECT payload FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
        if row and selected.digest(json.loads(row[0]))==evidence['payload_sha256']:result.add(cid)
    return result


@functools.lru_cache(maxsize=1)
def load_data():
    return _load_file(DATA_FILE)


def _load_file(path):
    if not path.is_file():return None
    with gzip.open(path,'rb')as stream:raw=stream.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:raise ValueError('weekly catalogue size limit')
    return validate_data(json.loads(raw))


@functools.lru_cache(maxsize=1)
def load_followup():
    return _load_file(FOLLOWUP_FILE)


@functools.lru_cache(maxsize=1)
def load_completion():
    return _load_file(COMPLETION_FILE)


def _publications():
    batches=(load_data(),load_followup())
    if batches[1] is not None:
        batches+=(load_completion(),)
    if batches[0] is not None:
        batches+=(_november_12(),)
    previous = tuple(data for data in batches if data is not None)
    # The November 7–12 catalogues were supplements to the same offered pool.
    publications = [(batch, previous[0]['generation'] if index else None)
                    for index, batch in enumerate(previous)]
    current = _november_19()
    if current is not None:
        publications.append((current, None))
        completion = _november_19_completion()
        if completion is not None:
            publications.append((completion, current['generation']))
        beckham = _november_19_beckham()
        if beckham is not None:
            publications.append((beckham, current['generation']))
    return publications


@functools.lru_cache(maxsize=1)
def _november_12():
    return _load_file(NOVEMBER_12_FILE)


@functools.lru_cache(maxsize=1)
def _november_19():
    return _load_file(NOVEMBER_19_FILE)


@functools.lru_cache(maxsize=1)
def _november_19_completion():
    return _load_file(NOVEMBER_19_COMPLETION_FILE)


@functools.lru_cache(maxsize=1)
def _november_19_beckham():
    return _load_file(NOVEMBER_19_BECKHAM_FILE)


@functools.lru_cache(maxsize=1)
def _restorations():
    data = _load_file(REPAIR_FILE)
    if data is not None and (set(data['cards']) != {JACKSON_CARD_ID} or data['staging']):
        raise ValueError('Unexpected exact-card restoration list')
    return data


@functools.lru_cache(maxsize=1)
def _historical_restorations():
    return _load_file(HISTORICAL_FILE)


def _restoration_documents():
    return tuple(data for data in (_restorations(), _historical_restorations()) if data is not None)


def documents():
    return tuple(batch for batch, _ in _publications()) + _restoration_documents()


def extend_policy(document,data=None):
    if data is None:
        for batch in documents():
            document=extend_policy(document,batch)
        return document
    data=validate_data(data)
    return selected.extend_definition_policy(document, definitions(data))


def _jackson_grant(conn):
    if not all(selected._table(conn, table) for table in ('efootxi_selected_gifts', 'efootxi_reserve_gifts')):
        return None
    row = conn.execute(
        'SELECT p.id,p.serial,p.json FROM efootxi_selected_gifts g '
        'JOIN efootxi_reserve_gifts r USING(card_id,serial) '
        'JOIN gameplayers p ON p.id=CAST(g.card_id AS INTEGER) AND p.serial=g.serial '
        "WHERE g.card_id=? AND g.status='granted' AND r.policy_sha256=? AND p.source=?",
        (JACKSON_CARD_ID, JACKSON_GRANT_REVISION, player_migration.GIFT_SOURCE),
    ).fetchone()
    if row:
        pid, serial, raw = row
        payload = json.loads(raw)
        if (payload.get('_selected_weekly_generation') == 'restored-20261023'
                and payload.get('gameplayer_id') == {'id': pid, 'serial': serial}):
            return pid, serial
    return None


def _withdraw_jackson_grant(conn):
    if _jackson_grant(conn) is None:
        return 0
    from player_release import remove_owned_instances

    conn.execute('BEGIN IMMEDIATE')
    try:
        player = _jackson_grant(conn)
        if player is not None:
            remove_owned_instances(conn, [player], int(time.time()))
            conn.execute("UPDATE efootxi_selected_gifts SET status='withdrawn' WHERE card_id=? AND serial=?",
                         (JACKSON_CARD_ID, player[1]))
        conn.commit()
        return int(player is not None)
    except Exception:
        conn.rollback()
        raise


def pending(conn,data=None,*,publish=True):
    if data is None:
        if _jackson_grant(conn) is not None:
            return True
        if any(pending(conn, repairs, publish=False) for repairs in _restoration_documents()):
            return True
        published_agents = {}
        for batch, extension_of in _publications():
            if pending(conn, batch):
                return True
            generation = batch['generation']
            agent_id, = conn.execute('SELECT agent_id FROM efootxi_pool_batches WHERE generation=?',
                                     (generation,)).fetchone()
            if extension_of is not None and agent_id != published_agents[extension_of]:
                return True
            published_agents[generation] = agent_id
        return False
    data=validate_data(data)
    if data.get('gift_to_warehouse') and not player_migration.placement_applied(conn, revision=data['revision']):
        return True
    if not selected._table(conn, 'efootxi_weekly_card_versions'):return True
    if publish and not selected._table(conn, 'efootxi_pool_batches'):return True
    return (not conn.execute('SELECT 1 FROM efootxi_weekly_card_versions WHERE revision=?',(data['revision'],)).fetchone()
            or any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in definitions(data))
            or (publish and not conn.execute('SELECT 1 FROM efootxi_pool_batches WHERE generation=?',
                                           (data['generation'],)).fetchone()))


def _developed_ratings(cards, members):
    import native_overall
    import recommended_allocation

    ratings = {}
    for cid in members:
        row = cards[cid]
        base, cap = row['payload']['parameters'], row['policy'][1]
        params, spent = recommended_allocation.apply_to_parameters(base, base[0], 2 * (cap - 1))
        ratings[cid] = {'rating': native_overall.rating(params), 'origin': 'native-recommended',
                        'parameters_sha256': selected.digest(params), 'level': cap, 'position': base[0],
                        'allocation_policy': recommended_allocation.POLICY, 'allocation': spent}
    return ratings


def _publish(conn,data,*,extension_of=None):
    import special_pools
    members=data['acquisition_ids']
    categories={cid:data['cards'][cid]['subtype']for cid in members}
    groups=[{'id':'project-weekly-'+data['generation'],'card_ids':members,'complete':True,'released':True,
             'source_scope':'Reviewed project collection, not an official pack or official probabilities'}]
    batch={'generation':data['generation'],'member_card_ids':members,'member_categories':categories,'source_groups':groups}
    previous=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',(data['generation'],)).fetchone()
    if previous and extension_of is None:
        if previous[1]!=special_pools._batch_digest(batch):raise ValueError('published weekly members changed')
        special_pools.repair_archive_pools(conn)
        return {'already_applied':True,'newest_agent_id':previous[0]}
    ratings=_developed_ratings(data['cards'], members)
    covers=sorted(members,key=lambda cid:(-ratings[cid]['rating'],int(cid)))[:3]
    batch.update(pool_key='newest-'+data['generation'],agent_id=0,category='NEWEST',title='newest',
                 pool_size=len(members),cover_card_ids=covers,cover_ratings={cid:ratings[cid]for cid in covers})
    if extension_of is not None:
        repair = R1602_ROLLOVER_PREFIXES if (extension_of,data['generation']) == (
            'weekly-20261107-f1e4b56d7ab2','weekly-20261109-c5c113eb0f14') else None
        return special_pools.extend_newest(conn,batch,anchor_generation=extension_of,ratings=ratings,
                                          previous_memberships=repair)
    # Rotation appends eligible cards to existing regular pools in place.
    return special_pools.rotate_newest(conn,batch,ratings=ratings)


def install(conn,data=None,*,fail_after=None,extension_of=None,publish=True):
    import club_store as store
    import player_parameters
    import inventory_policy
    if data is None:
        results=[install(conn,batch,fail_after=fail_after,extension_of=extension_of)
                 for batch,extension_of in _publications()]
        summary = results[-1] if results else {'available':False,'inserted':0,'corrected':0,'gifted':0}
        repairs = [install(conn, batch, fail_after=fail_after, publish=False) for batch in _restoration_documents()]
        if repairs:
            results.extend(repairs)
            summary = dict(summary, available=True, restored_definitions=sum(r['definitions'] for r in repairs))
        withdrawn = _withdraw_jackson_grant(conn)
        return dict(summary, **{key:sum(r[key] for r in results) for key in ('inserted','corrected','gifted')},
                    moved_to_main_list=sum(r.get('moved_to_main_list', 0) for r in results),
                    withdrawn_restoration_gifts=withdrawn,
                    already_applied=not withdrawn and all(r['already_applied'] for r in results))
    data=validate_data(data)
    if conn.in_transaction:raise ValueError('weekly install requires a clean transaction')
    if not selected._table(conn,'efootxi_selected_gifts'):raise ValueError('install formal selected catalogue first')
    conn.execute('BEGIN IMMEDIATE')
    try:
        if not publish and not pending(conn, data, publish=False):
            conn.commit()
            return {'already_applied':True, 'inserted':0, 'corrected':0, 'gifted':0,
                    'definitions':len(definitions(data))}
        for statement in SCHEMA.split(';'):
            if statement.strip():conn.execute(statement)
        already=bool(conn.execute('SELECT 1 FROM efootxi_weekly_card_versions WHERE revision=?',(data['revision'],)).fetchone())
        inserted=corrected=gifted=0
        cards = definitions(data)
        policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),'cards':{cid:r['policy']for cid,r in cards.items()}}
        for n, (cid, row) in enumerate(sorted(cards.items(), key=lambda item: int(item[0])), 1):
            payload = selected.compact(row['payload'])
            fingerprint = selected.digest(row['payload'])
            metadata = (row['kind'], row['subtype'], selected.compact(row['evidence']))
            old = conn.execute('SELECT payload,card_type,subtype,evidence FROM managed_cards WHERE card_id=?',
                               (cid,)).fetchone()
            if old:
                previous = json.loads(old[0])
                identity = previous.get('gameplayer_id') if isinstance(previous, dict) else None
                if not isinstance(identity, dict) or str(identity.get('id')) != cid:
                    raise ValueError('weekly registry card identity mismatch: ' + cid)
                # The verified update is authoritative for this exact catalogue ID.
                # Existing owned instances have independent rows and serials.
                if selected.digest(previous) != fingerprint or old[1:] != metadata:
                    conn.execute('UPDATE managed_cards SET fingerprint=?,payload=?,card_type=?,subtype=?,evidence=? WHERE card_id=?',
                                 (fingerprint, payload, *metadata, cid))
                    corrected += 1
            else:
                conn.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)', (cid, fingerprint, payload, *metadata))
                inserted += 1
            conn.execute('INSERT OR REPLACE INTO efootxi_weekly_card_registry VALUES(?,?,?)',(cid,fingerprint,data['revision']))
            if cid in data['acquisition_ids']:
                for table in ('efootxi_pending_cards','efootxi_selected_pending'):
                    conn.execute('DELETE FROM '+table+' WHERE card_id=?',(cid,))
                # Qualifying cards use the existing grant and release ledgers.
                # An owned copy can satisfy the grant without a legacy receipt.
                if inventory_policy.eligible(cid, row):
                    gifted += selected._gift(conn, cid, row, policy, data, restore_missing=True)
            if fail_after is not None and n==fail_after:raise RuntimeError('injected weekly installation interruption')
        # Test builds put this revision's gifts in reserve. The gift receipt
        # binds the repair to the exact copy created by the affected batch.
        moved = (player_migration.move_gifts_to_main_list(conn, revision=data['revision'])
                 if data.get('gift_to_warehouse') else 0)
        for cid in resolved_existing_ids(conn,data):
            conn.execute('DELETE FROM efootxi_pending_cards WHERE card_id=?',(cid,))
        if publish:
            conn.execute('DELETE FROM efootxi_weekly_card_staging')
            conn.executemany('INSERT INTO efootxi_weekly_card_staging VALUES(?,?,?)',
                             [(cid,selected.compact(row),data['revision'])for cid,row in data['staging'].items()])
        else:
            import special_pools

            categories = {cid: cards[cid]['subtype'] for cid in data['acquisition_ids']
                          if cards[cid]['subtype'] in special_pools.REGULAR}
            if categories:
                special_pools.add_regular_cards(conn, categories, _developed_ratings(cards, categories),
                                               data['generation'])
        conn.execute('INSERT OR IGNORE INTO efootxi_weekly_card_versions VALUES(?)',(data['revision'],))
        if publish:
            store.set_meta(conn,MARKER,data['revision'])
        conn.commit()
    except Exception:
        conn.rollback();raise
    rotation=_publish(conn,data,extension_of=extension_of) if publish else {'already_applied': True}
    return {'available':True,'already_applied':already and rotation['already_applied'] and not moved,
            'inserted':inserted,'corrected':corrected,'gifted':gifted,'moved_to_main_list':moved,
            'definitions':len(cards),'acquisition_count':len(data['acquisition_ids']),
            'staged':len(data['staging']),'rotation':rotation,'revision':data['revision']}
