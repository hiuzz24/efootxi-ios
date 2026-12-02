"""User-authorized UCL seats, projected only for new local cup instances."""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
from pathlib import Path

from cup_service import CupError, fingerprint

REPLACEMENTS={21:121,23:120,26:102,28:179,29:122,30:191,31:116,32:265,35:131}
MAX_BYTES=1024*1024


def apply(catalogue,bindings,*,path):
    path=Path(path)
    if not path.is_file():return catalogue
    if path.stat().st_size>MAX_BYTES:raise CupError('ucl_defaults_size_limit')
    with gzip.open(path,'rb')as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise CupError('ucl_defaults_size_limit')
    document=json.loads(raw)
    edition=catalogue['editions']['UCL'];source=document.get('source',{})
    rows=document.get('replacements',[])
    if (document.get('schema')!=1 or document.get('enabled')is not True
            or source.get('cpk_sha256')!=catalogue['source']['cpk_sha256']
            or source.get('edition_teams_sha256')!=fingerprint(edition['teams'])
            or source.get('edition_definition_sha256')!=fingerprint(edition['definition'])
            or len(rows)!=9 or {r.get('slot'):r.get('team_id')for r in rows}!=REPLACEMENTS):
        raise CupError('ucl_defaults_source_mismatch')
    for row in rows:
        tid=row['team_id'];binding=bindings.get('teams',{}).get(str(tid),{})
        opponent=binding.get('opponent',{});players=opponent.get('player_list',[])
        proof=row.get('native_cards',[])
        if (binding.get('official_roster_verified')is not True
                or binding.get('native_tactics_verified')is not True
                or binding.get('schema_validated')is not True
                or binding.get('match_binding_ready')is not True
                or 'UCL'not in binding.get('allowed_modes',[])
                or row.get('opponent_sha256')!=fingerprint(opponent)
                or not 11<=len(players)<=40 or len(proof)!=len(players)
                or [r.get('card_id')for r in proof]!=[str(p['gameplayer_id']['id'])for p in players]):
            raise CupError('ucl_defaults_roster_changed')
        for p,native in zip(players,proof):
            if (p.get('initial_base_team_id')!=tid or native.get('club_team_id')!=tid
                    or native.get('national_theme')is not False
                    or not isinstance(native.get('row_sha256'),str)or len(native['row_sha256'])!=64):
                raise CupError('ucl_defaults_requires_exact_club_cards')
    import cup_field
    result=copy.deepcopy(catalogue)
    projected=cup_field.resolve(result,'UCL',{str(slot):tid for slot,tid in REPLACEMENTS.items()})
    names={r['team_id']:r['display_name']for r in rows}
    for row in projected['teams']:
        if row['id']in names:row['name']=names[row['id']]
    projected['local_default_source']=dict(policy='user_authorized_missing_seats_only',
        contract_sha256=hashlib.sha256(raw).hexdigest(),native_or_device_acceptance=False)
    result['editions']['UCL']=projected
    return result
