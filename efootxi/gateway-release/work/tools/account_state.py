"""Persisted offline resource grant and own-account presentation (E41)."""
import copy
import json
import sqlite3
import unicodedata
import club_store as store
import player_training

RESOURCE_COUNT = 99999
VIEIRA_ID = 17592186179005
PROFILE = 'account_profile_template_v1'
AVATAR_ICONS = 'account_avatar_icon_ids_v1'
AVATAR_BACKGROUNDS = 'account_avatar_bg_ids_v1'


def item_key(item):
    return ':'.join(str(item.get(k, 0)) for k in ('item_type', 'grade', 'effect'))


def configure(conn, login):
    """Explicit persistent fixed-balance policy requested by the player."""
    rows = player_training.inventory((login.get('entry_info') or {}).get('item_list'))
    saved = {item_key(r['item']): dict(item=r['item'], inventory_num=RESOURCE_COUNT) for r in rows}
    store.set_meta(conn, 'account_inventory', json.dumps(list(saved.values())))
    store.set_meta(conn, 'account_resource_fixed', str(RESOURCE_COUNT))
    for k in ('gp', 'coin', 'season_point'):
        store.set_meta(conn, k, str(RESOURCE_COUNT))
    if not store.get_meta(conn, 'user_name', ''):
        store.set_meta(conn, 'user_name', 'efootxi')
    avatar = copy.deepcopy((login.get('pes_user_info') or {}).get('avatar') or {})
    avatar.update(is_already_set='YES', player_id=VIEIRA_ID, special_id=0,
                  background_id=1, special_id_background=0, is_enable_player='YES',
                  is_enable_background='YES', material_key_player='MATERIAL_KEY_NONE',
                  material_key_background='MATERIAL_KEY_NONE')
    if not store.get_meta(conn, 'avatar', ''):
        store.set_meta(conn, 'avatar', json.dumps(avatar))


def _saved(conn, key, default):
    try:
        value = json.loads(store.get_meta(conn, key, ''))
        return value if isinstance(value, type(default)) else copy.deepcopy(default)
    except (TypeError, ValueError):
        return copy.deepcopy(default)


def _ids(values):
    return list(dict.fromkeys(v for v in values if type(v) is int and 0 < v < 2**63)) if isinstance(values, list) else []


def _own_target(conn, req, supplied=None):
    current = store.get_meta(conn, 'user_id', '')
    target = req.get('target_user_id', req.get('user_id'))
    if target is None and isinstance(supplied, dict):
        target = supplied.get('user_id')
    return current not in ('', '0') and type(target) in (str, int) and str(target) == current


def _profile(conn):
    out = _saved(conn, PROFILE, {})
    uid = store.get_meta(conn, 'user_id', '')
    if uid.isdecimal():
        out['user_id'] = int(uid)
    out['user_name'] = store.get_meta(conn, 'user_name', out.get('user_name', ''))
    avatar = _saved(conn, 'avatar', {})
    if avatar:
        out['avatar'] = avatar
    return out


def _present(conn, value):
    value['user_name'] = store.get_meta(conn, 'user_name', value.get('user_name', ''))
    avatar = _saved(conn, 'avatar', {})
    if avatar:
        value['avatar'] = avatar


def _remember_login(conn, resp):
    """Cache permitted native IDs without committing a caller's transaction."""
    inherited = conn.in_transaction
    if not inherited:
        conn.execute('BEGIN IMMEDIATE')
    try:
        own = resp.get('pes_user_info')
        if isinstance(own, dict):
            store.set_meta(conn, PROFILE, json.dumps(own))
        for key, meta in (('avatar_icon_info_id_list', AVATAR_ICONS),
                          ('avatar_bg_info_id_list', AVATAR_BACKGROUNDS)):
            if isinstance(resp.get(key), list):
                store.set_meta(conn, meta, json.dumps(_ids(resp[key])))
        if not inherited:
            conn.commit()
    except sqlite3.Error:
        if not inherited:
            conn.rollback()
        raise


def user_detail(conn, req, resp):
    """Current native codec reads user_detail_info.user_info, not user_detail."""
    if _own_target(conn, req):
        detail = copy.deepcopy(resp.get('user_detail_info') or {})
        detail['user_info'] = _profile(conn)
        resp['user_detail_info'] = detail
        resp['result'] = 'NOERR'
    return resp


