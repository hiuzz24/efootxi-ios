"""Expose reviewed special kits without equipping the whole available catalogue.

Every admitted ID has both a native outfield palette slot and an actual parsed
Texture2D with ETC2 mip data in the current base assets. No guessed festival ID,
downloaded patch code, log writer or texture replacement is used here.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path

import team_kits

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-special-kits.json'
POLICY = 'resource-verified-special-uniforms-v1'
MAX_BYTES = 64 * 1024


def revision(document):
    value = {key: item for key, item in document.items() if key != 'revision'}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode('utf8')).hexdigest()


def _sha(value):
    return (isinstance(value, str) and len(value) == 64
            and all(ch in '0123456789abcdef' for ch in value))


def validate_data(document):
    if (not isinstance(document, dict)
            or set(document) != {'schema', 'policy', 'sources', 'uniforms', 'revision'}
            or document.get('schema') != 1 or document.get('policy') != POLICY
            or document.get('revision') != revision(document)):
        raise ValueError('invalid special-kit catalogue/integrity')
    sources = document.get('sources')
    if (not isinstance(sources, dict)
            or not _sha(sources.get('reference_login_sha256'))
            or not _sha(sources.get('native_kit_table_sha256'))
            or sources.get('base_apk_member') != 'assets/pc0000_mobile_and.pak'
            or not isinstance(sources.get('base_containers'), dict)
            or not sources['base_containers']):
        raise ValueError('missing special-kit resource provenance')
    for container, evidence in sources['base_containers'].items():
        if (not isinstance(container, str) or not container.endswith(('.pak', '.utoc', '.ucas'))
                or not isinstance(evidence, dict) or not _sha(evidence.get('sha256'))
                or type(evidence.get('bytes')) is not int or evidence['bytes'] <= 0):
            raise ValueError('invalid special-kit container evidence')
    native_document = json.loads(team_kits.CATALOG_FILE.read_text(encoding='utf8'))
    if native_document.get('source', {}).get('decoded_sha256') != sources['native_kit_table_sha256']:
        raise ValueError('special-kit palette source changed; resource review required')
    native = native_document.get('teams') or {}
    records = document.get('uniforms')
    if not isinstance(records, list) or not 1 <= len(records) <= 512:
        raise ValueError('invalid special-kit list size')
    seen = set()
    for row in records:
        if not isinstance(row, dict):
            raise ValueError('invalid special-kit record')
        uid, team, slot = row.get('id'), row.get('team'), row.get('slot')
        size = row.get('size')
        if (type(uid) is not int or uid <= 0 or uid in seen
                or type(team) is not int or team <= 0 or type(slot) is not int or not 0 <= slot < 16
                or uid != team * team_kits.STRIDE + slot
                or row.get('texture') != 'PesMobile/Content/Assets/character/Uniform/LowTextures/'
                   + f'T_u{team}p{slot + 1}_Uni_D.uasset'
                or not isinstance(size, list) or len(size) != 2
                or any(type(value) is not int or value <= 0 for value in size)
                or row.get('pixel_format') not in ('PF_ETC2_RGB', 'PF_ETC2_RGBA')
                or not _sha(row.get('evidence_sha256'))
                or not any(item.get('id') == uid and item.get('slot') == slot
                           for item in native.get(str(team), []) if isinstance(item, dict))):
            raise ValueError('special kit lacks an exact native slot/texture')
        seen.add(uid)
    return document


@functools.lru_cache(maxsize=1)
def load_data():
    raw = DATA_FILE.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError('special-kit data size limit')
    return validate_data(json.loads(raw))


def uniform_ids():
    """Only resource-verified special outfield IDs, in the reference UI order."""
    try:
        return [row['id'] for row in load_data()['uniforms']]
    except (OSError, ValueError, TypeError, KeyError):
        return []  # Missing assets/reference never advertise guessed uniforms.


def apply_available(entry):
    """Extend this schema's available list; never alter its equipped selection."""
    if not isinstance(entry, dict) or not isinstance(entry.get('uniform_list'), list):
        return False
    original = entry['uniform_list']
    merged = list(dict.fromkeys(value for value in original if type(value) is int and value > 0))
    for uid in uniform_ids():
        if uid not in merged:
            merged.append(uid)
    if merged == original:
        return False
    entry['uniform_list'] = merged
    return True


def equipped_for_team(conn, team_id, *, league=False):
    """Saved choices for our team; My League rejects inherited foreign defaults.

    Special kits are explicit account choices and may be worn by any selected
    club. Ordinary inherited Dream Team kits must belong to the selected league
    club before they can replace that club's default outfield set.
    """
    import club_store as store
    saved = store.stored_uniforms(conn)
    if not saved or len(saved) > 8:
        return store.default_uniforms(team_id)
    if not league:
        return list(saved)
    special = set(uniform_ids())
    if any(uid in special for uid in saved):
        return list(saved)
    defaults = store.default_uniforms(team_id)
    if all(uid in defaults for uid in saved):
        return list(saved)
    return defaults


def apply_controlled(conn, response, *, team_id, side, league=False):
    """After physical-side placement, set only our side's actually equipped kits."""
    if side not in ('HOME', 'AWAY') or type(team_id) is not int or team_id <= 0:
        raise ValueError('invalid controlled kit side/team')
    target = response.get('uniform_list_' + side.lower()) if isinstance(response, dict) else None
    if not isinstance(target, dict) or 'uniform_list' not in target:
        return False  # Do not invent a different native response schema.
    ids = equipped_for_team(conn, team_id, league=league)
    if not ids:
        return False
    target['uniform_list'] = list(ids)
    if 'base_team_id' in target:
        target['base_team_id'] = team_id
    return True
