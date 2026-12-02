"""Reviewed DIY BT definitions, finite pool and durable one-time gifts.

The optional hash-verified manifest is data only. Its stable acquisition identities
are independent of asset revisions; no existing owned instance is rewritten.
"""
from __future__ import annotations

import copy
import functools
import gzip
import hashlib
import json
from pathlib import Path
import time

import diy_henry
import diy_matthews

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-diy-eleven.json.gz'
EXPANDED_FILE = DATA_FILE.with_name('efootxi-diy-expanded-20261030.json.gz')
PACK_KEY = 'diy-eleven-v1'
AGENT_ID = 98001
SOURCE = 'efootxi:diy-eleven:v1'
MARKER = 'efootxi_diy_eleven_manifest_v1'
BACKUP_REVISION = 'diy-licensed-henry-20261112'
MAX_BYTES = 512 * 1024
LEGACY_CARD_IDS = frozenset(('89138019701162', '89138019957041', '89327535389177',
    '89138019956642', '89138019736642', '89327803698671', '89138019956841',
    '90133915245911', '89064468641700', '89138019956741', '89138019956641'))
ADDED_CARD_IDS = frozenset(('89136409344705', '89138019957541', '89136409344905',
    '89136409345005', '89136409345105', '89136409345205', '89136409345305',
    '89136409345405', '89136409345505', '89136409345605', '89136409345705',
    '89136409345805', '89136409345905', '89136409128927', '88934075899749'))
AUTHORED_CARD_IDS = LEGACY_CARD_IDS | ADDED_CARD_IDS
LICENSED_LEGACY_IDS = LEGACY_CARD_IDS - {diy_henry.LEGACY_ID} | {diy_henry.CARD_ID}
CARD_IDS = LICENSED_LEGACY_IDS | ADDED_CARD_IDS
PERSON_ID_MASK = (1 << 18) - 1
SCHEMA = '''
CREATE TABLE IF NOT EXISTS efootxi_diy_registry(
 card_id TEXT PRIMARY KEY,pack_key TEXT NOT NULL,person_id INTEGER NOT NULL,
 payload_sha256 TEXT NOT NULL,source_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_diy_gifts(
 card_id TEXT PRIMARY KEY,pack_key TEXT NOT NULL,serial INTEGER,
 status TEXT NOT NULL,granted_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_diy_packs(
 pack_key TEXT PRIMARY KEY,agent_id INTEGER UNIQUE NOT NULL,membership_sha256 TEXT NOT NULL,
 cover_ids TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS efootxi_diy_versions(revision TEXT PRIMARY KEY);
'''


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(compact(value).encode('utf8')).hexdigest()


def revision(document):
    return digest({key:value for key,value in document.items() if key!='revision'})


def _sha(value):
    return (isinstance(value,str) and len(value)==64
            and all(ch in '0123456789abcdef' for ch in value))


def is_reserved_id(card_id):
    """Protect this pack and the reviewed 260000..261999 custom-person range.

    Native person identity occupies the low 18 bits, not the whole low word.
    This predicate never creates a card or changes an external update.
    """
    if type(card_id) is int:
        value=card_id
    elif (isinstance(card_id,str) and card_id.isascii() and card_id.isdecimal()
            and str(int(card_id))==card_id):
        value=int(card_id)
    else:return False
    import argentina_2022
    import diy_author_cards
    import diy_nov08
    return (0<value<2**63 and (str(value) in CARD_IDS or str(value) == diy_henry.LEGACY_ID
            or str(value) in argentina_2022.CARD_IDS
            or str(value) in diy_nov08.CARD_IDS or str(value) in diy_nov08.LEGACY_BT_IDS
            or 260000<=(value & PERSON_ID_MASK)<=261999
            or diy_author_cards.is_reserved_id(value)))


