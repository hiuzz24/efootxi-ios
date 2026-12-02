"""Reviewed insert-only completion of a GP-only Lionel Messi definition.

No live lookup, ID synthesis or changes to owned copies. Registry/policy
consumers explicitly install this small separately versioned supplement.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
from pathlib import Path

import player_parameters

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-inventory-supplement.json'
MARKER = 'efootxi_inventory_supplement_v1'
BACKUP_REVISION = 'inventory-supplement-v1'
POLICY = 'reviewed-gp-messi-completion-v1'
CARD_ID = '89062052470103'


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def revision(document):
    return hashlib.sha256(compact({k:v for k,v in document.items() if k!='revision'}).encode('utf8')).hexdigest()


def validate_data(document):
    if (not isinstance(document,dict)
            or set(document)!={'schema','policy','cards','evidence','revision'}
            or document.get('schema')!=1 or document.get('policy')!=POLICY
            or document.get('revision')!=revision(document)
            or not isinstance(document.get('cards'),dict)
            or set(document['cards'])!={CARD_ID}):
        raise ValueError('invalid reviewed inventory supplement')
    row=document['cards'][CARD_ID]
    if not isinstance(row,dict) or set(row)!={'kind','subtype','policy','payload','label'}:
        raise ValueError('invalid supplementary card metadata')
    facts=row['policy'];payload=row['payload']
    player_parameters.validate_policy({'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),
                                       'cards':{CARD_ID:facts}})
    if (facts!=['Epic',21,1,2,0,14,0] or row['kind']!='Epic'
            or row['subtype']!='BIG_TIME' or row['label']!=['Lionel Messi',None]
            or not isinstance(payload,dict)
            or payload.get('gameplayer_id')!={'id':int(CARD_ID),'serial':0}
            or len(payload.get('parameters')or[])!=147
            or any(type(value)is not int for value in payload['parameters'])
            or (payload.get('level_info')or{}).get('level')!=1
            or payload['level_info'].get('level_limit')!=21
            or payload.get('additional_skill_id') or payload.get('additional_position')
            or [payload['parameters'][i]for i in (43,33,45,61,62)]!=facts[2:]
            or payload.get('play_style')!=[14,0]
            or payload.get('initial_booster_id_list')!=[0,0,0]):
        raise ValueError('invalid supplementary card identity/native facts')
    evidence=document['evidence']
    if (not isinstance(evidence,dict)
            or evidence.get('native_record_offset')!=15124800
            or evidence.get('source_layout')!=149 or evidence.get('native_layout')!=147
            or evidence.get('native_five_fields')!=facts[2:]
            or evidence.get('source_level_cap')!=21):
        raise ValueError('missing supplementary source evidence')
    for key in ('source_live_sha256','source_card_sha256','native_player_sha256',
                'native_record_sha256','native_engine_sha256'):
        value=evidence.get(key)
        if not isinstance(value,str)or len(value)!=64 or any(ch not in '0123456789abcdef'for ch in value):
            raise ValueError('missing supplementary integrity evidence')
    return document


@functools.lru_cache(maxsize=1)
def load_data():
    raw=DATA_FILE.read_bytes()
    if len(raw)>32*1024:
        raise ValueError('inventory supplement size limit')
    return validate_data(json.loads(raw))


def extend_policy(document, data=None):
    data=load_data()if data is None else validate_data(data)
    player_parameters.validate_policy(document)
    out=dict(document,cards=dict(document['cards']),labels=dict(document.get('labels')or{}))
    for cid,row in data['cards'].items():
        # This exact card existed only as the immutable cap-one placeholder.
        # Complete that reviewed row alone; arbitrary pending cards and later
        # registered facts are never overridden by this one-card supplement.
        old_placeholder=['Epic',1,1,2,0,14,0]
        if cid not in out['cards'] or cid==CARD_ID and out['cards'][cid]==old_placeholder:
            out['cards'][cid]=copy.deepcopy(row['policy'])
            out['labels'][cid]=copy.deepcopy(row['label'])
    return player_parameters.validate_policy(out)


def pending(conn, data=None):
    data=load_data()if data is None else validate_data(data)
    marker=conn.execute('select value from meta where key=?',(MARKER,)).fetchone()
    if not marker or marker[0]!=data['revision']:
        return True
    table=conn.execute("select 1 from sqlite_master where type='table'and name='managed_cards'").fetchone()
    return not table or any(not conn.execute('select 1 from managed_cards where card_id=?',(cid,)).fetchone()
                            for cid in data['cards'])


def install_definitions(conn, data=None):
    data=load_data()if data is None else validate_data(data)
    if conn.in_transaction:
        raise ValueError('finish transaction before inventory supplement')
    if not pending(conn,data):
        return {'already_applied':True,'inserted':0}
    conn.execute('BEGIN IMMEDIATE')
    try:
        columns={row[1]for row in conn.execute('pragma table_info(managed_cards)')}
        if not {'card_id','payload','fingerprint','card_type'}<=columns:
            raise ValueError('install the base card registry first')
        count=0
        for cid,row in data['cards'].items():
            payload=compact(row['payload'])
            fields={'card_id':cid,'payload':payload,'fingerprint':hashlib.sha256(payload.encode('utf8')).hexdigest(),
                    'card_type':row['kind'],'subtype':row['subtype'],
                    'evidence':compact({'source':POLICY,'revision':data['revision'],**data['evidence']})}
            names=[name for name in fields if name in columns]
            count+=conn.execute('insert or ignore into managed_cards('+','.join(names)+')values('
                                +','.join('?'for _ in names)+')',tuple(fields[name]for name in names)).rowcount
        conn.execute('insert or replace into meta(key,value)values(?,?)',(MARKER,data['revision']))
        conn.commit()
        return {'already_applied':False,'inserted':count}
    except Exception:
        conn.rollback()
        raise
