"""Report historical weekly gifts without deleting owned cards or receipts.

A rotating selection is not a revocation list. Removal from this week's file
does not prove an older definition invalid, nor identify which owned serials
were gifted. Acquisition quarantine is enforced separately by pending_cards.
"""
from __future__ import annotations

import json

import selected_weekly

GIFT_TABLES = ('efootxi_selected_gifts', 'efootxi_reserve_gifts')


def _table(conn, name):
    return conn.execute(
        "select 1 from sqlite_master where type='table' and name=?", (name,)).fetchone() is not None


def install(conn):
    data = selected_weekly.load_data()
    if data is None:
        return {'retired': 0, 'skipped': 'no manifest'}
    admitted = {int(cid) for cid in data.get('cards', {})}
    if not _table(conn, 'efootxi_selected_gifts'):
        return {'retired': 0, 'skipped': 'no ledger'}
    stale = [row[0] for row in conn.execute(
        'SELECT DISTINCT card_id FROM efootxi_selected_gifts') if int(row[0]) not in admitted]
    result=(_repair_reviewed(conn,data) if data.get('selection_ids') else {'retired':0})
    result['preserved_historical_gifts']=len(stale)
    return result


def _identities(value):
    if isinstance(value,dict):
        if type(value.get('id'))is int and type(value.get('serial'))is int:
            yield value['id'],value['serial']
        for child in value.values():yield from _identities(child)
    elif isinstance(value,list):
        for child in value:yield from _identities(child)