def validate_data(document):
    import player_parameters
    expanded=isinstance(document,dict) and document.get('schema')==2
    expected_ids=AUTHORED_CARD_IDS if expanded else LEGACY_CARD_IDS
    if isinstance(document,dict) and isinstance(document.get('cards'),dict) and diy_henry.CARD_ID in document['cards']:
        expected_ids=CARD_IDS if expanded else LICENSED_LEGACY_IDS
    if (not isinstance(document,dict) or set(document)!={
            'schema','pack_key','agent_id','title','cards','cover_card_ids','gate','revision'}
            or document.get('schema') not in (1,2) or document.get('pack_key')!=PACK_KEY
            or document.get('agent_id')!=AGENT_ID or document.get('title')!='DIY卡包'
            or document.get('revision')!=revision(document)
            or not isinstance(document.get('cards'),dict) or set(document['cards'])!=expected_ids):
        raise ValueError('invalid DIY manifest identity/integrity')
    gate=document['gate']
    if (not isinstance(gate,dict) or set(gate)!={'reviewed','native_class_code',
            'native_card_type','source','definitions_sha256','players_sha256'}
            or gate.get('reviewed') is not True
            or gate.get('native_class_code')!=([80,81] if expanded else 81)
            or gate.get('native_card_type')!=([5,6] if expanded else 6)
            or gate.get('source')!=('efootxi-reviewed-diy-expansion-20261030' if expanded
                                   else 'efootxi-eleven-player-create-20261022-v2')
            or not _sha(gate.get('definitions_sha256')) or not _sha(gate.get('players_sha256'))):
        raise ValueError('DIY manifest requires reviewed native identity gate')
    policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),'cards':{}}
    for cid,row in document['cards'].items():
        card_class,subtype,native_type=(80,'EPIC',5) if cid=='88934075899749' else (81,'BIG_TIME',6)
        optional={'native_motion_source'} if isinstance(row,dict) and cid in ADDED_CARD_IDS and 'native_motion_source' in row else set()
        if (not isinstance(row,dict) or set(row)-optional!={'slug','label','zh_name','kind','subtype',
                'native_card_type','person_id','policy','payload','source_sha256','training_sha256'}
                or row['kind']!='Epic' or row['subtype']!=subtype
                or row['native_card_type']!=native_type or int(cid)>>40&255!=card_class
                or row['person_id']!=int(cid)&PERSON_ID_MASK
                or not isinstance(row['slug'],str) or not row['slug']
                or not isinstance(row['label'],list) or len(row['label'])!=2
                or not isinstance(row['label'][0],str) or not row['label'][0]
                or row['label'][1] is not None
                or not isinstance(row['zh_name'],str) or not row['zh_name']
                or not _sha(row['source_sha256']) or not _sha(row['training_sha256'])):
            raise ValueError('invalid DIY BT card identity: '+cid)
        p=row['payload'];facts=row['policy']
        if optional:
            motion=row['native_motion_source']
            if (not isinstance(p,dict)or not isinstance(motion,dict)or not isinstance(motion.get('parameters_51_60'),list)
                    or len(motion['parameters_51_60'])!=10
                    or motion['parameters_51_60']!=p.get('parameters',[])[51:61]
                    or motion.get('native_sha256')!='92e45b992879fd1ffb89a067fa693894e574934d674bd58c2b0ef6b554379548'
                    or not _sha(motion.get('row_sha256'))):
                raise ValueError('invalid DIY native motion projection: '+cid)
        policy['cards'][cid]=facts
        if (not isinstance(p,dict) or p.get('gameplayer_id')!={'id':int(cid),'serial':0}
                or not isinstance(p.get('parameters'),list) or len(p['parameters'])!=147
                or any(type(v) is not int for v in p['parameters'])
                or not isinstance(facts,list) or len(facts)!=7 or facts[0]!='Epic'
                or (p.get('level_info')or{}).get('level')!=1
                or p['level_info'].get('level_limit')!=facts[1]
                or [p['parameters'][i]for i in (43,33,45,61,62)]!=facts[2:]
                or p.get('play_style')!=facts[5:]
                or p.get('additional_skill_id') or p.get('additional_position')
                or any(str(k).startswith('offline_') for k in p)
                or any(p.get(k,0)!=0 for k in ('games','goal','assist','red_card'))):
            raise ValueError('invalid DIY level-one native definition: '+cid)
        if cid == diy_henry.CARD_ID and (row['slug'] != 'henry'
                or p['parameters'] != diy_henry.bind_parameters(p['parameters'])):
            raise ValueError('invalid licensed DIY Henry motion')
        if cid == diy_matthews.CARD_ID and diy_henry.CARD_ID in document['cards'] and (
                p.get('initial_booster_id_list') != [diy_matthews.CUSTOM_BOOSTER,136,0]):
            raise ValueError('invalid relocated DIY Matthews booster')
        boosts=p.get('initial_booster_id_list')
        if (not isinstance(boosts,list) or len(boosts)!=3 or boosts[1:]!=[136,0]
                or type(boosts[0])is not int or not 1<=boosts[0]<=255
                or p['parameters'][144:]!=boosts):
            raise ValueError('invalid DIY native booster slots: '+cid)
        if (type(p.get('default_rarity'))is not int or not 1<=p['default_rarity']<=5
                or not 0<=p['parameters'][0]<=12
                or any(not 0<=p['parameters'][i]<=127 for i in
                       set(range(14,33))|set(range(34,41)))):
            raise ValueError('invalid DIY native ratings: '+cid)
    player_parameters.validate_policy(policy)
    covers=document['cover_card_ids']
    if (not isinstance(covers,list) or len(covers)!=3 or len(set(covers))!=3
            or not set(covers)<=expected_ids):
        raise ValueError('invalid DIY representative cards')
    sources={cid:row['source_sha256'] for cid,row in document['cards'].items()}
    if digest(sources)!=gate['definitions_sha256']:
        raise ValueError('DIY reviewed source identities mismatch')
    return document


