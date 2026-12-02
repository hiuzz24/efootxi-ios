"""Persist native presets and expose resource-proven stadium choices.

The shipped command serializes custom_stadium_data_list (790246c), while LOGIN
returns custom_stadium_list. The SET reply has result/achievement_notification,
not another account snapshot. Additional choices come only from exact native
CDT rows with complete reviewed resources; existing account unlocks survive.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
from pathlib import Path

import club_store as store
import match_protocol as match

COMMAND = 'CMD_SET_MYCLUB_CUSTOM_STADIUM'
DATA = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-stadium-presets.json'
ASSET_DATA = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-stadium-assets.json'
KEY_PREFIX = 'custom_stadium:v1:'
NUMERIC_FIELDS = ('stadium_color1', 'stadium_color2', 'stadium_color3', 'stadium_color4',
    'goalnet_pattern', 'goalnet_color1', 'goalnet_color2', 'pitch_pattern',
    'entrance_set', 'bill_set', 'goal_effect1', 'goal_effect2', 'kickoff_effect')
FIELDS = frozenset(NUMERIC_FIELDS + ('stadium_id', 'custom_stadium_name',
                                   'pitchside_objects', 'has_invalid_assets'))
ASSET_TYPES = frozenset(('ENTRANCE', 'ADVERTISE', 'OBJECT', 'EFFECT_GOAL',
                        'PROJECTION_GOAL', 'PROJECTION_KICKOFF'))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _record(value, *, editing=False):
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError('invalid custom-stadium fields')
    for field in ('stadium_id',) + NUMERIC_FIELDS:
        if type(value[field]) is not int or not 0 <= value[field] <= 0x7FFFFFFF:
            raise ValueError('invalid native stadium integer')
    if not value['stadium_id']:
        raise ValueError('missing stadium identity')
    name = value['custom_stadium_name']
    # The native name editor owns its language-dependent display limit. Bound
    # the transport without truncating Unicode or inventing a translated name.
    if (not isinstance(name, str) or len(name.encode('utf8')) > 256
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ValueError('invalid custom-stadium name')
    objects = value['pitchside_objects']
    if (not isinstance(objects, list) or len(objects) != 6
            or any(type(v) is not int or not 0 <= v <= 0x7FFFFFFF for v in objects)):
        raise ValueError('invalid six-position stadium object list')
    if value['has_invalid_assets'] not in ('YES', 'NO'):
        raise ValueError('invalid native stadium validity flag')
    if editing and value['has_invalid_assets'] != 'NO':
        raise ValueError('native stadium validation rejected selected assets')
    return copy.deepcopy(value)


@functools.lru_cache(maxsize=1)
def defaults():
    doc = json.loads(DATA.read_text('utf8'))
    if (doc.get('schema') != 1 or not isinstance(doc.get('presets'), list)
            or len(doc['presets']) != 3):
        raise ValueError('invalid shipped custom-stadium presets')
    rows = [_record(v) for v in doc['presets']]
    if [r['stadium_id'] for r in rows] != [101, 102, 103]:
        raise ValueError('custom-stadium source identities changed')
    return rows


@functools.lru_cache(maxsize=1)
def asset_unlocks():
    """Return only exact resource-backed nondefault native wire records."""
    doc = json.loads(ASSET_DATA.read_text('utf8'))
    if (doc.get('schema') != 1
            or doc.get('native_sha256') != 'a3cffe8f86d87ecb6407e22363079bd5dc983e955eda69910dbbb4cabf84cd60'
            or not isinstance(doc.get('assets'), list) or not 0 < len(doc['assets']) <= 256):
        raise ValueError('invalid native stadium asset catalogue')
    result, seen = [], set()
    for row in doc['assets']:
        if not isinstance(row, dict):
            raise ValueError('invalid stadium asset record')
        identity, kind = row.get('stadium_asset_id'), row.get('stadium_asset_type')
        name, resources = row.get('stadium_asset_name'), row.get('resources')
        if (type(identity) is not int or not 0 < identity < 2**31
                or not isinstance(kind, str) or kind not in ASSET_TYPES
                or not isinstance(name, str) or not name or len(name.encode('utf8')) > 256
                or any(ord(c) < 32 for c in name)
                or type(row.get('native_default')) is not bool
                or not isinstance(resources, list) or not resources
                or any(not isinstance(p, str) or not p.startswith('/Game/') for p in resources)
                or (kind, identity) in seen):
            raise ValueError('invalid or duplicate native stadium asset identity')
        seen.add((kind, identity))
        if not row['native_default']:
            result.append({key: row[key] for key in (
                'stadium_asset_id', 'stadium_asset_name', 'stadium_asset_type')})
    return result


def unlocked_assets(existing):
    """Append verified options without clearing or renaming account records."""
    if not isinstance(existing, list):
        raise ValueError('native stadium unlock list must be an array')
    result = copy.deepcopy(existing)
    seen = {(r['stadium_asset_type'], r['stadium_asset_id']) for r in existing
            if isinstance(r, dict) and isinstance(r.get('stadium_asset_type'), str)
            and type(r.get('stadium_asset_id')) is int}
    for row in asset_unlocks():
        key = row['stadium_asset_type'], row['stadium_asset_id']
        if key not in seen:
            result.append(copy.deepcopy(row))
            seen.add(key)
    return result


def _identity(conn):
    account = store.get_meta(conn, 'user_id', '')
    if not isinstance(account, str) or not account or len(account) > 128:
        raise ValueError('local stadium account unavailable')
    return account, KEY_PREFIX + hashlib.sha256(account.encode('utf8')).hexdigest()


def presets(conn):
    """Return an independent complete preset list; never seed or clear a save."""
    account, key = _identity(conn)
    original = copy.deepcopy(defaults())
    raw = store.get_meta(conn, key, '')
    if not raw:
        return original
    if len(raw.encode('utf8')) > 32768:
        raise ValueError('custom-stadium save exceeds bounds')
    document = json.loads(raw)
    if (not isinstance(document, dict) or set(document) != {'schema', 'account', 'presets'}
            or document['schema'] != 1 or document['account'] != account
            or not isinstance(document['presets'], list)):
        raise ValueError('invalid custom-stadium save')
    rows = [_record(v) for v in document['presets']]
    if [v['stadium_id'] for v in rows] != [v['stadium_id'] for v in original]:
        raise ValueError('custom-stadium save identity mismatch')
    return rows


def save(conn, request):
    """Atomically update only submitted owned presets; identical retries are noops."""
    incoming = request.get('custom_stadium_data_list')
    if not isinstance(incoming, list) or not 1 <= len(incoming) <= 3:
        raise ValueError('missing native custom_stadium_data_list')
    updates = [_record(v, editing=True) for v in incoming]
    identities = [v['stadium_id'] for v in updates]
    if len(set(identities)) != len(identities):
        raise ValueError('duplicate custom-stadium identity')
    account, key = _identity(conn)
    if conn.in_transaction:
        raise ValueError('custom-stadium write requires a clean transaction')
    try:
        conn.execute('BEGIN IMMEDIATE')
        # Read inside the same write transaction: concurrent preset changes
        # cannot be lost by a stale whole-list overwrite.
        rows = presets(conn)
        known = {v['stadium_id'] for v in rows}
        if any(v not in known for v in identities):
            raise ValueError('stadium is not an owned editable preset')
        by_id = {v['stadium_id']: v for v in updates}
        merged = [by_id.get(v['stadium_id'], v) for v in rows]
        if merged != rows:
            store.set_meta(conn, key, canonical(dict(schema=1, account=account, presets=merged)))
        conn.commit()
        return merged
    except Exception:
        conn.rollback()
        raise


def apply(conn, mid, request, response, *, native_identity=None):
    if mid == COMMAND:
        reply = dict(msgid=COMMAND, rqid=request.get('rqid'),
                     result='ERR_INVALID_PARAM', achievement_notification=[])
        try:
            save(conn, request)
            reply['result'] = 'NOERR'
        except (ValueError, TypeError, KeyError):
            pass
        return reply
    # Entry schemas are not interchangeable. Only replace an existing native
    # field; do not add a modern list to a legacy player/entry response.
    if mid in ('CMD_LOGIN', 'CMD_GET_MYCLUB_ENTRY_INFO', 'CMD_GET_ENTRY_INFO',
               'CMD_SET_MYCLUB_ENTRY_INFO') and response.get('result') == 'NOERR':
        entry = response.get('entry_info')
        if isinstance(entry, dict) and 'custom_stadium_list' in entry:
            entry['custom_stadium_list'] = presets(conn)
        if isinstance(entry, dict) and isinstance(entry.get('stadium_asset_unlocked_list'), list):
            entry['stadium_asset_unlocked_list'] = unlocked_assets(entry['stadium_asset_unlocked_list'])
    if mid == 'CMD_START_GAME' and response.get('result') == 'NOERR':
        _start_presets(conn, request, response, native_identity)
    return response


def _start_presets(conn, request, response, native_identity):
    try:
        mode = match.resolve_mode(conn, request, include_receipts=False)
        if mode not in (match.AI, match.LOCAL, match.SEASON, match.ML):
            return
        active = match.active_match(conn, mode)
        if not isinstance(active, dict) or active.get('started') is not True:
            return
    except (ValueError, TypeError, KeyError):
        return
    project_home_start(conn, request, response, game_id=active.get('game_id'),
                       side=active.get('side'), native_identity=native_identity)


def project_home_start(conn, request, response, *, game_id, side, native_identity=None):
    """Project presets after the mode has committed an exact HOME START."""
    if (side != 'HOME' or request.get('side') not in (None, 'HOME')
            or response.get('result') != 'NOERR'
            or not isinstance(response.get('custom_stadium_list'), list)
            or 'custom_stadium_user_id' not in response):
        return
    try:
        gid = match.match_id(request)
        if match.positive_id(game_id) != gid or match.positive_id(response.get('game_id')) != gid:
            return
        account, _ = _identity(conn)
        if not (account.isascii() and account.isdecimal() and 0 < int(account) < 2**63):
            return
        owner = int(account)
        if native_identity is not None:
            if native_identity.account_uid != owner:
                return
            owner = native_identity.native_uid
        if type(owner) is not int or not 0 < owner < 2**32:
            return
        # The native START consumer compares the wire owner with the LOGIN
        # identity. The preset lookup remains keyed to the saved account.
        rows = presets(conn)
    except (ValueError, TypeError, KeyError):
        return
    response['custom_stadium_list'] = rows
    response['custom_stadium_user_id'] = owner
