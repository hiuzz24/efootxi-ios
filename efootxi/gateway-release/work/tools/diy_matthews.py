"""Move the authored Matthews booster out of the new official ID 241."""
from __future__ import annotations

import json

CARD_ID = '89136409345905'
OLD_BOOSTER = 241
CUSTOM_BOOSTER = 247


def project_player(player):
    ident = player.get('gameplayer_id') or {}
    initial = player.get('initial_booster_id_list')
    if (not isinstance(ident, dict) or ident.get('id') != int(CARD_ID) or not isinstance(initial, list)
            or len(initial) != 3 or initial[0] != OLD_BOOSTER):
        return player
    from player_parameters import BOOSTER_OFFSET

    result = dict(player, initial_booster_id_list=[CUSTOM_BOOSTER, *initial[1:]])
    for key in ('parameters', '_careerplan_base_parameters'):
        if key not in player:
            continue
        values = list(player[key])
        offset = BOOSTER_OFFSET.get(len(values))
        if offset is None or values[offset] not in (0, OLD_BOOSTER, CUSTOM_BOOSTER):
            raise ValueError('Unexpected authored Matthews booster slot')
        values[offset] = CUSTOM_BOOSTER
        result[key] = values
    return result


def migrate(conn, row):
    """Update only the audited authored definition and its owned copies."""
    import diy_cards as diy

    prior = conn.execute('SELECT fingerprint,payload,card_type,subtype FROM managed_cards '
                         'WHERE card_id=?', (CARD_ID,)).fetchone()
    if prior is None:
        return
    previous = json.loads(prior[1])
    if previous == row['payload']:
        return
    registry = conn.execute('SELECT pack_key,person_id,payload_sha256,source_sha256 '
                            'FROM efootxi_diy_registry WHERE card_id=?', (CARD_ID,)).fetchone()
    if (registry != (diy.PACK_KEY, row['person_id'], prior[0], row['source_sha256'])
            or diy.digest(previous) != prior[0] or prior[2:] != (row['kind'], row['subtype'])
            or project_player(previous) != row['payload']):
        raise ValueError('Unverified legacy DIY Matthews definition')
    fingerprint = diy.digest(row['payload'])
    conn.execute('UPDATE managed_cards SET fingerprint=?,payload=? WHERE card_id=?',
                 (fingerprint, diy.compact(row['payload']), CARD_ID))
    conn.execute('UPDATE efootxi_diy_registry SET payload_sha256=? WHERE card_id=?', (fingerprint, CARD_ID))
    for serial, raw in conn.execute('SELECT serial,json FROM gameplayers WHERE id=?', (int(CARD_ID),)).fetchall():
        player = json.loads(raw)
        projected = project_player(player)
        if projected is not player:
            conn.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                         (diy.compact(projected), int(CARD_ID), serial))
