"""Native manager market protocol backed by definitions, never owned stock.

Does not read or write currency. The existing GateLogic currency/account
pipeline remains authoritative for this unlimited-currency offline project.
"""
from __future__ import annotations
import copy
import gzip
import hashlib
import io
import json
import uuid
from functools import lru_cache
from pathlib import Path

import coach_affiliations
import coach_catalog

LIST_COMMAND = 'CMD_GET_MYCLUB_MARKET_COACHLIST'
BUY_COMMAND = 'CMD_BUY_MYCLUB_MARKET_COACH'
DATA = Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-coach-shop.json.gz'
NATIVE_ADDITIONS = DATA.with_name('efootxi-coach-shop-r1601-additions.json.gz')
MAX_BYTES = 16*1024*1024
PAGE_SIZE = 100
GP_PRICE = 73  # Project GP-shop price, not an official price claim.
_PROCESS_SESSION = uuid.uuid4().hex
TRAINING_SKILLS = frozenset(('TRAINING_SKILL_NONE','TRAINING_SKILL_VETERAN_PLAYER',
    'TRAINING_SKILL_YOUNG','TRAINING_SKILL_STAR_PLAYER','TRAINING_SKILL_FW',
    'TRAINING_SKILL_MF','TRAINING_SKILL_DF','TRAINING_SKILL_VETERAN_PLAYER_PLUS',
    'TRAINING_SKILL_YOUNG_PLUS','TRAINING_SKILL_STAR_PLAYER_PLUS',
    'TRAINING_SKILL_FW_PLUS','TRAINING_SKILL_MF_PLUS','TRAINING_SKILL_DF_PLUS'))


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def validate(document):
    if not isinstance(document,dict) or document.get('schema') != 1:
        raise ValueError('unsupported coach shop schema')
    body={k:v for k,v in document.items() if k!='revision'}
    if hashlib.sha256(canonical(body).encode()).hexdigest()!=document.get('revision'):
        raise ValueError('coach shop revision mismatch')
    records=document.get('coaches')
    if not isinstance(records,list) or not 1<=len(records)<=10000:
        raise ValueError('coach shop catalogue size')
    ids=set()
    for record in records:
        p=record.get('payload') if isinstance(record,dict) else None
        key=p.get('coach_id') if isinstance(p,dict) else None
        if (not isinstance(key,dict) or set(key)!= {'id','serial'}
                or type(key['id']) is not int or not 0<key['id']<2**63
                or type(key['serial']) is not int or key['serial']!=0 or key['id'] in ids):
            raise ValueError('invalid full coach version')
        ids.add(key['id'])
        if (type(p.get('age')) is not int or not 15<=p['age']<=100
                or any(type(p.get(k)) is not int or not 0<=p[k]<=100 for k in coach_catalog.TACTICS)
                or p.get('is_lock')!='NO' or p.get('is_coach_texture_use')!='NO'
                or p.get('type')!='NORMAL'
                or not isinstance(p.get('compability'),str)
                or p['compability'] not in TRAINING_SKILLS):
            raise ValueError('incomplete coach shop definition')
        a=p.get('ability_id')
        if (not isinstance(a,list) or len(a)!=4 or any(type(x) is not int for x in a)
                or any(not 0<=x<=52 for x in a[:2])):
            raise ValueError('invalid native coach booster/link slots')
        if any(not 0 <= x <= coach_catalog.MAX_NATIVE_LINKUP_ID for x in a[2:]):
            # The reviewed Ferguson pack appends two native links to the
            # official table. The exact authored version survives in old saves.
            import diy_ferguson
            authored = (diy_ferguson.load_data() or {}).get('coach', {}).get('payload', {})
            if (not authored or key['id'] not in (diy_ferguson.LEGACY_COACH_ID, diy_ferguson.COACH_ID)
                    or a != authored.get('ability_id')):
                raise ValueError('invalid native coach booster/link slots')
    return document


def _read_catalogue(path):
    compressed=path.read_bytes()
    if len(compressed)>4*1024*1024:
        raise ValueError('coach shop compressed size limit')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError('coach shop expanded size limit')
    return validate(json.loads(raw))


@lru_cache(maxsize=1)
def load_data():
    return _read_catalogue(DATA)


@lru_cache(maxsize=1)
def _native_additions():
    return _read_catalogue(NATIVE_ADDITIONS) if NATIVE_ADDITIONS.is_file() else {'coaches': []}


