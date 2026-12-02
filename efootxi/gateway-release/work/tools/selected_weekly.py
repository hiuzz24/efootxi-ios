"""Reviewed selected-card definitions, durable gifts and resumable rotation.

Only the packaged reviewed manifest authorizes registry corrections. Existing
owned copies, training, skills, serials and currency are never rewritten here.
Uncompiled sources remain explicit pending evidence, outside acquisitions.
"""
from __future__ import annotations

import copy
import functools
import gzip
import hashlib
import json
from pathlib import Path
import time

DATA_FILE=Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-selected-weekly.json.gz'
MARKER='efootxi_selected_weekly_v1'
BACKUP_REVISION='selected-weekly-20261030-feedback-v1'
MAX_BYTES=4*1024*1024
FAMILIES={48:('Trending','TRENDING'),49:('Trending','TRENDING'),
          80:('Epic','EPIC'),81:('Epic','BIG_TIME'),96:('Highlight','HIGHLIGHT'),97:('Highlight','SHOW_TIME')}
SCHEMA='''
CREATE TABLE IF NOT EXISTS efootxi_selected_registry(
 card_id TEXT PRIMARY KEY,payload_sha256 TEXT NOT NULL,source_sha256 TEXT NOT NULL,revision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_selected_gifts(
 card_id TEXT PRIMARY KEY,serial INTEGER,status TEXT NOT NULL,granted_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_selected_versions(revision TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS efootxi_selected_pending(
 card_id TEXT PRIMARY KEY,reasons TEXT NOT NULL,source_sha256 TEXT NOT NULL,revision TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_pending_cards(
 card_id TEXT PRIMARY KEY,reason TEXT NOT NULL,registry_row TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_reserve_gifts(
 card_id TEXT PRIMARY KEY,serial INTEGER NOT NULL,policy_sha256 TEXT NOT NULL,granted_at INTEGER NOT NULL);
'''


