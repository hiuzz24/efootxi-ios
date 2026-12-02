"""Project official initial values onto reviewed, unowned card definitions."""
from __future__ import annotations

from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import struct


DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-official-player-defaults.json.gz'
PARAMETER_LAYOUT = struct.Struct('<147H')
VERIFIED_INITIAL = '_official_initial_definition'


def fingerprint(parameters):
    return hashlib.sha256(PARAMETER_LAYOUT.pack(*parameters)).hexdigest()


def initial_values(player):
    """Use the known 145/149-slot layouts for older catalogue definitions."""
    parameters = player.get('parameters')
    if not isinstance(parameters, list):
        return None
    if (len(parameters) == 149 and parameters[145:] == [0, 0, 0, 0]
            and len(player.get('initial_booster_id_list') or []) == 3):
        parameters = parameters[:145]
    if len(parameters) == 145:
        parameters = parameters[:142] + [0, 0] + parameters[142:]
    return parameters if len(parameters) == PARAMETER_LAYOUT.size // 2 else None


@lru_cache(maxsize=1)
def definitions():
    try:
        with gzip.open(DATA_FILE, 'rb') as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return {}
    if data.get('schema') != 1:
        raise ValueError('Unrecognized official initial player data')
    return {int(cid): row for cid, row in data['cards'].items()}


def apply(player):
    """Align an exact level-one definition before display or acquisition."""
    identity = player.get('gameplayer_id') or {}
    if identity.get('serial') != 0 or (player.get('level_info') or {}).get('level') != 1:
        return player
    if player.get(VERIFIED_INITIAL) or player.get('additional_skill_id') or player.get('additional_position'):
        return player
    row = definitions().get(identity.get('id'))
    parameters = initial_values(player)
    if row is None or parameters is None:
        return player
    try:
        changes = row['variants'].get(fingerprint(parameters))
    except (OverflowError, struct.error, TypeError):
        return player
    if changes is None:
        return player
    updated = list(parameters)
    for slot, value in changes:
        updated[slot] = value
    out = dict(player, parameters=updated, play_style=updated[61:63],
               initial_booster_id_list=updated[144:147])
    out[VERIFIED_INITIAL] = True
    if any(14 <= slot <= 40 for slot, _ in changes):
        import native_overall
        out['_overall'] = native_overall.rating(updated)
    if 'country' in row and out.get('_nation_id') in (None, 0):
        out['_nation_id'] = row['country']
    return out