def _read_data(path):
    if path.stat().st_size>MAX_BYTES:
        raise ValueError('DIY compressed manifest size limit')
    with gzip.open(path,'rb')as stream:
        raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError('DIY expanded manifest size limit')
    return validate_data(json.loads(raw))


@functools.lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():
        if EXPANDED_FILE.is_file():raise ValueError('DIY expansion requires the original eleven')
        return None
    legacy=_read_data(DATA_FILE)
    if not EXPANDED_FILE.is_file():return diy_henry.project_document(legacy)
    expanded=_read_data(EXPANDED_FILE)
    if expanded['schema']!=2 or any(expanded['cards'][cid]!=row for cid,row in legacy['cards'].items()):
        raise ValueError('DIY expansion changed original eleven definitions')
    return diy_henry.project_document(expanded)


def extend_policy(base, data=None):
    import player_parameters
    automatic=data is None
    player_parameters.validate_policy(base)
    data=load_data() if data is None else validate_data(data)
    if data is None:return base
    out=dict(base,cards=dict(base['cards']),labels=dict(base.get('labels')or{}))
    for cid,row in data['cards'].items():
        if cid in out['cards'] and out['cards'][cid]!=row['policy']:
            raise ValueError('DIY policy ID conflicts with existing facts: '+cid)
        if cid in out['labels'] and out['labels'][cid]!=row['label']:
            raise ValueError('DIY policy ID conflicts with existing label: '+cid)
        out['cards'][cid]=copy.deepcopy(row['policy'])
        out['labels'][cid]=copy.deepcopy(row['label'])
    import argentina_2022
    import diy_author_cards
    import diy_ferguson
    import diy_nov08
    out=player_parameters.validate_policy(out)
    if not automatic:
        return out
    for pack in (argentina_2022, diy_nov08, diy_ferguson, diy_author_cards):
        out = pack.extend_policy(out)
    return out


def _table(conn,name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())


def active_agent_ids(conn):
    if not _table(conn,'efootxi_diy_packs') or not _table(conn,'managed_agents'):return []
    import argentina_2022
    import diy_nov08
    import diy_combined
    agents=[row[0]for row in conn.execute('SELECT p.agent_id FROM efootxi_diy_packs p '
        'JOIN managed_agents a ON a.agent_id=p.agent_id WHERE p.pack_key IN (?,?,?,?) '
        'ORDER BY CASE WHEN p.pack_key=? THEN 0 ELSE 1 END, p.agent_id DESC',
        (PACK_KEY,argentina_2022.PACK_KEY,diy_nov08.PACK_KEY,diy_combined.PACK_KEY,argentina_2022.PACK_KEY))]
    return ([aid for aid in agents if aid not in diy_combined.SOURCE_AGENT_IDS]
            if diy_combined.installed(conn) else agents)


def representatives(conn,agent_id):
    if not _table(conn,'efootxi_diy_packs'):return None
    row=conn.execute('SELECT cover_ids FROM efootxi_diy_packs WHERE agent_id=?',(agent_id,)).fetchone()
    return json.loads(row[0])if row else None


