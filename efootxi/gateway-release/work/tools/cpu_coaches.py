"""Exact native coach fallback for CPU rosters; never a shop or ownership grant."""
from __future__ import annotations
import copy
import gzip
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path

import coach_shop

DATA = Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-cpu-coaches-20261107.json.gz'


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def validate(document):
    if not isinstance(document,dict) or document.get('schema')!=1 or document.get('kind')!='exact-native-cpu-coaches':
        raise ValueError('Unsupported CPU coach schema')
    body={k:v for k,v in document.items() if k!='revision'}
    if hashlib.sha256(canonical(body).encode()).hexdigest()!=document.get('revision'):
        raise ValueError('CPU coach revision differs')
    source=document.get('source',{})
    if any(not isinstance(source.get(key),str) or len(source[key])!=64
           or any(c not in '0123456789abcdef' for c in source[key])
           for key in ('cpk_sha256','coach_table_sha256','rosters_sha256')):
        raise ValueError('Missing CPU coach source identity')
    coaches=document.get('coaches')
    if not isinstance(coaches,dict) or not 1<=len(coaches)<=2048:
        raise ValueError('Invalid CPU coach scope')
    payloads=[]
    for cid,row in coaches.items():
        if (not isinstance(cid,str) or not cid.isascii() or not cid.isdecimal()
                or str(int(cid))!=cid or not 0<int(cid)<2**63 or not isinstance(row,dict)):
            raise ValueError('Invalid exact CPU coach ID')
        payload=row.get('payload')
        if (not isinstance(payload,dict) or payload.get('coach_id')!={'id':int(cid),'serial':0}
                or row.get('native_verified') is not True
                or not isinstance(row.get('native_record_sha256'),str)
                or len(row['native_record_sha256'])!=64
                or any(c not in '0123456789abcdef' for c in row['native_record_sha256'])):
            raise ValueError('Unverified CPU coach definition')
        payloads.append({'payload':payload})
    # Reuse the formal wire schema without adding definitions to that shop.
    schema={'schema':1,'coaches':payloads}
    schema['revision']=hashlib.sha256(coach_shop.canonical(schema).encode()).hexdigest()
    coach_shop.validate(schema)
    return document


@lru_cache(maxsize=1)
def load_data():
    raw=DATA.read_bytes()
    if len(raw)>4*1024*1024:
        raise ValueError('CPU coach compressed data exceeds limit')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        clear=stream.read(16*1024*1024+1)
    if len(clear)>16*1024*1024:
        raise ValueError('CPU coach data exceeds limit')
    return validate(json.loads(clear))


def resolve(cid, expected_cpk_sha):
    """Return a private exact-ID payload or None; reject mixed weekly sources."""
    if (type(cid) is int and 0<cid<2**63):
        key=str(cid)
    elif isinstance(cid,str) and cid.isascii() and cid.isdecimal() and str(int(cid))==cid and 0<int(cid)<2**63:
        key=cid
    else:
        raise ValueError('Invalid exact CPU coach reference')
    document=load_data()
    if expected_cpk_sha!=document['source']['cpk_sha256']:
        raise ValueError('CPU coach and weekly roster CPK identities differ')
    row=document['coaches'].get(key)
    return copy.deepcopy(row['payload']) if row else None