def compact(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(value):return hashlib.sha256(compact(value).encode('utf8')).hexdigest()


def _hex(value):return isinstance(value,str)and len(value)==64 and all(c in '0123456789abcdef'for c in value)


def validate_definition(cid, row, kind, family):
    import player_parameters

    facts, payload = row.get('policy'), row.get('payload')
    player_parameters.validate_policy({'schema': 1, 'columns': list(player_parameters.POLICY_COLUMNS),
                                       'cards': {cid: facts}})
    if (row.get('kind') != kind or row.get('subtype') != family or facts[0] != kind
            or not isinstance(row.get('label'), list) or len(row['label']) != 2
            or not isinstance(row['label'][0], str) or not row['label'][0]
            or not isinstance(row.get('zh_name'), str)
            or not isinstance(payload, dict) or payload.get('gameplayer_id') != {'id': int(cid), 'serial': 0}
            or not isinstance(payload.get('parameters'), list) or len(payload['parameters']) != 147
            or any(type(v) is not int for v in payload['parameters'])
            or (payload.get('level_info') or {}).get('level') != 1
            or payload['level_info'].get('level_limit') != facts[1]
            or [payload['parameters'][i] for i in (43, 33, 45, 61, 62)] != facts[2:]
            or payload.get('play_style') != facts[5:] or payload.get('additional_skill_id')
            or payload.get('additional_position') or not _hex((row.get('evidence') or {}).get('source_sha256'))):
        raise ValueError('invalid reviewed selected definition: ' + cid)
    boosts = payload.get('initial_booster_id_list')
    if (not isinstance(boosts, list) or len(boosts) != 3 or boosts[2] != 0
            or payload['parameters'][144:147] != boosts
            or any(type(v) is not int or not 0 <= v <= limit for v, limit in zip(boosts, (255, 1023, 1023)))):
        raise ValueError('invalid reviewed selected native booster IDs: ' + cid)
    for key in ('previous_definition_sha256', 'previous_normalized_definition_sha256'):
        previous = row.get(key)
        if previous is not None and not _hex(previous):
            raise ValueError('invalid reviewed correction origin')
    previous_facts = row.get('previous_policy')
    if previous_facts is not None:
        player_parameters.validate_policy({'schema': 1, 'columns': list(player_parameters.POLICY_COLUMNS),
                                           'cards': {cid: previous_facts}})


def validate_data(data):
    if (not isinstance(data,dict)or data.get('schema')!=1
            or data.get('kind')!='reviewed-selected-weekly-v1'
            or data.get('revision')!=digest({k:v for k,v in data.items()if k!='revision'})
            or not isinstance(data.get('generation'),str)or not data['generation']
            or not isinstance(data.get('selection_ids'),list)or not 1<=len(data['selection_ids'])<=300
            or len(set(data['selection_ids']))!=len(data['selection_ids'])
            or not isinstance(data.get('cards'),dict)or not isinstance(data.get('pending'),dict)
            or set(data['cards'])&set(data['pending'])
            or set(data['cards'])|set(data['pending'])!=set(data['selection_ids'])):
        raise ValueError('invalid reviewed selected-weekly manifest')
    for cid in data['selection_ids']:
        if (not isinstance(cid,str)or not cid.isascii()or not cid.isdecimal()
                or str(int(cid))!=cid or not 0<int(cid)<2**63 or int(cid)>>40&255 not in FAMILIES):
            raise ValueError('invalid selected full-card identity')
    for cid,row in data['cards'].items():
        validate_definition(cid, row, *FAMILIES[(int(cid) >> 40) & 255])
    for cid,row in data['pending'].items():
        if (not isinstance(row,dict)or not isinstance(row.get('reasons'),list)or not row['reasons']
                or any(not isinstance(v,str)or not v for v in row['reasons'])
                or not _hex(row.get('source_sha256'))):raise ValueError('invalid pending selected definition: '+cid)
    return data


@functools.lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():return None
    with gzip.open(DATA_FILE,'rb')as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('selected manifest size limit')
    return validate_data(json.loads(raw))


def is_reserved_id(card_id):
    data=load_data()
    return data is not None and str(card_id)in data['selection_ids']


def extend_policy(document,data=None):
    data=load_data()if data is None else validate_data(data)
    if data is None:return document
    return extend_definition_policy(document, data['cards'])


def extend_definition_policy(document, cards):
    import player_parameters

    out=dict(document,cards=dict(document['cards']),labels=dict(document.get('labels')or{}))
    for cid,row in cards.items():
        old=out['cards'].get(cid)
        if old is not None and old!=row['policy'] and old!=row.get('previous_policy'):
            raise ValueError('selected policy conflicts with an unreviewed existing card: '+cid)
        out['cards'][cid]=copy.deepcopy(row['policy']);out['labels'][cid]=copy.deepcopy(row['label'])
    return player_parameters.validate_policy(out)


def _table(conn,name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())


def pending(conn,data=None):
    data=load_data()if data is None else validate_data(data)
    if data is None:return False
    if not _table(conn,'efootxi_selected_versions'):return True
    if not conn.execute('SELECT 1 FROM efootxi_selected_versions WHERE revision=?',(data['revision'],)).fetchone():return True
    if not _table(conn,'managed_cards'):return True
    if any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in data['cards']):return True
    if data['cards']:
        if not _table(conn,'efootxi_pool_batches'):return True
        return not bool(conn.execute('SELECT 1 FROM efootxi_pool_batches WHERE generation=?',(data['generation'],)).fetchone())
    return False


