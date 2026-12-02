"""Bind the authored Thierry Henry card to his licensed native identity."""
from __future__ import annotations

import copy
import json

LEGACY_ID = '89138019956642'
OFFICIAL_ID = '89139361874801'
PERSON_ID = int(OFFICIAL_ID) & ((1 << 18) - 1)
CARD_ID = str((int(LEGACY_ID) & ~((1 << 18) - 1)) | PERSON_ID)
MOTION = (0, 1, 1, 0, 2, 4, 0, 0, 2, 30)
COM = (0, 1, 0, 1, 0, 0, 0)
IDENTITY_KEY = 'efootxi_diy_henry_licensed_id'


def bind_parameters(parameters):
    if len(parameters) not in (145, 147):
        raise ValueError('Unexpected DIY Henry parameter layout')
    values = list(parameters)
    values[51:61] = MOTION
    values[63:70] = COM
    return values


def project_card(card):
    row = copy.deepcopy(card)
    if row['slug'] != 'henry' or row['payload']['gameplayer_id'] != {'id': int(LEGACY_ID), 'serial': 0}:
        raise ValueError('Unexpected authored Henry identity')
    row['person_id'] = PERSON_ID
    payload = row['payload']
    payload['gameplayer_id']['id'] = int(CARD_ID)
    payload['parameters'] = bind_parameters(payload['parameters'])
    return row


def project_document(document):
    import diy_cards as diy
    import diy_matthews

    cards = dict(document['cards'])
    cards[CARD_ID] = project_card(cards.pop(LEGACY_ID))
    if diy_matthews.CARD_ID in cards:
        row = cards[diy_matthews.CARD_ID]
        cards[diy_matthews.CARD_ID] = dict(row, payload=diy_matthews.project_player(row['payload']))
    gate = dict(document['gate'], definitions_sha256=diy.digest(
        {cid: row['source_sha256'] for cid, row in cards.items()}))
    result = dict(document, cards=cards, gate=gate, cover_card_ids=[
        CARD_ID if cid == LEGACY_ID else cid for cid in document['cover_card_ids']])
    result['revision'] = diy.revision(result)
    return diy.validate_data(result)


def remap_identity(value):
    if isinstance(value, list):
        return [remap_identity(item) for item in value]
    if isinstance(value, dict):
        out = {key: remap_identity(item) for key, item in value.items()}
        if out.get('id') == int(LEGACY_ID) and type(out.get('serial')) is int:
            out['id'] = int(CARD_ID)
        return out
    return value