def avatar_list(conn, req, resp):
    """Expose only IDs already supplied by the native login's owned list.

    This is not a global avatar unlock. Extra asset filename suffixes are not
    assumed to be request IDs. Existing richer captured metadata is retained.
    """
    for key, meta, field in (('avatar_icon_list', AVATAR_ICONS, 'player_id'),
                              ('avatar_bg_list', AVATAR_BACKGROUNDS, 'background_id')):
        allowed = _ids(_saved(conn, meta, []))
        original = {row.get(field): row for row in resp.get(key, [])
                    if isinstance(row, dict) and type(row.get(field)) is int}
        material = 'material_key_player' if field == 'player_id' else 'material_key_background'
        resp[key] = [copy.deepcopy(original.get(value) or {
            field: value, 'special_id': 0, 'name': '', 'priority': index,
            'is_disp': 'YES', material: 'MATERIAL_KEY_NONE'})
            for index, value in enumerate(allowed)]
    resp['result'] = 'NOERR'
    return resp


def _error(req, resp, result='ERR_INVALID_PARAM'):
    return dict(resp, msgid=req.get('msgid', resp.get('msgid')), rqid=req.get('rqid'), result=result)


def save_user_info(conn, req, resp):
    """Handle native user_info envelopes and the legacy club-name request.

    Native SET_USER_DETAIL carries identity/platform/avatar copies. Only the
    requested display name is editable here; avatar has its separate command.
    """
    native = req.get('msgid', resp.get('msgid')) == 'CMD_SET_USER_DETAIL'
    supplied = req.get('user_info') if native else req
    if not isinstance(supplied, dict) or native and not _own_target(conn, {}, supplied):
        return _error(req, resp)
    fields = ('user_name',) if native else ('team_name', 'team_name_short', 'user_name')
    values = {key: supplied[key] for key in fields if key in supplied}
    if not values or any(not isinstance(v, str) or not v.strip() or len(v) > 64
                         or any(unicodedata.category(ch) in ('Cc', 'Cs') for ch in v)
                         for v in values.values()):
        return _error(req, resp)
    if conn.in_transaction:
        return _error(req, resp, 'ERR_INVALID_STATE')
    try:
        conn.execute('BEGIN IMMEDIATE')
        for key, value in values.items():
            store.set_meta(conn, key, value)
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        return _error(req, resp, 'ERR_SYSTEM')
    resp['result'] = 'NOERR'
    if native:
        resp['exist_user_name'] = 'NO'
    return resp


def inventory(conn, rows, flat=False):
    saved = json.loads(store.get_meta(conn, 'account_inventory', '[]'))
    if not saved:
        return rows
    flat = flat or bool(rows and 'item' not in rows[0] and 'item_type' in rows[0])
    out = copy.deepcopy(rows or [])
    known = {item_key(r['item']): r for r in saved}
    seen = set()
    for r in out:
        item = r.get('item') or r
        key = item_key(item)
        seen.add(key)
        # Only inventory counters are touched, never present_num or prices.
        if key in known:
            r['count' if flat else 'inventory_num'] = known[key]['inventory_num']
    for key, r in known.items():
        if key in seen:
            continue
        if flat:
            out.append(dict(r['item'], count=r['inventory_num'], pes_point_price=0))
        else:
            out.append(copy.deepcopy(r))
    return out