def _gift(conn,cid,row,policy,data,*,restore_missing=False):
    import player_identity
    import player_migration
    import inventory_policy
    # Reuse the full project rule, including complete registered Messi
    # versions outside BT/ST/Epic, instead of narrowing it to three ID codes.
    if not restore_missing and not inventory_policy.eligible(cid,row):return 0
    if conn.execute('SELECT 1 FROM efootxi_selected_gifts WHERE card_id=?',(cid,)).fetchone():return 0
    now=int(time.time())
    old=conn.execute('SELECT serial FROM efootxi_reserve_gifts WHERE card_id=?',(cid,)).fetchone()
    released=(_table(conn,'efootxi_released_players')and conn.execute(
        'SELECT 1 FROM efootxi_released_players WHERE id=?',(int(cid),)).fetchone())
    if old or released:
        conn.execute('INSERT INTO efootxi_selected_gifts VALUES(?,?,?,?)',
                     (cid,old[0]if old else None,'prior_gift'if old else 'prior_release',now))
        return 0
    if restore_missing:
        owned = conn.execute('SELECT serial FROM gameplayers WHERE id=? ORDER BY serial LIMIT 1',
                             (int(cid),)).fetchone()
        if owned:
            conn.execute('INSERT INTO efootxi_selected_gifts VALUES(?,?,?,?)',
                         (cid, owned[0], 'already_owned', now))
            return 0
    serial=player_identity.allocate(conn)
    player,spent=player_migration.prepare_gift(row['payload'],serial,policy,now)
    player['_selected_weekly_generation']=data['generation']
    conn.execute('INSERT INTO gameplayers(id,serial,json,source,acquired_at)VALUES(?,?,?,?,?)',
        (int(cid),serial,compact(player),player_migration.GIFT_SOURCE,str(now)))
    conn.executemany('INSERT INTO careerplan(id,serial,category,points,at)VALUES(?,?,?,?,?)',
        [(int(cid),serial,group,points,str(now))for group,points in spent.items()if points])
    conn.execute('INSERT INTO efootxi_reserve_gifts VALUES(?,?,?,?)',(cid,serial,data['revision'],now))
    conn.execute('INSERT INTO efootxi_selected_gifts VALUES(?,?,?,?)',(cid,serial,'granted',now))
    return 1


def _rotate(conn,data):
    import native_overall
    import recommended_allocation
    import special_pools
    if not data['cards']:return {'available':False,'pending':len(data['pending'])}
    members=[cid for cid in data['selection_ids']if cid in data['cards']]
    groups=[{'id':'reviewed-selected-admitted','card_ids':members,'complete':True,'released':True,
            'source_scope':'user-selected reviewed subset; pending IDs excluded; no official pack completeness claim'}]
    categories={cid:FAMILIES[int(cid)>>40&255][1]for cid in members}
    # A normal boot need not calculate 81 recommendation plans again.
    if _table(conn,'efootxi_pool_batches'):
        old=conn.execute('SELECT agent_id,digest FROM efootxi_pool_batches WHERE generation=?',(data['generation'],)).fetchone()
        if old:
            expected=special_pools._batch_digest({'generation':data['generation'],'member_card_ids':members,
                'member_categories':categories,'source_groups':groups})
            if old[1]!=expected:raise ValueError('published selected membership changed')
            return {'already_applied':True,'newest_agent_id':old[0]}
    ratings={}
    for cid,row in data['cards'].items():
        base=row['payload']['parameters'];cap=row['policy'][1]
        params,spent=recommended_allocation.apply_to_parameters(base,base[0],2*(cap-1))
        ratings[cid]={'rating':native_overall.rating(params),'origin':'native-recommended',
            'parameters_sha256':digest(params),'level':cap,'position':base[0],
            'allocation_policy':recommended_allocation.POLICY,'allocation':spent}
    covers=sorted(members,key=lambda cid:(-ratings[cid]['rating'],int(cid)))[:3]
    batch={'pool_key':'newest-'+data['generation'],'agent_id':0,'category':'NEWEST','title':'newest',
        'generation':data['generation'],'member_card_ids':members,'pool_size':len(members),
        'member_categories':categories,
        'cover_card_ids':covers,'cover_ratings':{cid:ratings[cid]for cid in covers},
        'source_groups':groups}
    return special_pools.rotate_newest(conn,batch,ratings=ratings)