def pending(conn,data=None):
    data=load_data()if data is None else validate_data(data)
    if data is None:return False
    if not _table(conn,'efootxi_diy_versions'):return True
    if not _table(conn,'managed_cards'):return True
    if any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in data['cards']):return True
    return not bool(conn.execute('SELECT 1 FROM efootxi_diy_versions WHERE revision=?',(data['revision'],)).fetchone())


def _schema(conn):
    import managed_card_pool
    for statement in (managed_card_pool.SCHEMA+SCHEMA).split(';'):
        if statement.strip():conn.execute(statement)


def _activate_prefix(conn,agent_id):
    import club_store as store
    import diy_combined
    if agent_id in diy_combined.SOURCE_AGENT_IDS and diy_combined.installed(conn):
        diy_combined.activate(conn)
        return
    active=json.loads(store.get_meta(conn,'league_position_agent_ids','[]'))
    active=[agent_id]+[aid for aid in active if aid!=agent_id]
    import argentina_2022
    if argentina_2022.AGENT_ID in active:
        active=[argentina_2022.AGENT_ID]+[aid for aid in active if aid!=argentina_2022.AGENT_ID]
    store.set_meta(conn,'league_position_agent_ids',compact(active))
    prices=json.loads(store.get_meta(conn,'agent_price_list','[]'))
    entry={'agent_id':agent_id,'discount_limit_count':0,'discount_use_count':0,'price_list':[
        {'multiple_count':count,'price':{'can_use_coin':'YES','can_use_gp':'NO',
         'coin_price':coin,'coin_price_base':coin,'gp_price':0,'gp_price_base':0}}
        for count,coin in ((1,100),(10,900))]}
    prices=[entry]+[p for p in prices if p.get('agent_id')!=agent_id]
    position={aid:i for i,aid in enumerate(active)}
    prices.sort(key=lambda row:position.get(row.get('agent_id'),len(position)))
    store.set_meta(conn,'agent_price_list',compact(prices))
    conn.execute('UPDATE managed_agents SET enabled=1 WHERE agent_id=?',(agent_id,))


