"""Exact current default metadata for CPU-only response copies.

Callers choose CPU defaults before invoking this module. It never resolves,
creates or updates owned coaches or ordinary shop definitions.
"""
from __future__ import annotations

import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

DATA=Path(__file__).resolve().parents[2]/'outputs/reference/cpu-coach-metadata.json'
FIELDS=('age','possession','short_counter','long_counter','side_attack','long_ball',
        'overload','compability','ability_id')


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def validate(document):
    if not isinstance(document,dict) or document.get('schema')!=1 or document.get('scope')!='cpu_default_metadata_only':
        raise ValueError('Unsupported CPU default metadata schema')
    body={key:value for key,value in document.items() if key!='revision'}
    if hashlib.sha256(canonical(body).encode()).hexdigest()!=document.get('revision'):
        raise ValueError('CPU default metadata revision differs')
    source=document.get('source',{})
    for key in ('cpk_sha256','coach_table_sha256','team_table_sha256','rosters_sha256'):
        value=source.get(key)
        if not isinstance(value,str) or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('CPU default metadata source identity missing')
    rows=document.get('corrections')
    if not isinstance(rows,dict) or len(rows)>1024:raise ValueError('Invalid CPU default metadata scope')
    for cid,row in rows.items():
        if (not isinstance(cid,str) or not cid.isascii() or not cid.isdecimal() or
                str(int(cid))!=cid or not 0<int(cid)<2**63 or not isinstance(row,dict)):
            raise ValueError('Invalid CPU default metadata identity')
        for label in ('before','after'):
            meta=row.get(label)
            if not isinstance(meta,dict) or set(meta)!=set(FIELDS):raise ValueError('Incomplete CPU coach metadata')
            if (any(type(meta[key]) is not int or not 0<=meta[key]<=127 for key in FIELDS[:7])
                    or not isinstance(meta['compability'],str) or not meta['compability'].startswith('TRAINING_SKILL_')
                    or not isinstance(meta['ability_id'],list) or len(meta['ability_id'])!=4
                    or any(type(x) is not int or not 0<=x<=1023 for x in meta['ability_id'])):
                raise ValueError('Invalid CPU coach numeric metadata')
    return document


@lru_cache(maxsize=1)
def load_data():
    raw=DATA.read_bytes()
    if len(raw)>2*1024**2:raise ValueError('CPU default metadata exceeds limit')
    return validate(json.loads(raw))


def project(payload,expected_cpk_sha):
    """Preserve full CoachRef and other fields; return a private CPU copy.

    Exact reviewed before/after values avoid silently replacing a custom,
    trained or mismatched definition. Already-current metadata is idempotent.
    """
    if not isinstance(payload,dict):raise ValueError('Missing exact CPU coach payload')
    identity=payload.get('coach_id')
    if (not isinstance(identity,dict) or set(identity)!={'id','serial'}
            or type(identity.get('id')) is not int or not 0<identity['id']<2**63
            or type(identity.get('serial')) is not int or not 0<=identity['serial']<2**63):
        raise ValueError('Invalid exact CPU coach identity')
    document=load_data()
    if expected_cpk_sha!=document['source']['cpk_sha256']:
        raise ValueError('CPU default metadata and roster CPK identities differ')
    result=copy.deepcopy(payload)
    row=document['corrections'].get(str(identity['id']))
    if row:
        current={key:payload.get(key) for key in FIELDS}
        if current not in (row['before'],row['after']):
            raise ValueError('CPU coach metadata differs from the reviewed default version')
        result.update(copy.deepcopy(row['after']))
    return result
