"""One-owned-copy editor bridge, called on EmbeddedGateway.business only.

No HTTP route and no new native player fields: the native queue receives one
ordinary MessagePack gameplayer in the existing list shape. Persistent edits
never use the response's learned-skill or booster-slot projections as input.
"""
from __future__ import annotations
import base64
import copy
import hashlib
import json
import re

import msgpack
import club_store as store
import editor_i18n
import player_editor
import player_parameters
import inventory_publication

MAX_JSON_BYTES = 16384
MAX_SNAPSHOT_BYTES = 65536

STYLE_LABELS_ZH = {
    0: '无',
    1: '偷猎者', 2: '虚假跑位', 3: '禁区之狐', 4: '站桩式中锋', 5: '组织型前锋',
    6: '有创意的中场指挥官', 7: '高产翼锋', 8: '自由侧翼', 9: '传中专家',
    10: '传统十号位置', 11: '影子前锋', 12: '全能中场', 13: '靠山',
    14: '破坏型中场', 15: '指挥官', 16: '组织大师', 17: '额外前锋',
    18: '进攻型后卫', 19: '防守型后卫', 20: '迭瓦式终结者', 21: '进攻型守门员',
    22: '防守型守门员', 23: '后撤压迫', 24: '锋线施压', 25: '前场埋伏者',
    26: '突前球员', 27: '全能后卫', 28: '传球拦截者', 29: '补位型球员',
    30: '高位防线大师', 31: '紧密盯防者', 32: '纵深防守者', 33: '清道夫门将',
    34: '组织型门将', 35: '高位防线门将',
}
STYLE_LABELS_EN = {
    0: 'None',
    1: 'Goal Poacher', 2: 'False Nine', 3: 'Fox in the Box', 4: 'Target Man',
    5: 'Deep-Lying Forward', 6: 'Creative Playmaker', 7: 'Prolific Winger',
    8: 'Roaming Flank', 9: 'Cross Specialist', 10: 'Classic No. 10',
    11: 'Hole Player', 12: 'Box-to-Box', 13: 'Anchor Man', 14: 'The Destroyer',
    15: 'Orchestrator', 16: 'Build Up', 17: 'Extra Frontman',
    18: 'Offensive Full-back', 19: 'Defensive Full-back', 20: 'Inverted Full-back',
    21: 'Offensive Goalkeeper', 22: 'Defensive Goalkeeper', 23: 'Deep Drop',
    24: 'Front Line Pressure', 25: 'Front Line Poacher', 26: 'Attack Outlet',
    27: 'All Action Defender', 28: 'Pass Disruptor', 29: 'Covering Defender',
    30: 'High Line Master', 31: 'Tight Marking', 32: 'Deep Defensive Line',
    33: 'Sweeper Keeper', 34: 'Build-up Goalkeeper', 35: 'High Line Goalkeeper',
}
STYLE_POSITIONS = {
    1: 'CF', 2: 'CF/SS/AMF', 3: 'CF', 4: 'CF', 5: 'CF/SS',
    6: 'SS/RWF/LWF/AMF/RMF/LMF', 7: 'RWF/LWF', 8: 'RWF/LWF/RMF/LMF',
    9: 'RWF/LWF/RMF/LMF', 10: 'SS/AMF', 11: 'SS/AMF/RMF/LMF/CMF',
    12: 'RMF/LMF/CMF/DMF', 13: 'DMF', 14: 'CMF/DMF/CB', 15: 'CMF/DMF',
    16: 'CB', 17: 'CB', 18: 'RB/LB', 19: 'RB/LB', 20: 'RB/LB',
    21: 'GK', 22: 'GK',
    23: 'CF/SS/RWF/LWF', 24: 'CF/SS/RWF/LWF', 25: 'CF/SS/RWF/LWF',
    26: 'CF/SS', 27: 'CB/LB/RB/DMF', 28: 'CMF/DMF/CB', 29: 'CB/LB/RB',
    30: 'CB', 31: 'CB/LB/RB/DMF', 32: 'CB', 33: 'GK', 34: 'GK', 35: 'GK',
}
# The wire stores raw style IDs. The engine normalizes them before choosing
# the localized style name; raw 14 is Creative Playmaker, not The Destroyer.
# Verified on the shipped r1517 0x82a1d7c / 0x82bb634 paths for all 36 values.
RAW_STYLE_TO_LABEL = (0, 1, 2, 3, 7, 10, 11, 12, 13, 14, 17, 18, 19,
                      5, 6, 16, 21, 22, 8, 9, 15, 20, 4, 23, 24, 25,
                      26, 27, 28, 29, 30, 31, 32, 33, 34, 35)