def _put_pool(conn,data):
    import special_pools
    import diy_nov08
    pack_key=data['pack_key'];agent_id=data['agent_id']
    members=sorted(data['cards'],key=int)
    membership=digest(members)
    old=conn.execute('SELECT agent_id,membership_sha256 FROM efootxi_diy_packs WHERE pack_key=?',(pack_key,)).fetchone()
    if old:
        actual=conn.execute('SELECT card_id,weight FROM managed_members WHERE agent_id=? ORDER BY card_id',(agent_id,)).fetchall()
        actual_ids=[cid for cid,weight in actual]
        if (old[0]!=agent_id or any(weight!=1 for cid,weight in actual)
                or digest(sorted(actual_ids,key=int))!=old[1]):
            raise ValueError('published DIY pool membership changed')
        additions=set(members)-set(actual_ids)
        if set(actual_ids)!=set(members) and not (
                (pack_key==PACK_KEY and (set(actual_ids),set(members)) in (
                    (LEGACY_CARD_IDS,AUTHORED_CARD_IDS),(LICENSED_LEGACY_IDS,CARD_IDS)))
                or diy_nov08.approved_pool_extension(data,actual_ids,members)):
            raise ValueError('published DIY pool identity changed')
        config=conn.execute('SELECT name,replacement,mode FROM managed_agents WHERE agent_id=?',(agent_id,)).fetchone()
        if config!=(data['title'],0,'LEAGUE_POSITION'):
            raise ValueError('published DIY agent configuration changed')
        if not conn.execute('SELECT 1 FROM agents WHERE agent_id=?',(agent_id,)).fetchone():
            raise ValueError('published DIY native agent is missing')
        conn.executemany('INSERT INTO managed_members VALUES(?,?,1)',
                         [(agent_id,cid)for cid in sorted(additions,key=int)])
        if additions:
            # Only derived display totals change. Acquired/use-count snapshots,
            # consumed rows and draw/gift receipts remain owned by their ledgers.
            import managed_card_pool
            native=json.loads(conn.execute('SELECT json FROM agents WHERE agent_id=?',(agent_id,)).fetchone()[0])
            native.update(description='DIY · '+str(len(members)),player_list_total=len(members),
                base_player_count=managed_card_pool.counts(conn,agent_id,remaining=False),
                remaining_player_count=managed_card_pool.counts(conn,agent_id))
            conn.execute('UPDATE agents SET json=? WHERE agent_id=?',(compact(native),agent_id))
        conn.execute('UPDATE efootxi_diy_packs SET membership_sha256=?,cover_ids=? WHERE pack_key=?',
                     (membership,compact(data['cover_card_ids']),pack_key))
        return
    if (conn.execute('SELECT 1 FROM agents WHERE agent_id=?',(agent_id,)).fetchone()
            or conn.execute('SELECT 1 FROM managed_agents WHERE agent_id=?',(agent_id,)).fetchone()):
        raise ValueError('DIY agent ID conflicts with existing agent')
    # Hidden/retired boxes may retain history after their display row is gone.
    # Such identities cannot be reassigned to another pack.
    for table, in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        quoted='"'+table.replace('"','""')+'"'
        if any(r[1]=='agent_id'for r in conn.execute('PRAGMA table_info('+quoted+')')):
            if conn.execute('SELECT 1 FROM '+quoted+' WHERE agent_id=? LIMIT 1',(agent_id,)).fetchone():
                raise ValueError('DIY agent ID conflicts with retained history')
    native=copy.deepcopy(special_pools._template(conn))
    counts=[0]*5
    for row in data['cards'].values():counts[row['payload']['default_rarity']-1]+=1
    native.update(agent_id=agent_id,title=data['title'],description='DIY · '+str(len(members)),
        note_text='efootxi · https://t.me/efootxi · https://github.com/maxlzyver/efootxi',
        acquired_list=[],use_count=0,player_list_total=len(members),can_reset='YES',agent_type='BOX_AGENT',
        pickup_list=[],banner_a_pickup_list=[],banner_c_pickup_list=[],pickup_cardtype_list=[],
        expiration_date=2147483647,start_date=0,base_player_count=counts,remaining_player_count=list(counts))
    conn.execute('INSERT INTO agents VALUES(?,?)',(agent_id,compact(native)))
    conn.execute('INSERT INTO managed_agents VALUES(?,?,1,0,?)',(agent_id,data['title'],'LEAGUE_POSITION'))
    conn.executemany('INSERT INTO managed_members VALUES(?,?,1)',[(agent_id,cid)for cid in members])
    conn.execute('INSERT INTO efootxi_diy_packs VALUES(?,?,?,?)',
                 (pack_key,agent_id,membership,compact(data['cover_card_ids'])))



# iOS port (01 Nov): DIY IDs that are also shipped as iOS Legend cards (legend_cards.json).
IOS_LEGEND_IDS=frozenset(('89064468641700','89136409128927','89138019701162','89138019736642','89138019956641',
    '89138019956642','89138019956741','89138019956841','89138019957041','89327535389177','89327803698671',
    '90133915245911'))


def _same_reviewed_definition(conn,cid,stored,expected):
    """iOS Buff build: a power-balanced card keeps its reviewed definition in efootxi_power_backup."""
    if json.loads(stored)==expected:return True
    try:row=conn.execute('SELECT payload FROM efootxi_power_backup WHERE card_id=?',(cid,)).fetchone()
    except Exception:return False
    return bool(row) and json.loads(row[0])==expected