def install(conn,data=None,*,fail_after=None):
    import club_store as store
    import managed_card_pool
    import player_identity
    import player_parameters
    data=load_data()if data is None else validate_data(data)
    if data is None:return {'available':False,'inserted':0,'corrected':0,'gifted':0,'pending':0}
    if conn.in_transaction:raise ValueError('selected install requires a clean transaction')
    if not player_identity.enabled(conn):raise ValueError('run owned identity migration first')
    conn.execute('BEGIN IMMEDIATE')
    try:
        for statement in (managed_card_pool.SCHEMA+SCHEMA).split(';'):
            if statement.strip():conn.execute(statement)
        already=bool(conn.execute('SELECT 1 FROM efootxi_selected_versions WHERE revision=?',(data['revision'],)).fetchone())
        missing=any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in data['cards'])
        inserted=corrected=gifted=0
        if not already or missing:
            policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),
                    'cards':{cid:row['policy']for cid,row in data['cards'].items()}}
            for number,(cid,row)in enumerate(sorted(data['cards'].items(),key=lambda pair:int(pair[0])),1):
                encoded=compact(row['payload']);fingerprint=digest(row['payload'])
                old=conn.execute('SELECT payload,card_type,subtype FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
                registered=conn.execute('SELECT payload_sha256 FROM efootxi_selected_registry WHERE card_id=?',(cid,)).fetchone()
                if old and cid in __import__('ios_overlap').ids():
                    # iOS port: keep the iOS Legend/extra definition (its portrait is in the iOS packs).
                    continue
                if old:
                    old_hash=digest(json.loads(old[0]));same=(old_hash==fingerprint and old[1:]==(row['kind'],row['subtype']))
                    permitted=(old_hash in (row.get('previous_definition_sha256'),row.get('previous_normalized_definition_sha256'))
                               or registered and old_hash==registered[0])
                    if not same and not permitted:
                        raise ValueError('selected card conflicts with an unreviewed registry definition; preserved: '+cid)
                    if not same:
                        conn.execute('UPDATE managed_cards SET fingerprint=?,payload=?,card_type=?,subtype=?,evidence=? WHERE card_id=?',
                            (fingerprint,encoded,row['kind'],row['subtype'],compact(row['evidence']),cid));corrected+=1
                else:
                    if registered and registered[0]not in (fingerprint,row.get('previous_definition_sha256'),row.get('previous_normalized_definition_sha256')):
                        raise ValueError('missing selected definition has an unreviewed registration: '+cid)
                    conn.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)',
                        (cid,fingerprint,encoded,row['kind'],row['subtype'],compact(row['evidence'])));inserted+=1
                conn.execute('INSERT INTO efootxi_selected_registry VALUES(?,?,?,?) ON CONFLICT(card_id)DO UPDATE SET '
                    'payload_sha256=excluded.payload_sha256,source_sha256=excluded.source_sha256,revision=excluded.revision',
                    (cid,fingerprint,row['evidence']['source_sha256'],data['revision']))
                conn.execute('DELETE FROM efootxi_pending_cards WHERE card_id=?',(cid,))
                gifted+=_gift(conn,cid,row,policy,data)
                if fail_after is not None and number==fail_after:raise RuntimeError('injected selected installation interruption')
            conn.execute('DELETE FROM efootxi_selected_pending')
            conn.executemany('INSERT INTO efootxi_selected_pending VALUES(?,?,?,?)',
                [(cid,compact(row['reasons']),row['source_sha256'],data['revision'])for cid,row in data['pending'].items()])
            conn.execute('INSERT OR IGNORE INTO efootxi_selected_versions VALUES(?)',(data['revision'],))
            store.set_meta(conn,MARKER,data['revision'])
        conn.commit()
    except Exception:
        conn.rollback();raise
    # A separate resumable pool transaction reuses special_pools' archive and
    # draw ledgers. A failed publication never repeats the committed gifts.
    rotation=_rotate(conn,data)
    consolidation=special_pools_consolidate(conn)
    return {'available':True,'already_applied':already,'inserted':inserted,'corrected':corrected,
            'gifted':gifted,'admitted':len(data['cards']),'pending':len(data['pending']),
            'revision':data['revision'],'rotation':rotation,'consolidation':consolidation}


def special_pools_consolidate(conn):
    import special_pools
    # Later weekly batches pin their published boundaries. The one-off r1525
    # fragment migration must not regroup them on a subsequent startup.
    if (_table(conn,'efootxi_weekly_card_versions')and
            conn.execute('SELECT 1 FROM efootxi_weekly_card_versions LIMIT 1').fetchone()):
        return {'merged':[],'published_weekly_boundaries_preserved':True}
    return special_pools.consolidate_regular(conn)