def migrate(conn, row):
    """Transfer the exact authored card inside the DIY install transaction."""
    import diy_cards as diy

    prior = conn.execute('SELECT fingerprint,payload,card_type,subtype,evidence '
                         'FROM managed_cards WHERE card_id=?', (LEGACY_ID,)).fetchone()
    registry = conn.execute('SELECT pack_key,person_id,payload_sha256,source_sha256 '
                            'FROM efootxi_diy_registry WHERE card_id=?', (LEGACY_ID,)).fetchone()
    receipt = conn.execute('SELECT pack_key FROM efootxi_diy_gifts WHERE card_id=?', (LEGACY_ID,)).fetchone()
    if prior is None and registry is None and receipt is None:
        return
    if LEGACY_ID in getattr(diy, 'IOS_LEGEND_IDS', ()):
        # iOS: this ID is the iOS Legend "Big Time Henry" (own art, owned copies, Legend pool 91008). It is
        # not the DIY registration. Only the DIY pools that list it move to the licensed DIY Henry (CARD_ID);
        # the Legend definition, its owned copies and every other pool stay unchanged.
        if conn.execute('SELECT 1 FROM managed_members WHERE card_id=?', (CARD_ID,)).fetchone():
            return
        for aid, digest, covers in conn.execute(
                'SELECT p.agent_id,p.membership_sha256,p.cover_ids FROM efootxi_diy_packs p '
                'JOIN managed_members m ON p.agent_id=m.agent_id WHERE m.card_id=?', (LEGACY_ID,)).fetchall():
            members = [cid for cid, in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=?', (aid,))]
            if diy.digest(sorted(members, key=int)) != digest:
                raise ValueError('Legacy DIY Henry pool membership differs')
            members = [CARD_ID if cid == LEGACY_ID else cid for cid in members]
            new_digest = diy.digest(sorted(members, key=int))
            conn.execute('UPDATE managed_members SET card_id=? WHERE agent_id=? AND card_id=?', (CARD_ID, aid, LEGACY_ID))
            conn.execute('UPDATE efootxi_diy_packs SET membership_sha256=?,cover_ids=? WHERE agent_id=?',
                         (new_digest, diy.compact([CARD_ID if cid == LEGACY_ID else cid for cid in json.loads(covers)]), aid))
            if diy._table(conn, 'efootxi_diy_pool_merges'):
                conn.execute('UPDATE efootxi_diy_pool_merges SET membership_sha256=? WHERE target_agent_id=? AND membership_sha256=?',
                             (new_digest, aid, digest))
        # The legacy DIY registration (if any) described this shared ID; the licensed DIY Henry is a new card.
        conn.execute('DELETE FROM efootxi_diy_registry WHERE card_id=?', (LEGACY_ID,))
        conn.execute('DELETE FROM efootxi_diy_gifts WHERE card_id=?', (LEGACY_ID,))
        return
    if not prior or registry != (diy.PACK_KEY, int(LEGACY_ID) & diy.PERSON_ID_MASK,
                                 prior[0], row['source_sha256']) or receipt != (diy.PACK_KEY,):
        raise ValueError('Unverified legacy DIY Henry registration')
    previous = json.loads(prior[1])
    if (diy.digest(previous) != prior[0] or prior[2:4] != (row['kind'], row['subtype'])
            or project_card(dict(row, payload=previous))['payload'] != row['payload']):
        raise ValueError('Unverified legacy DIY Henry definition')
    if conn.execute('SELECT 1 FROM gameplayers WHERE id=?', (int(CARD_ID),)).fetchone():
        raise ValueError('Licensed DIY Henry identity already owned')

    # Validate the existing membership digest before touching any related row.
    affected = {}
    for aid, digest, covers in conn.execute(
            'SELECT p.agent_id,p.membership_sha256,p.cover_ids FROM efootxi_diy_packs p '
            'JOIN managed_members m ON p.agent_id=m.agent_id WHERE m.card_id=?', (LEGACY_ID,)):
        members = [cid for cid, in conn.execute(
            'SELECT card_id FROM managed_members WHERE agent_id=?', (aid,))]
        if diy.digest(sorted(members, key=int)) != digest or CARD_ID in members:
            raise ValueError('Legacy DIY Henry pool membership differs')
        members = [CARD_ID if cid == LEGACY_ID else cid for cid in members]
        covers = [CARD_ID if cid == LEGACY_ID else cid for cid in json.loads(covers)]
        affected[aid] = (digest, diy.digest(sorted(members, key=int)), diy.compact(covers))

    evidence = dict(json.loads(prior[4]), person_id=PERSON_ID, official_identity=OFFICIAL_ID)
    fingerprint = diy.digest(row['payload'])
    conn.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)', (
        CARD_ID, fingerprint, diy.compact(row['payload']), *prior[2:4], diy.compact(evidence)))
    for table in ('managed_members', 'managed_consumed', 'managed_serials', 'efootxi_diy_gifts'):
        conn.execute(f'UPDATE {table} SET card_id=? WHERE card_id=?', (CARD_ID, LEGACY_ID))
    conn.execute('UPDATE efootxi_diy_registry SET card_id=?,person_id=?,payload_sha256=? WHERE card_id=?',
                 (CARD_ID, PERSON_ID, fingerprint, LEGACY_ID))
    conn.execute('DELETE FROM managed_cards WHERE card_id=?', (LEGACY_ID,))
    for aid, (prior_digest, new_digest, covers) in affected.items():
        conn.execute('UPDATE efootxi_diy_packs SET membership_sha256=?,cover_ids=? WHERE agent_id=?',
                     (new_digest, covers, aid))
        if diy._table(conn, 'efootxi_diy_pool_merges'):
            merged = conn.execute('SELECT membership_sha256 FROM efootxi_diy_pool_merges '
                                  'WHERE target_agent_id=?', (aid,)).fetchone()
            if merged is not None and merged != (prior_digest,):
                raise ValueError('Legacy combined DIY pool membership differs')
            conn.execute('UPDATE efootxi_diy_pool_merges SET membership_sha256=? WHERE target_agent_id=?',
                         (new_digest, aid))

    old_id, new_id = int(LEGACY_ID), int(CARD_ID)
    for serial, raw in conn.execute('SELECT serial,json FROM gameplayers WHERE id=?', (old_id,)).fetchall():
        player = remap_identity(json.loads(raw))
        for key in ('parameters', '_careerplan_base_parameters'):
            if key in player:
                player[key] = bind_parameters(player[key])
        conn.execute('UPDATE gameplayers SET id=?,json=? WHERE id=? AND serial=?',
                     (new_id, diy.compact(player), old_id, serial))
    for table in ('warehouse', 'careerplan', 'rentals', 'efootxi_released_players'):
        if diy._table(conn, table):
            conn.execute(f'UPDATE {table} SET id=? WHERE id=?', (new_id, old_id))
    for table, key in (('squads', 'squad_id'), ('agents', 'agent_id')):
        for identity, raw in conn.execute(f'SELECT {key},json FROM {table}'):
            before = json.loads(raw)
            after = remap_identity(before)
            if after != before:
                conn.execute(f'UPDATE {table} SET json=? WHERE {key}=?', (diy.compact(after), identity))
    conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)', (IDENTITY_KEY, CARD_ID))