def grant_authored_coach(conn, row, revision, source):
    definition = row['payload']
    coach_id = definition['coach_id']['id']
    key = str(coach_id)
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_grants('
                 'coach_id TEXT PRIMARY KEY,serial INTEGER NOT NULL,revision TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_catalogue('
                 'coach_id TEXT PRIMARY KEY,revision TEXT NOT NULL,payload TEXT NOT NULL,metadata TEXT NOT NULL)')
    existing = conn.execute('SELECT payload FROM efootxi_coach_catalogue WHERE coach_id=?',(key,)).fetchone()
    receipt = conn.execute('SELECT serial FROM efootxi_coach_grants WHERE coach_id=?',(key,)).fetchone()
    owned = conn.execute('SELECT 1 FROM coaches WHERE coach_id=?',(coach_id,)).fetchone()
    if existing and json.loads(existing[0]) != definition or owned and not receipt:
        raise ValueError('Authored coach identity collision: '+key)
    conn.execute('INSERT OR IGNORE INTO efootxi_coach_catalogue VALUES(?,?,?,?)',
                 (key,revision,compact(definition),compact(dict(row,source=source))))
    if receipt:
        return dict(gifted=0, already_applied=True)
    serial = conn.execute('SELECT coalesce(max(serial),0)+1 FROM coaches').fetchone()[0]
    for table in ('efootxi_coach_grants','efootxi_coach_shop_receipts'):
        if _table(conn,table):
            serial = max(serial,conn.execute('SELECT coalesce(max(serial),0)+1 FROM '+table).fetchone()[0])
    if not 0 < serial < 2**63:
        raise ValueError('coach serial range exhausted')
    player = copy.deepcopy(definition)
    player['coach_id']['serial'] = serial
    conn.execute('INSERT INTO coaches VALUES(?,?,?)',(coach_id,serial,compact(player)))
    conn.execute('INSERT INTO efootxi_coach_grants VALUES(?,?,?)',(key,serial,revision))
    return dict(gifted=1,serial=serial,already_applied=False)