def definitions(conn, document=None):
    """Stable catalogue plus verified weekly versions, even after release."""
    data=load_data() if document is None else validate(document)
    result={r['payload']['coach_id']['id']:copy.deepcopy(r['payload']) for r in data['coaches']}
    native_affinities={cid:payload['compability'] for cid,payload in result.items()}
    weekly=coach_catalog.load_data()
    if weekly is not None:
        for record in weekly['coaches']:
            result[int(record['id'])]=copy.deepcopy(record['payload'])
    # Older weekly versions remain in the durable definitions table when the
    # newest document rotates; ownership is intentionally not the source.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_coach_catalogue'").fetchone():
        for raw, in conn.execute('SELECT payload FROM efootxi_coach_catalogue'):
            payload=json.loads(raw)
            # iOS port (01 Nov): one historical weekly coach carries link slot 33, which validate()
            # rejects and which aborted the whole market list. Skip only that invalid historical copy.
            a=payload.get('ability_id')
            if (not isinstance(a,list) or len(a)!=4 or any(type(x) is not int for x in a)
                    or any(not 0<=x<=52 for x in a[:2]) or any(not 0<=x<=32 for x in a[2:])):
                continue
            result[payload['coach_id']['id']]=payload
    records=[]
    for cid,payload in sorted(result.items()):
        payload['coach_id']={'id':cid,'serial':0}
        payload['is_lock']='NO'
        payload['is_coach_texture_use']='NO'
        # Reviewed local getters apply to shop definitions only. Historical
        # weekly payloads must not put an obsolete affinity back into the shop;
        # existing owned/granted records remain untouched in their own tables.
        if cid in native_affinities:payload['compability']=native_affinities[cid]
        records.append({'payload':coach_affiliations.apply(payload)})
    body={'schema':1,'coaches':records}
    body['revision']=hashlib.sha256(canonical(body).encode()).hexdigest()
    validate(body)
    return {r['payload']['coach_id']['id']:r['payload'] for r in records}


def signable_definitions(conn, document=None):
    result = definitions(conn, document)
    if document is None:
        for record in _native_additions()['coaches']:
            cid = record['payload']['coach_id']['id']
            if cid not in result:
                result[cid] = coach_affiliations.apply(copy.deepcopy(record['payload']))
    return dict(sorted(result.items()))


def _price_value(price):
    if isinstance(price, dict) and price.get('can_use_gp') == 'YES':
        price = price.get('gp_price')
    return price if type(price) is int and price >= 0 else None


def query(rows, info, *, payload_key='coach', document=None):
    """Filter before pagination, using the native coach-market search fields."""
    if not isinstance(info, dict):
        raise ValueError('invalid coach market search')
    nation = info.get('nation_id') or []
    team = info.get('team_id') or []
    skills = info.get('skill') or []
    prices = info.get('price') or []
    if (any(not isinstance(values, list) for values in (nation, team, skills, prices))
            or any(type(value) is not int for value in nation + team)
            or any(not isinstance(value, str) for value in skills)):
        raise ValueError('invalid coach market filter')
    countries = {}
    if nation:
        data = load_data() if document is None else document
        records = data['coaches']
        if document is None:
            records = records + _native_additions()['coaches']
        countries = {row['payload']['coach_id']['id']: row.get('country') for row in records}
    bounds = [price for value in prices if (price := _price_value(value)) is not None]
    price_range = (min(bounds), max(bounds)) if bounds else None

    def matches(row):
        coach = row[payload_key]
        if nation and countries.get(coach['coach_id']['id']) not in nation:
            return False
        if team and coach.get('initial_base_team_id') not in team:
            return False
        if skills and coach.get('compability') not in skills:
            return False
        return price_range is None or price_range[0] <= _price_value(row['price']) <= price_range[1]

    selected = [row for row in rows if matches(row)]
    sort = info.get('sort_type')
    # The shipped native coach sort enum spells possession "POSSETION".
    # Its request builder copies that exact value into search_info.sort_type;
    # normalizing only case silently leaves the native possession choice unsorted.
    if sort == 'POSSETION':
        sort = 'POSSESSION'
    descending = info.get('ascending_order') != 'YES'
    if sort == 'PRICE':
        selected.sort(key=lambda row: _price_value(row['price']), reverse=descending)
    elif isinstance(sort, str) and sort.lower() in ('age', *coach_catalog.TACTICS):
        field = sort.lower()
        selected.sort(key=lambda row: row[payload_key][field], reverse=descending)
    return selected