def apply(conn, resp, mid, req):
    if mid == 'CMD_LOGIN':
        # Snapshot the real native envelope/list, not incoming edit requests.
        # Keep profile edits separate so template refresh cannot reset them.
        _remember_login(conn, resp)
    entry = resp.get('entry_info')
    if isinstance(entry, dict):
        for field, meta in [('gp','gp'), ('coin','coin'), ('coin_value','coin'), ('myclub_coin','coin')]:
            if field in entry:
                entry[field] = int(store.get_meta(conn, meta, '0'))
        if 'user_name' in entry:
            entry['user_name'] = store.get_meta(conn, 'user_name', '')
        if 'item_list' in entry:
            entry['item_list'] = inventory(conn, entry['item_list'], mid == 'CMD_SET_MYCLUB_ENTRY_INFO')
            if 'item_list_num' in entry:
                entry['item_list_num'] = len(entry['item_list'])
    if mid in ('CMD_USE_MYCLUB_ITEM', 'CMD_GET_GPSHOP_ITEM_LIST'):
        resp['item_list'] = inventory(conn, resp.get('item_list', []))
    own = resp.get('pes_user_info') if mid == 'CMD_LOGIN' else None
    if mid == 'CMD_GET_MYCLUB_USER_DETAIL':
        if _own_target(conn, req, resp.get('user_detail')):
            own = resp.get('user_detail')
    if mid == 'CMD_GET_USER_DETAIL':
        detail = resp.get('user_detail_info')
        value = detail.get('user_info') if isinstance(detail, dict) else None
        if isinstance(value, dict) and _own_target(conn, req, value):
            own = value
    if isinstance(own, dict):
        _present(conn, own)
    if mid in ('CMD_GET_MAINMENU_INFO', 'CMD_GET_MYCLUB_ENTRY_INFO', 'CMD_SET_MYCLUB_ENTRY_INFO'):
        for key in ('pes_user_info', 'user_info'):
            value = resp.get(key)
            if isinstance(value, dict) and _own_target(conn, {}, value):
                _present(conn, value)
    if mid == 'CMD_LOGIN' and _saved(conn, 'avatar', {}):
        pid = _saved(conn, 'avatar', {}).get('player_id')
        icons = resp.setdefault('avatar_icon_info_id_list', [])
        if type(pid) is int and pid > 0 and pid not in icons:
            icons.append(pid)
    if 'myleague_point' in resp and store.get_meta(conn, 'account_inventory', ''):
        resp['myleague_point'] = store.season_points(conn)


def save_avatar(conn, req, resp):
    old = _saved(conn, 'avatar', {})
    # The shipped native serializer sends these exact top-level fields.
    if 'set_player_id' in req or 'set_background_id' in req:
        supplied = {target: req[source] for source, target in (
            ('set_player_id', 'player_id'), ('set_background_id', 'background_id')) if source in req}
    else:
        supplied = req.get('avatar') or req.get('avatar_info') or req
    if not isinstance(supplied, dict):
        return _error(req, resp)
    keys = ('player_id','special_id','background_id','special_id_background')
    values = {k:supplied[k] for k in keys if k in supplied}
    if not values or any(type(v) is not int or not 0 <= v < 2**63 for v in values.values()):
        return _error(req, resp)
    if any(value >= 2**31 for key, value in values.items() if key != 'player_id'):
        return _error(req, resp)
    for field, meta in (('player_id', AVATAR_ICONS), ('background_id', AVATAR_BACKGROUNDS)):
        if field in values and values[field] not in (0, old.get(field)) and values[field] not in _ids(_saved(conn, meta, [])):
            return _error(req, resp)
    # Special/resource IDs come from approved list metadata, never arbitrary
    # client payloads. Current owned values may be retained unchanged.
    if any(key in values and values[key] != old.get(key, 0)
           for key in ('special_id', 'special_id_background')):
        return _error(req, resp)
    if conn.in_transaction:
        return _error(req, resp, 'ERR_INVALID_STATE')
    for field, special in (('player_id', 'special_id'), ('background_id', 'special_id_background')):
        if field in values and values[field] != old.get(field):
            old[special] = 0
            suffix = 'player' if field == 'player_id' else 'background'
            old['is_enable_' + suffix] = 'YES'
            old['material_key_' + suffix] = 'MATERIAL_KEY_NONE'
    old.update(values, is_already_set='YES')
    for key in keys:
        old.setdefault(key, 0)
    old.setdefault('is_enable_player', 'YES')
    old.setdefault('is_enable_background', 'YES')
    old.setdefault('material_key_player', 'MATERIAL_KEY_NONE')
    old.setdefault('material_key_background', 'MATERIAL_KEY_NONE')
    try:
        conn.execute('BEGIN IMMEDIATE')
        store.set_meta(conn,'avatar',json.dumps(old));conn.commit()
    except sqlite3.Error:
        conn.rollback()
        return _error(req, resp, 'ERR_SYSTEM')
    resp['avatar_info'] = copy.deepcopy(old)
    if 'avatar' in resp:
        resp['avatar'] = copy.deepcopy(old)
    resp['result']='NOERR'
    return resp