def _install_reviewed(conn,data,*,source,fail_after=None,install_extras=None,balance_from=None,include_pool=True):
    """Install definitions, finite pool and one gift/card in one transaction.

    Caller completes core migrations and any backup first. Balance changes
    require the exact previous authored payload and its registered hash.
    """
    import club_store as store
    import diy_feedback_balance
    import player_identity
    import player_migration
    import player_parameters
    pack_key=data['pack_key'];agent_id=data['agent_id'] if include_pool else None
    if conn.in_transaction:raise ValueError('DIY install requires a clean transaction')
    if not player_identity.enabled(conn):raise ValueError('run owned identity migration before DIY install')
    conn.execute('BEGIN IMMEDIATE')
    try:
        _schema(conn)
        if pack_key == PACK_KEY and diy_henry.CARD_ID in data['cards']:
            diy_henry.migrate(conn, data['cards'][diy_henry.CARD_ID])
            if diy_matthews.CARD_ID in data['cards']:
                diy_matthews.migrate(conn, data['cards'][diy_matthews.CARD_ID])
        inserted=gifted=skipped=0
        policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),
                'cards':{cid:row['policy']for cid,row in data['cards'].items()}}
        for number,(cid,row) in enumerate(sorted(data['cards'].items(),key=lambda pair:int(pair[0])),1):
            payload=compact(row['payload']);fingerprint=hashlib.sha256(payload.encode('utf8')).hexdigest()
            old=conn.execute('SELECT payload,card_type,subtype FROM managed_cards WHERE card_id=?',(cid,)).fetchone()
            if cid in IOS_LEGEND_IDS or (old and cid in __import__('ios_overlap').ids()):
                # iOS port: the ID is also an iOS Legend/extra card (portrait in the iOS packs, Goc/Buff
                # definition). The iOS definition is kept; the DIY pool still lists the card.
                if not old:
                    conn.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)',
                        (cid,fingerprint,payload,row['kind'],row['subtype'],
                         compact({'source':source,'revision':data['revision'],'ios_legend_overlap':True})))
                skipped+=1
                continue
            registered=conn.execute('SELECT pack_key,person_id,payload_sha256,source_sha256 '
                                    'FROM efootxi_diy_registry WHERE card_id=?',(cid,)).fetchone()
            if old:
                if balance_from is not None and cid in diy_feedback_balance.CHANGES and json.loads(old[0])!=row['payload']:
                    previous=balance_from['cards'][cid]['payload']
                    previous_hash=hashlib.sha256(compact(previous).encode('utf8')).hexdigest()
                    if (registered==(pack_key,row['person_id'],previous_hash,row['source_sha256'])
                            and json.loads(old[0])==previous and old[1:]==(row['kind'],row['subtype'])):
                        conn.execute('UPDATE managed_cards SET fingerprint=?,payload=? WHERE card_id=?',
                                     (fingerprint,payload,cid))
                        conn.execute('UPDATE efootxi_diy_registry SET payload_sha256=? WHERE card_id=?',
                                     (fingerprint,cid))
                        for serial,raw in conn.execute('SELECT serial,json FROM gameplayers WHERE id=?',(int(cid),)).fetchall():
                            player=json.loads(raw)
                            if diy_feedback_balance.rebase_owned(player,cid):
                                conn.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                                             (compact(player),int(cid),serial))
                        old=(payload,*old[1:])
                        registered=(pack_key,row['person_id'],fingerprint,row['source_sha256'])
                if (not registered or registered!=(pack_key,row['person_id'],fingerprint,row['source_sha256'])
                        or not _same_reviewed_definition(conn,cid,old[0],row['payload']) or old[1:]!=(row['kind'],row['subtype'])):
                    raise ValueError('DIY card ID conflicts with an existing definition; preserved: '+cid)
            else:
                if registered and registered!=(pack_key,row['person_id'],fingerprint,row['source_sha256']):
                    raise ValueError('missing DIY definition has an unreviewed registration; preserved: '+cid)
                if not registered and conn.execute('SELECT 1 FROM gameplayers WHERE id=?',(int(cid),)).fetchone():
                    raise ValueError('DIY card ID conflicts with an existing owned instance; preserved: '+cid)
                evidence={'source':source,'revision':data['revision'],'person_id':row['person_id'],
                          'source_sha256':row['source_sha256'],'native_card_type':row['native_card_type']}
                conn.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)',
                    (cid,fingerprint,payload,row['kind'],row['subtype'],compact(evidence)))
                conn.execute('INSERT OR IGNORE INTO efootxi_diy_registry VALUES(?,?,?,?,?)',
                    (cid,pack_key,row['person_id'],fingerprint,row['source_sha256']))
                inserted+=1
            receipt=conn.execute('SELECT 1 FROM efootxi_diy_gifts WHERE card_id=?',(cid,)).fetchone()
            if not receipt:
                if registered:
                    raise ValueError('existing DIY card gift ledger is missing; preserved: '+cid)
                timestamp=int(time.time())
                released=(_table(conn,'efootxi_released_players') and conn.execute(
                    'SELECT 1 FROM efootxi_released_players WHERE id=?',(int(cid),)).fetchone())
                if released:
                    conn.execute('INSERT INTO efootxi_diy_gifts VALUES(?,?,NULL,?,?)',
                                 (cid,pack_key,'prior_release',timestamp));skipped+=1
                else:
                    serial=player_identity.allocate(conn)
                    player,spent=player_migration.prepare_gift(row['payload'],serial,policy,timestamp)
                    player['_efootxi_gift']=source
                    player['_diy_pack_key']=pack_key
                    conn.execute('INSERT INTO gameplayers(id,serial,json,source,acquired_at) VALUES(?,?,?,?,?)',
                        (int(cid),serial,compact(player),source,str(timestamp)))
                    conn.executemany('INSERT INTO careerplan(id,serial,category,points,at) VALUES(?,?,?,?,?)',
                        [(int(cid),serial,group,points,str(timestamp))for group,points in spent.items() if points])
                    conn.execute('INSERT INTO efootxi_diy_gifts VALUES(?,?,?,?,?)',
                                 (cid,pack_key,serial,'granted',timestamp));gifted+=1
            if fail_after is not None and number==fail_after:
                raise RuntimeError('injected DIY installation interruption')
        extras=install_extras(conn) if install_extras is not None else None
        if include_pool:
            _put_pool(conn,data)
            _activate_prefix(conn,agent_id)
        already=bool(conn.execute('SELECT 1 FROM efootxi_diy_versions WHERE revision=?',(data['revision'],)).fetchone())
        conn.execute('INSERT OR IGNORE INTO efootxi_diy_versions VALUES(?)',(data['revision'],))
        marker=MARKER if pack_key==PACK_KEY else 'efootxi_diy_'+pack_key
        store.set_meta(conn,marker,data['revision'])
        conn.commit()
        return {'already_applied':already,'inserted':inserted,'gifted':gifted,'prior_release_skips':skipped,
                'agent_id':agent_id,'available':True,'revision':data['revision'],'extras':extras}
    except Exception:
        conn.rollback();raise


def install(conn,data=None,*,fail_after=None):
    data=load_data()if data is None else validate_data(data)
    if data is None:return {'already_applied':True,'inserted':0,'gifted':0,'available':False}
    return _install_reviewed(conn,data,source=SOURCE,fail_after=fail_after)