def _style_labels(language):
    names = (STYLE_LABELS_ZH if editor_i18n.normalize(language) in ('zh-CN', 'zh-TW')
             else STYLE_LABELS_EN)
    return {str(raw): names[label] if label == 0
            else '%s (%s)' % (names[label], STYLE_POSITIONS.get(label, ''))
            for raw, label in enumerate(RAW_STYLE_TO_LABEL)}


_REQUEST_KEYS = frozenset(('kind', 'id', 'serial', 'language', 'revision', 'request_id', 'changes'))


class EditorError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _identity(req):
    if type(req.get('kind', 0)) is not int or req.get('kind', 0) != 0:
        raise EditorError('invalid')
    result = {}
    for key in ('id', 'serial'):
        value = req.get(key)
        if isinstance(value, str) and re.fullmatch(r'[1-9][0-9]{0,18}', value):
            value = int(value)
        if type(value) is not int or not 0 < value <= 0x7fffffffffffffff:
            raise EditorError('invalid')
        result[key] = value
    return result


def revision(player):
    return hashlib.sha256(json.dumps(player, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def _next_slot(player):
    state = player_editor.booster_state(copy.deepcopy(player))
    if not state['capacity_left']:
        return None
    used = set(state['fixed'] + state['original'] + state['added'] + state['legacy'] + state['untracked'])
    return next((slot for slot in (0, 1, 2) if slot not in used), None)


def _view(player, language):
    params = player_parameters.owned_parameters(copy.deepcopy(player))
    if len(params) != 147:
        raise EditorError('invalid')
    state = player_editor.booster_state(copy.deepcopy(player))
    wire = store.wire_player(player, 'list')
    snapshot = msgpack.packb(wire, use_bin_type=True)
    if len(snapshot) > MAX_SNAPSHOT_BYTES:
        raise EditorError('invalid')
    card = player_parameters.card_details(player['gameplayer_id']['id']) or {}
    card_id = str(player['gameplayer_id']['id'])
    name = str(card.get('name') or '')
    locale = editor_i18n.normalize(language)
    if not name or name == card_id or locale in ('zh-CN', 'zh-TW'):
        from player_name_search import load_index
        try:
            name = load_index().display_name(card_id, locale) or name
        except FileNotFoundError:
            pass
    return dict(id=str(player['gameplayer_id']['id']), serial=str(player['gameplayer_id']['serial']),
                revision=revision(player), language=locale,
                labels=editor_i18n.strings(language), name=name or ('#' + card_id),
                level_info=copy.deepcopy(player.get('level_info') or {}),
                weak_foot=dict(accuracy=params[33], usage=params[45]),
                style=dict(attack=params[61], defence=params[62],
                           labels=_style_labels(language)),
                boosters=dict(count=state['count'], next_slot=_next_slot(player)),
                appearance=dict(fields=[]), snapshot_b64=base64.b64encode(snapshot).decode('ascii'))


def _changes(player, request):
    if not isinstance(request, dict) or not request or set(request) - {
            'level_cap', 'weak_foot', 'style', 'unlock_next'}:
        raise EditorError('invalid')
    result = {}
    if 'level_cap' in request:
        if type(request['level_cap']) is not int or request['level_cap'] != 100:
            raise EditorError('invalid')
        result['level_cap'] = 100
    if 'weak_foot' in request:
        weak = request['weak_foot']
        if (not isinstance(weak, dict) or not weak or set(weak) - {'accuracy', 'usage'}
                or any(type(value) is not int or not 0 <= value <= 3 for value in weak.values())):
            raise EditorError('invalid')
        result['weak_foot'] = {dict(accuracy=33, usage=45)[key]: value for key, value in weak.items()}
    if 'style' in request:
        style = request['style']
        if (not isinstance(style, dict) or not style or set(style) - {'attack', 'defence'}
                or any(type(value) is not int or not 0 <= value <= 35
                       for value in style.values())):
            raise EditorError('invalid')
        result['style'] = dict(style)
    if 'unlock_next' in request:
        if request['unlock_next'] is not True:
            raise EditorError('invalid')
        slot = _next_slot(player)
        if slot is None:
            raise EditorError('slot_limit')
        result['open_slots'] = [slot]
    return result


def handle(conn, command, req, *, match_running=False):
    if (not isinstance(req, dict) or set(req) - _REQUEST_KEYS
            or command not in ('read', 'apply', 'reset')):
        raise EditorError('invalid')
    identity = _identity(req)
    language = req.get('language')
    player = store.player_by_key(conn, identity['id'], identity['serial'])
    if player is None:
        raise EditorError('stale')
    if command == 'read':
        return _view(player, language)
    if match_running:
        raise EditorError('busy')
    if (not isinstance(req.get('revision'), str) or not re.fullmatch(r'[0-9a-f]{64}', req['revision'])
            or not isinstance(req.get('request_id'), str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', req['request_id'])):
        raise EditorError('invalid')
    if command == 'reset' and req.get('changes') is not None:
        raise EditorError('invalid')
    # Same executor as game requests, plus an immediate SQLite write lock.
    # Recheck exact card/revision under that lock before changing any value.
    if conn.in_transaction:
        raise EditorError('busy')
    fingerprint = hashlib.sha256(json.dumps(dict(command=command, id=identity['id'],
        serial=identity['serial'], revision=req['revision'], changes=req.get('changes')),
        sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('create table if not exists editor_receipts('
                     'id integer,serial integer,request_id text,fingerprint text,'
                     'primary key(id,serial,request_id))')
        receipt = conn.execute('select fingerprint from editor_receipts where id=? and serial=? and request_id=?',
                               (identity['id'], identity['serial'], req['request_id'])).fetchone()
        player = store.player_by_key(conn, identity['id'], identity['serial'])
        if player is None:
            raise EditorError('stale')
        if receipt:
            if receipt[0] != fingerprint:
                raise EditorError('invalid')
        else:
            if revision(player) != req['revision']:
                raise EditorError('stale')
            if command == 'apply':
                player_editor.apply(conn, identity, **_changes(player, req.get('changes')))
            else:
                player_editor.reset(conn, identity)
            conn.execute('insert into editor_receipts values (?,?,?,?)',
                         (identity['id'], identity['serial'], req['request_id'], fingerprint))
        current = store.player_by_key(conn, identity['id'], identity['serial'])
        response = _view(current, language)
        response['saved'] = True
        response['replayed'] = bool(receipt)
    return response


def dispatch(command, request_json='{}'):
    """Chaquopy entry; Java must submit it to the existing business executor."""
    language = 'en'
    logic = None
    ticket = None
    try:
        if not isinstance(request_json, str) or len(request_json.encode('utf-8')) > MAX_JSON_BYTES:
            raise EditorError('invalid')
        req = json.loads(request_json)
        if isinstance(req, dict):
            language = req.get('language') or 'en'
        import embedded_gateway
        logic = getattr(embedded_gateway, '_logic', None)
        if logic is None:
            raise EditorError('unavailable')
        ticket = inventory_publication.begin(logic)
        data = handle(logic.conn, str(command), req,
                      match_running=bool(getattr(logic, 'session_match_running', False)))
        return json.dumps(dict(ok=True, data=data), ensure_ascii=False)
    except Exception as error:
        code = error.code if isinstance(error, EditorError) else 'invalid'
        return json.dumps(dict(ok=False, code=code, error=editor_i18n.strings(language)[code]), ensure_ascii=False)
    finally:
        if logic is not None:
            inventory_publication.finish(logic, ticket)