def _repair_reviewed(conn,data):
    """Recover exact erroneous auto-gifts, with durable per-copy preimages.

    Historical omissions are not deletions. Only explicit current pending
    evidence plus the original gift receipt can quarantine a copy. Edited,
    manually trained and squad-bound copies retain their data and identity.
    """
    import player_migration, player_parameters, time
    if conn.in_transaction:raise ValueError('reviewed repair requires clean transaction')
    conn.execute('BEGIN IMMEDIATE')
    result={'retired':0,'corrected_gifts':0,'affiliations':0,'protected':0}
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_reviewed_copy_audit('
            'revision TEXT,card_id TEXT,serial INTEGER,operation TEXT,preimage TEXT NOT NULL,'
            'PRIMARY KEY(revision,card_id,serial,operation))')
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_quarantined_gifts('
            'card_id TEXT,serial INTEGER,revision TEXT NOT NULL,preimage TEXT NOT NULL,'
            'PRIMARY KEY(card_id,serial))')
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_quarantine_restorations('
            'card_id TEXT,serial INTEGER,revision TEXT NOT NULL,PRIMARY KEY(card_id,serial))')
        policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),
            'cards':{cid:r['policy'] for cid,r in data['cards'].items()}}
        squad_keys={key for raw, in conn.execute('SELECT json FROM squads') for key in _identities(json.loads(raw))}
        early=set(data.get('user_early_admission_ids',[]))
        for cid in data['selection_ids']:
            row=data['cards'].get(cid)
            if row is not None:
                for serial,raw in conn.execute('SELECT serial,preimage FROM efootxi_quarantined_gifts WHERE card_id=?',(cid,)).fetchall():
                    if conn.execute('SELECT 1 FROM efootxi_quarantine_restorations WHERE card_id=? AND serial=?',(cid,serial)).fetchone():continue
                    prior=json.loads(raw)
                    exists=conn.execute('SELECT 1 FROM gameplayers WHERE id=? AND serial=?',(int(cid),serial)).fetchone()
                    released=(_table(conn,'efootxi_released_players') and conn.execute(
                        'SELECT 1 FROM efootxi_released_players WHERE id=? AND serial=?',(int(cid),serial)).fetchone())
                    if exists or released:continue
                    conn.execute('INSERT INTO gameplayers(id,serial,json,source,acquired_at) VALUES(?,?,?,?,?)',prior['gameplayer'])
                    if prior['warehouse']:conn.execute('INSERT OR IGNORE INTO warehouse VALUES(?,?)',(int(cid),serial))
                    conn.execute('INSERT INTO efootxi_quarantine_restorations VALUES(?,?,?)',(cid,serial,data['revision']))
                    result['restored']=result.get('restored',0)+1
            for ident,serial,raw,source,acquired in list(conn.execute(
                    'SELECT id,serial,json,source,acquired_at FROM gameplayers WHERE id=?',(int(cid),))):
                player=json.loads(raw)
                gift=conn.execute('SELECT 1 FROM efootxi_reserve_gifts WHERE card_id=? AND serial=?',(cid,serial)).fetchone() if _table(conn,'efootxi_reserve_gifts') else None
                exact_gift=bool(gift and source==player_migration.GIFT_SOURCE)
                career=list(conn.execute('SELECT category,points,at FROM careerplan WHERE id=? AND serial=?',(ident,serial)))
                edited=any(k.startswith('_editor') for k in player)
                preimage={'gameplayer':[ident,serial,raw,source,acquired],'careerplan':career,
                    'warehouse':bool(conn.execute('SELECT 1 FROM warehouse WHERE id=? AND serial=?',(ident,serial)).fetchone())}
                if row is None:
                    if cid in early or not exact_gift:continue
                    if (edited or any(points for cat,points,at in career)
                            or player.get('additional_skill_id') or player.get('additional_position')
                            or (ident,serial)in squad_keys):
                        result['protected']+=1;continue
                    conn.execute('INSERT OR IGNORE INTO efootxi_quarantined_gifts VALUES(?,?,?,?)',
                        (cid,serial,data['revision'],selected_weekly.compact(preimage)))
                    # Keep all ledgers, progression, statistics and original
                    # serial in the recovery record. Only inventory membership
                    # is withdrawn; no release/sale/currency action occurs.
                    conn.execute('DELETE FROM warehouse WHERE id=? AND serial=?',(ident,serial))
                    conn.execute('DELETE FROM gameplayers WHERE id=? AND serial=?',(ident,serial))
                    result['retired']+=1
                    continue
                changed=False;operation=[]
                definition=row['payload'];target=(definition.get('initial_base_team_id',0),definition.get('initial_base_national_team_id',0))
                oldteam=(player.get('initial_base_team_id',0),player.get('initial_base_national_team_id',0))
                if oldteam==(0,0) and target!=(0,0):
                    player['initial_base_team_id'],player['initial_base_national_team_id']=target
                    changed=True;result['affiliations']+=1;operation.append('affiliation')
                info=player.get('level_info')or{}
                base=player.get('_careerplan_base_parameters')
                abilities=player_migration.ABILITY_INDICES
                untouched=(isinstance(base,list) and len(base)==147 and len(player.get('parameters',[]))==147
                    and all(player['parameters'][i]==base[i] for i in abilities)
                    and not any(points for cat,points,at in career))
                if (exact_gift and not edited and untouched and info.get('level')==info.get('level_limit')==1
                        and row['policy'][1]>1 and not player.get('additional_skill_id') and not player.get('additional_position')):
                    rebuilt,spent=player_migration.prepare_gift(definition,serial,policy,
                        int(player.get('acquisition_date')or acquired or time.time()))
                    for key in ('parameters','level_info','play_style','initial_booster_id_list',
                                '_careerplan_base_parameters','_level_training_curve','_efootxi_allocation_policy'):
                        if key in rebuilt:player[key]=rebuilt[key]
                    conn.executemany('INSERT INTO careerplan(id,serial,category,points,at) VALUES(?,?,?,?,?)',
                        [(ident,serial,cat,points,str(int(time.time()))) for cat,points in spent.items() if points])
                    changed=True;result['corrected_gifts']+=1;operation.append('incorrect-default-level-one')
                if changed:
                    conn.execute('INSERT OR IGNORE INTO efootxi_reviewed_copy_audit VALUES(?,?,?,?,?)',
                        (data['revision'],cid,serial,'+'.join(operation),selected_weekly.compact(preimage)))
                    conn.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                        (selected_weekly.compact(player),ident,serial))
        conn.commit();return result
    except Exception:
        conn.rollback();raise
