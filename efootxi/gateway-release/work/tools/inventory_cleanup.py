"""One-off, backed-up exact-instance inventory reduction; no sale or currency.

Legacy zero/missing statistics are unknown. Runtime deletion additionally needs
server-owned complete-from-birth evidence; this module deliberately cannot mint
that evidence from an old card. The separately pinned, pure-memory factory-seed
path may use exact factory gift receipts in a snapshot with no live operations.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import time

import inventory_policy
import player_identity

MARKER='efootxi_inventory_cleanup_v1'
REVISION='inventory-v1'
FRESH_SEED_SHA256='fb8a20c5a8f45b936ec1504722d5f59dd6be2e28d48546258a3856c3fbfada55'
LIFETIME_TABLE='efootxi_owned_lifetime_v1'
LIFETIME_SOURCE='server-from-birth-v1'
_ATTESTED={}


class CleanupError(ValueError):pass


def _table(conn,name):
    return conn.execute('SELECT 1 FROM sqlite_master WHERE type=\'table\' AND name=?',(name,)).fetchone() is not None


def _meta(conn,key,default=''):
    row=conn.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone()
    return row[0] if row else default


def _snapshot(conn):
    # SQLite.backup retains table ordering. Hash the logical dump so DELETE/WAL
    # journal header differences do not reject a fresh, faithful snapshot.
    digest=hashlib.sha256()
    for line in conn.iterdump():digest.update(line.encode('utf8')+b'\0')
    return digest.hexdigest()


def backup_revision(conn):
    if conn.in_transaction:raise CleanupError('inventory backup requires committed state')
    return REVISION+'-'+_snapshot(conn)[:24]


def _verify_backup(conn,path):
    main=next((row[2]for row in conn.execute('PRAGMA database_list')if row[1]=='main'),'')
    if not path:
        if not main:return _snapshot(conn) # Isolated host/in-memory fixtures, never a disk save.
        raise CleanupError('inventory cleanup requires a fresh backup')
    target=Path(path)
    if target.is_symlink() or not target.is_file():raise CleanupError('inventory backup is not an independent file')
    if main and (target.resolve()==Path(main).resolve() or target.samefile(main)):
        raise CleanupError('inventory backup aliases the live database')
    if any(p.exists()and p.stat().st_size for p in
           (Path(str(target)+'-wal'),Path(str(target)+'-journal'))):
        raise CleanupError('inventory backup must be a standalone snapshot')
    with target.open('rb')as stream:
        if stream.read(16)!=b'SQLite format 3\0':raise CleanupError('invalid inventory backup')
    backup=sqlite3.connect(target.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        if backup.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:raise CleanupError('invalid inventory backup')
        current=_snapshot(conn)
        if _snapshot(backup)!=current:raise CleanupError('inventory backup is stale or belongs to another save')
        return current
    finally:backup.close()


def _identity(value):
    if (isinstance(value,dict)and type(value.get('id'))is int and value['id']>0
            and type(value.get('serial'))is int and value['serial']>=0):
        return value['id'],value['serial']
    return None


def _references(conn):
    refs=set();uncertain_ids=set();uncertain=False;aliases={}
    if _table(conn,'owned_identity_aliases'):
        aliases={(pid,old):new for pid,old,new in conn.execute('SELECT id,old_serial,new_serial FROM owned_identity_aliases')}
    def add(value):
        nonlocal uncertain
        identity=_identity(value)
        if identity:
            refs.add(identity)
            if identity in aliases:refs.add((identity[0],aliases[identity]))
        elif isinstance(value,dict)and type(value.get('id'))is int and value['id']>0:
            uncertain_ids.add(value['id'])
        elif value not in ({'id':0,'serial':0},None):uncertain=True
    def walk(value,player_context=False):
        if isinstance(value,list):
            for item in value:walk(item,player_context)
        elif isinstance(value,dict):
            if 'gameplayer_id'in value:add(value['gameplayer_id'])
            if player_context and 'id'in value:add(value)
            for key,child in value.items():
                if key=='gameplayer_id':continue
                if key=='eligible_player_instances':
                    if not isinstance(child,list):
                        add('invalid frozen roster');continue
                    for pair in child:
                        if isinstance(pair,list)and len(pair)==2:add(dict(zip(('id','serial'),pair)))
                        else:add('invalid frozen identity')
                else:walk(child,player_context or any(s in key.lower()for s in('player','bench','roster')))
    def decode(raw):
        nonlocal uncertain
        try:return json.loads(raw)
        except (TypeError,ValueError):uncertain=True;return None
    if _table(conn,'squads'):
        for raw, in conn.execute('SELECT json FROM squads'):
            value=decode(raw)
            if not isinstance(value,dict):uncertain=True
            walk(value)
    for key,raw in conn.execute('SELECT key,value FROM meta'):
        if key=='my_league_state_v1':
            state=decode(raw)
            if isinstance(state,dict):
                walk(state.get('special_squad'));walk(state.get('active'))
            elif state is not None:uncertain=True
        elif (key.endswith('_active_match')or 'frozen'in key
              or key.startswith('efootxi_match_active_')):
            state=decode(raw)
            if state is not None and not isinstance(state,(dict,list)):uncertain=True
            walk(state)
        elif key.startswith('efootxi_match_stats_state_'):
            state=decode(raw)
            # These durable records retain a frozen roster for incomplete
            # settlement retries. A pending result is not proof of zero play.
            if isinstance(state,dict)and state.get('status')=='pending':walk(state.get('active'))
            elif not isinstance(state,dict)or state.get('status')not in('applied','excluded_give_up'):
                uncertain=True
    return refs,uncertain_ids,uncertain


def _zero_status(player):
    if any(type(player.get(k))is int and player[k]>0 for k in('games','goal','assist','red_card')):
        return 'played'
    if all(type(player.get(k))is int and player[k]==0 for k in('games','goal','assist','red_card')):
        return 'zero'
    return 'unknown'


def _trusted_births(conn):
    # Future server tracking may already supply this table. Never CREATE it or
    # populate it during this migration: adopting a legacy zero is unsafe.
    if not _table(conn,LIFETIME_TABLE):return set()
    fields={r[1]for r in conn.execute('PRAGMA table_info('+LIFETIME_TABLE+')')}
    required={'id','serial','source','coverage','birth_id','appearances'}
    if not required<=fields:return set()
    return {(pid,serial)for pid,serial,source,coverage,birth,appearances in conn.execute(
        'SELECT id,serial,source,coverage,birth_id,appearances FROM '+LIFETIME_TABLE)
        if type(pid)is int and pid>0 and type(serial)is int and serial>0
        and source==LIFETIME_SOURCE and coverage=='complete_from_birth'
        and isinstance(birth,str)and bool(birth.strip())and len(birth)<=128
        and type(appearances)is int and appearances==0}


def _factory_gifts(conn):
    if not _table(conn,'efootxi_reserve_gifts'):return {}
    return {(int(pid),serial):(policy,granted)for pid,serial,policy,granted in conn.execute(
        'SELECT card_id,serial,policy_sha256,granted_at FROM efootxi_reserve_gifts')
        if str(pid).isdigit()and type(serial)is int and serial>0}


def _factory_proof(key,player,source,acquired,gifts):
    gift=gifts.get(key)
    if not gift or source!='efootxi:reserve-gift:v1':return False
    policy,granted=gift
    return (isinstance(policy,str)and len(policy)==64 and all(c in'0123456789abcdef'for c in policy)
            and type(granted)is int and granted>0 and str(acquired)==str(granted)
            and type(player.get('acquisition_date'))is int and player['acquisition_date']==granted)


def _no_live_operations(conn):
    receipt_tables=('draw_receipts','managed_draw_receipts','pack_purchase_receipts',
        'scout_purchase_receipts','level_training_receipts','editor_receipts',
        'player_operation_receipts','efootxi_release_receipts','managed_reset_receipts',
        'efootxi_coach_shop_receipts')
    for name in receipt_tables:
        if _table(conn,name)and conn.execute('SELECT 1 FROM "'+name+'" LIMIT 1').fetchone():
            raise CleanupError('factory seed has live operations: '+name)
    if _table(conn,'match_history')and conn.execute('SELECT 1 FROM match_history LIMIT 1').fetchone():
        raise CleanupError('factory seed has match history')
    for key,raw in conn.execute('SELECT key,value FROM meta'):
        if any(s in key for s in('_result_','_stats_state_','_active_match','_frozen_')):
            try:value=json.loads(raw)
            except (ValueError,TypeError):raise CleanupError('factory seed has unknown live state: '+key)
            if value not in(None,{},[],False):raise CleanupError('factory seed has live match state: '+key)
        if key=='my_league_state_v1':
            try:value=json.loads(raw)
            except (ValueError,TypeError):raise CleanupError('factory seed has unknown My League state')
            if value is not None and not isinstance(value,dict):raise CleanupError('factory seed has unknown My League state')
            if value and(value.get('active')or value.get('played')):raise CleanupError('factory seed has played My League state')
        if key=='ai_division_state_v1':
            try:value=json.loads(raw)
            except (ValueError,TypeError):raise CleanupError('factory seed has unknown AI division state')
            if value is not None and not isinstance(value,dict):raise CleanupError('factory seed has unknown AI division state')
            if value and(any(type(value.get(name))is int and value[name]>0
                            for name in('matches','games','wins','draws','losses','total_games'))
                          or value.get('history')):
                raise CleanupError('factory seed has played AI division state')
    if _table(conn,'events'):
        for kind, in conn.execute('SELECT DISTINCT kind FROM events'):
            if kind=='release_defaults_repaired':continue
            if any(s in str(kind).lower()for s in('match','stats','draw','purchase','sold','released','training','editor','operation')):
                raise CleanupError('factory seed has live event: '+str(kind))


@dataclass(frozen=True)
class FreshSeedAttestation:
    token:str
    source_sha256:str
    snapshot_sha256:str
    connection_id:int


def attest_fresh_seed(conn,*,source_sha256):
    """Only the exact pinned archive seed, deserialized into pure memory.

    Call before other migrations. A source path, empty roster, truthy flag or
    arbitrary claimed digest is not sufficient: current SQLite bytes must hash
    to the reviewed archive member too. No seed is written here.
    """
    if conn.in_transaction:raise CleanupError('finish transaction before factory attestation')
    if any(row[2]for row in conn.execute('PRAGMA database_list')if row[1]=='main'):
        raise CleanupError('factory seed cleanup is restricted to a pure-memory stage')
    if source_sha256!=FRESH_SEED_SHA256 or hashlib.sha256(conn.serialize()).hexdigest()!=FRESH_SEED_SHA256:
        raise CleanupError('unreviewed factory seed source')
    _no_live_operations(conn)
    proof=FreshSeedAttestation(secrets.token_hex(16),source_sha256,_snapshot(conn),id(conn))
    _ATTESTED[proof.token]=proof
    return proof


def _definitions(conn):
    if not _table(conn,'managed_cards'):return {}
    fields={r[1]for r in conn.execute('PRAGMA table_info(managed_cards)')}
    if not {'card_id','payload','card_type'}<=fields:return {}
    result={}
    for cid,raw,kind in conn.execute('SELECT card_id,payload,card_type FROM managed_cards'):
        try:payload=json.loads(raw)
        except (TypeError,ValueError):continue
        result[str(cid)]={'card_type':kind,'payload':payload}
    return result


def _run(conn,*,document=None,backup_path=None,attestation=None,fail_after=None):
    if conn.in_transaction:raise CleanupError('finish transaction before inventory cleanup')
    if _meta(conn,MARKER):return {'already_applied':True,'deleted':0}
    conn.execute('BEGIN IMMEDIATE')
    try:
        if _meta(conn,MARKER):conn.rollback();return {'already_applied':True,'deleted':0}
        fresh=attestation is not None
        if fresh:
            if (not isinstance(attestation,FreshSeedAttestation)
                    or _ATTESTED.get(attestation.token)!=attestation
                    or attestation.connection_id!=id(conn)
                    or attestation.snapshot_sha256!=_snapshot(conn)):
                raise CleanupError('factory attestation is missing, stale or belongs to another stage')
            if any(row[2]for row in conn.execute('PRAGMA database_list')if row[1]=='main'):
                raise CleanupError('factory seed cleanup is restricted to a pure-memory stage')
            _no_live_operations(conn);snapshot=attestation.snapshot_sha256
        else:snapshot=_verify_backup(conn,backup_path)
        refs,uncertain_ids,uncertain_refs=_references(conn)
        definitions=_definitions(conn);births=_trusted_births(conn)
        gifts=_factory_gifts(conn)if fresh else {}
        report={key:0 for key in('processed','deleted','retained_target','retained_policy_unknown',
            'retained_reference_unknown','retained_referenced','retained_played','retained_statistics_unknown')}
        targets=[]
        for pid,serial,raw,source,acquired in conn.execute('SELECT id,serial,json,source,acquired_at FROM gameplayers ORDER BY id,serial'):
            report['processed']+=1;key=(pid,serial)
            choice=inventory_policy.decision(pid,definitions.get(str(pid)),document=document)
            action=choice.get('action')
            if action=='retain':reason='target'
            elif action!='exclude':reason='policy_unknown'
            elif key in refs:reason='referenced'
            elif uncertain_refs or pid in uncertain_ids:reason='reference_unknown'
            else:
                try:player=json.loads(raw)
                except (ValueError,TypeError):player=None
                if not isinstance(player,dict)or _identity(player.get('gameplayer_id'))!=key:
                    reason='statistics_unknown'
                else:
                    status=_zero_status(player)
                    if status=='played':reason='played'
                    elif status!='zero':reason='statistics_unknown'
                    elif fresh and _factory_proof(key,player,source,acquired,gifts):reason=None
                    elif not fresh and key in births:reason=None
                    else:reason='statistics_unknown'
            if reason:report['retained_'+reason]+=1
            else:targets.append(key)
        if fail_after==0:raise RuntimeError('injected inventory cleanup interruption')
        if targets:
            # Preserve sequence space before removing a maximum serial. Existing
            # acquisition/gift/receipt/alias rows and all definitions stay intact.
            short=[s for _,s in targets if 0<s<2147483647]
            if short:player_identity.retain_high_water(conn,max(short))
            conn.execute('CREATE TABLE IF NOT EXISTS efootxi_released_players('
                'id integer,serial integer,released_at integer,primary key(id,serial))')
            timestamp=int(time.time())
            for index,key in enumerate(targets,1):
                for table in('warehouse','careerplan','rentals'):
                    if _table(conn,table):conn.execute('DELETE FROM '+table+' WHERE id=? AND serial=?',key)
                if conn.execute('DELETE FROM gameplayers WHERE id=? AND serial=?',key).rowcount!=1:
                    raise CleanupError('inventory identity changed during cleanup')
                conn.execute('INSERT OR IGNORE INTO efootxi_released_players VALUES(?,?,?)',(*key,timestamp))
                report['deleted']+=1
                if fail_after==index:raise RuntimeError('injected inventory cleanup interruption')
        report.update(already_applied=False,scope='factory_seed'if fresh else'backed_up_runtime',
                      snapshot_sha256=snapshot)
        conn.execute('INSERT INTO meta(key,value) VALUES(?,?)',(MARKER,json.dumps(report,sort_keys=True)))
        conn.commit()
        if fresh:_ATTESTED.pop(attestation.token,None)
        return report
    except Exception:conn.rollback();raise


def migrate(conn,*,backup_path=None,document=None,fail_after=None):
    return _run(conn,backup_path=backup_path,document=document,fail_after=fail_after)


def prune_fresh_seed(conn,*,attestation,document=None,fail_after=None):
    if attestation is None:raise CleanupError('factory attestation required')
    return _run(conn,attestation=attestation,document=document,fail_after=fail_after)