def market_list(conn, response, request, document=None):
    out=copy.deepcopy(response)
    rows=[]
    for payload in signable_definitions(conn,document).values():
        rows.append({'coach':payload,'price':{'can_use_coin':'NO','coin_price_base':0,
                     'coin_price':0,'can_use_gp':'YES','gp_price_base':GP_PRICE,'gp_price':GP_PRICE}})
    try:
        rows = query(rows, request.get('search_info') or {}, document=document)
        start = request.get('start_index', 0)
        if type(start) is not int or not 0 <= start < 2**32:
            raise ValueError('invalid coach market page')
    except ValueError:
        out.update(market_coach_list=[], marketcoach_list_total=0, result='ERR_INVALID_PARAM', errcode='ERR_INVALID_PARAM')
        if 'market_coach_list_num' in out:
            out['market_coach_list_num'] = 0
        return out
    page = rows[start:start + PAGE_SIZE] if 'start_index' in request else rows
    out.update(market_coach_list=page,marketcoach_list_total=len(rows),result='NOERR',errcode='NOERR')
    # Retained legacy extra fields cannot advertise the old two-row count.
    if 'market_coach_list_num' in out:
        out['market_coach_list_num']=len(page)
    return out


def buy(conn, response, request, document=None, *, purchase_session=None):
    out=copy.deepcopy(response)
    key=request.get('coach_id')
    if (not isinstance(key,dict) or set(key)!={'id','serial'} or type(key.get('id')) is not int
            or type(key.get('serial')) is not int or key['serial']!=0
            or request.get('is_coach_texture_use','NO') not in ('YES','NO')):
        out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
        return out
    payload=signable_definitions(conn,document).get(key['id'])
    if payload is None:
        out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
        return out
    if conn.in_transaction:
        raise ValueError('coach purchase requires a clean transaction')
    rqid=request.get('rqid')
    if type(rqid) is not int or not 0<=rqid<2**32:
        out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
        return out
    account=conn.execute("SELECT value FROM meta WHERE key='user_id'").fetchone()
    wire_session=request.get('session_id')
    session=wire_session if wire_session is not None else (purchase_session or _PROCESS_SESSION)
    if (not account or not isinstance(account[0],str) or not account[0]
            or not isinstance(session,str) or not 1<=len(session)<=4096):
        out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
        return out
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_shop_receipts('
                 'request_key TEXT PRIMARY KEY,intent TEXT NOT NULL,coach_id INTEGER NOT NULL,'
                 'serial INTEGER NOT NULL,payload TEXT NOT NULL)')
    receipt=hashlib.sha256(canonical({'account':account[0],'session':session,'rqid':rqid}).encode()).hexdigest()
    intent=canonical({'coach_id':key,'is_coach_texture_use':request.get('is_coach_texture_use','NO')})
    try:
        conn.execute('BEGIN IMMEDIATE')
        prior=conn.execute('SELECT intent,payload FROM efootxi_coach_shop_receipts WHERE request_key=?',(receipt,)).fetchone()
        if prior:
            if prior[0]!=intent:
                conn.commit()
                out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
                return out
            ack=json.loads(prior[1]);acquired=ack['coach']
            if not conn.execute('SELECT 1 FROM coaches WHERE coach_id=? AND serial=?',
                                (key['id'],acquired['coach_id']['serial'])).fetchone():
                conn.commit()
                out.pop('coach',None);out.update(result='ERR_INVALID_PARAM',errcode='ERR_INVALID_PARAM')
                return out
        else:
            serial=int(conn.execute('SELECT max(serial) FROM ('
                'SELECT coalesce(max(serial),0) serial FROM coaches UNION ALL '
                'SELECT coalesce(max(serial),0) serial FROM efootxi_coach_shop_receipts)').fetchone()[0])+1
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_coach_grants'").fetchone():
                serial=max(serial,int(conn.execute('SELECT coalesce(max(serial),0) FROM efootxi_coach_grants').fetchone()[0])+1)
            if not 0<serial<2**63:
                raise ValueError('coach serial range exhausted')
            acquired_before=bool(conn.execute('SELECT 1 FROM coaches WHERE coach_id=? LIMIT 1',(key['id'],)).fetchone()
                                 or conn.execute('SELECT 1 FROM efootxi_coach_shop_receipts WHERE coach_id=? LIMIT 1',(key['id'],)).fetchone())
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_coach_grants'").fetchone():
                acquired_before=acquired_before or bool(conn.execute('SELECT 1 FROM efootxi_coach_grants WHERE coach_id=?',(str(key['id']),)).fetchone())
            acquired=copy.deepcopy(payload)
            acquired['coach_id']={'id':key['id'],'serial':serial}
            raw=canonical(acquired)
            conn.execute('INSERT INTO coaches VALUES(?,?,?)',(key['id'],serial,raw))
            ack={'coach':acquired,'is_first':'NO' if acquired_before else 'YES'}
            conn.execute('INSERT INTO efootxi_coach_shop_receipts VALUES(?,?,?,?,?)',
                         (receipt,intent,key['id'],serial,canonical(ack)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    out.update(ack,achievement_notification=[],result='NOERR',errcode='NOERR')
    out['coach'] = coach_affiliations.apply(out['coach'])
    return out
