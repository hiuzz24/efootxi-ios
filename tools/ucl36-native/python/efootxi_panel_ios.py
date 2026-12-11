import efx_special_only as special_only
"""Efootxi in-game panel on iOS (25 Oct). The dylib opens efootxi/panel/index.html in a WKWebView over the game and
forwards each JS call to dispatch(command, request_json) under the gateway lock, on the same SQLite connection the
game requests use (embedded_gateway._logic.conn). Every write is one transaction; the game screens show the change
after they are reopened.

Features: own-club editor (abilities 40..120, level cap up to 50, playing style, up to 10 extra skills on top of the
5 native training slots), card search by name over the whole catalogue + free copy to the club (DIY-lite), coach
shop (every manager in Coach.bin), training mode, progression reset, diagnostics, buff state."""
import copy, json, logging, time, uuid
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent if Path(__file__).resolve().parent.name != 'bridge' else Path(__file__).resolve().parents[1]
REPAIR_BUILD = 'EFX-20261028-R2'
LEVEL_CAP_MAX = 50
EXTRA_SKILLS_MAX = 10   # unused name kept for old pages
INNATE_MAX = 10         # the client lists at most 10 card skills; an 11th empties the whole skill list (25 Oct, CR7 BT)
SLOTS_MAX = 5           # native training slots (additional_skill_id)
STAT_MIN, STAT_MAX = 40, 120
STATS = [  # (wire index, label) in the game's own order
    (14, 'Offensive Awareness'), (18, 'Ball Control'), (17, 'Dribbling'), (19, 'Tight Possession'),
    (21, 'Low Pass'), (22, 'Lofted Pass'), (20, 'Finishing'), (23, 'Heading'), (27, 'Place Kicking'), (28, 'Curl'),
    (34, 'Speed'), (38, 'Acceleration'), (37, 'Kicking Power'), (39, 'Jump'), (35, 'Physical Contact'),
    (36, 'Balance'), (40, 'Stamina'), (15, 'Defensive Awareness'), (24, 'Ball Winning'), (25, 'Aggression'),
    (26, 'Defensive Engagement'), (16, 'GK Awareness'), (29, 'GK Catching'), (30, 'GK Parrying'),
    (31, 'GK Reflexes'), (32, 'GK Reach')]
STAT_INDEX = {i for i, _ in STATS}
# 26 Oct: 35/36 and the GK block checked on real cards (Messi 35=59 36=98: Physical Contact / Balance) and on the
# official growth groups (player_operations.AUTO_GROUP_INDICES: GK2 = 30+32, GK3 = 29+31).
POSITIONS = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
ATTACK_STYLES = [  # 28 Oct: wire IDs checked on 7,093 official cards; names as the client shows them
    {'id': 0, 'name': '-'},
    {'id': 1, 'name': 'Goal Poacher (Săn bàn)'},
    {'id': 2, 'name': 'Dummy Runner (Chim mồi)'},
    {'id': 3, 'name': 'Fox in the Box (Cáo trong vòng cấm)'},
    {'id': 4, 'name': 'Prolific Winger (Cầu thủ chạy cánh)'},
    {'id': 5, 'name': 'Classic No. 10 (Số 10 cổ điển)'},
    {'id': 6, 'name': 'Hole Player (Hoạt động giữa các tuyến)'},
    {'id': 7, 'name': 'Box-to-Box (Tiền vệ con thoi)'},
    {'id': 8, 'name': 'Anchor Man (Mỏ neo)'},
    {'id': 9, 'name': 'The Destroyer (Máy quét)'},
    {'id': 10, 'name': 'Extra Frontman (Hậu vệ dâng cao)'},
    {'id': 11, 'name': 'Attacking Full-back (Hậu vệ cánh tấn công)'},
    {'id': 12, 'name': 'Defensive Full-back (Hậu vệ cánh phòng ngự)'},
    {'id': 13, 'name': 'Deep-lying Forward (Tiền đạo lùi)'},
    {'id': 14, 'name': 'Creative Playmaker (Nhạc trưởng sáng tạo)'},
    {'id': 15, 'name': 'Build Up (Phát động tấn công)'},
    {'id': 16, 'name': 'Attacking Goalkeeper (Thủ môn tấn công)'},
    {'id': 17, 'name': 'Defensive Goalkeeper (Thủ môn phòng ngự)'},
    {'id': 18, 'name': 'Roaming Flank (Cánh tự do)'},
    {'id': 19, 'name': 'Cross Specialist (Chuyên gia tạt bóng)'},
    {'id': 20, 'name': 'Orchestrator (Nhà điều phối)'},
    {'id': 21, 'name': 'Full-back Finisher (Hậu vệ cánh dứt điểm)'},
    {'id': 22, 'name': 'Target Man (Tiền đạo mục tiêu)'},
    {'id': 34, 'name': 'Build-up GK (Thủ môn phát động)'},
    {'id': 35, 'name': 'High Line GK (Thủ môn dâng cao)'},
]
DEFENSIVE_STYLES = [
    {'id': 0, 'name': '-'},
    {'id': 24, 'name': 'Front Line Pressure (Áp lực tuyến đầu)'},
    {'id': 25, 'name': 'Front Line Poacher (Săn bóng tuyến đầu)'},
    {'id': 26, 'name': 'Attack Outlet (Trạm đón phản công)'},
    {'id': 23, 'name': 'Press Back (Lùi về gây áp lực)'},
    {'id': 8, 'name': 'Anchor Man (Mỏ neo)'},
    {'id': 7, 'name': 'Box-to-Box (Tiền vệ con thoi)'},
    {'id': 28, 'name': 'Pass Disruptor (Đánh chặn đường chuyền)'},
    {'id': 27, 'name': 'All-action Defender (Hậu vệ đa năng)'},
    {'id': 9, 'name': 'The Destroyer (Máy quét)'},
    {'id': 29, 'name': 'Covering Role (Bọc lót)'},
    {'id': 30, 'name': 'High Line Master (Bậc thầy hàng thủ dâng cao)'},
    {'id': 32, 'name': 'Deep Defender (Hậu vệ lùi sâu)'},
    {'id': 31, 'name': 'Tough Marker (Kèm người chặt)'},
    {'id': 16, 'name': 'Offensive Goalkeeper (Thủ môn tấn công)'},
    {'id': 17, 'name': 'Defensive Goalkeeper (Thủ môn phòng ngự)'},
    {'id': 33, 'name': 'Sweeper GK (Thủ môn quét)'},
]


# Native Playstyle.bin: 0=ATK, 1=DEF, 2=both. IDs are PESDB/wire IDs,
# not the different tmpdb enum. Keep the native behavior unchanged.
STYLE_ATTRIBUTES = {
    **{sid: 0 for sid in (1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 34, 35)},
    **{sid: 1 for sid in (9, 16, 17, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33)},
    7: 2, 8: 2,
}
STYLE_NAMES = {row['id']: row['name'] for row in ATTACK_STYLES + DEFENSIVE_STYLES}
# 28 Oct: slot rules taken from the (61, 62) pairs of 14,332 official cards, replacing the
# Playstyle.bin ATK/DEF attribute guess that hid The Destroyer and both GK styles from the
# main slot. Main = param 61, secondary (defensive) = param 62.
MAIN_STYLE_IDS = frozenset(range(1, 23)) | {34, 35}
SECOND_STYLE_IDS = frozenset(range(23, 34)) | {9, 16, 17}
SOLO_STYLE_IDS = frozenset({7, 8})        # never paired with a secondary style on official cards
STYLE_RULES = dict(main=sorted(MAIN_STYLE_IDS), second=sorted(SECOND_STYLE_IDS), solo=sorted(SOLO_STYLE_IDS))
ATTACK_STYLES = [dict(row, name=row['name'] + (' · dùng riêng' if row['id'] in SOLO_STYLE_IDS else ''))
                 for row in ATTACK_STYLES if row['id'] == 0 or row['id'] in MAIN_STYLE_IDS]
DEFENSIVE_STYLES = [row for row in DEFENSIVE_STYLES if row['id'] == 0 or row['id'] in SECOND_STYLE_IDS]


def _style_pair(values):
    """[main, secondary] exactly as the game stores params 61/62.

    A lone secondary-capable style (9/16/17) with an empty main slot is moved to the main
    slot, the same rule player_parameters.style_pair applies when the card is sent."""
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError('Chọn đúng hai ô style chính/phụ.')
    if any(type(sid) is not int for sid in values):
        raise ValueError('Style không hợp lệ.')
    main, second = values
    if main == 0 and second in MAIN_STYLE_IDS:
        main, second = second, 0
    if main and main not in MAIN_STYLE_IDS:
        raise ValueError('Style chính (ID %d) không có trong game; hãy chọn lại.' % main)
    if second and second not in SECOND_STYLE_IDS:
        raise ValueError('Style phụ (ID %d) không có trong game; hãy chọn lại.' % second)
    if main and main == second:
        raise ValueError('Style chính và phụ phải khác nhau.')
    if main in SOLO_STYLE_IDS and second:
        raise ValueError('Box-to-Box và Anchor Man đứng một mình: để ô style phụ là "-".')
    return [main, second]


_BOOSTER_LIST = None

BOOSTER_NAMES = {
    1: 'Shooting', 2: 'Free kick taking', 3: 'Aerial', 4: 'Passing',
    5: 'Ball carrying', 6: 'Technique', 7: 'Defending', 8: 'Duelling',
    9: 'Agility', 10: 'Physicality', 11: 'Goalkeeping', 12: 'All Stats',
    13: "Striker's instinct", 14: 'Shutdown', 15: 'Hard worker', 16: 'Saving',
    17: 'Crossing', 18: 'Fantasista', 19: 'Regista', 20: 'Rebuilding',
    21: 'Accuracy', 22: 'Offense creator', 23: 'Ball protection', 24: 'Balancer',
    25: 'Counter', 26: 'Aerial block', 27: 'Breakthrough', 28: 'Strength',
    29: 'Off the ball', 30: 'Stealing',
}


# Compact snapshot of real catalog IDs; keep the menu usable without external JSON.
_BOOSTER_FALLBACK_GROUPS = (
    (12, 10, (777,)),
    (1, 1, (1,)),
    (1, 2, (12,)),
    (1, 3, (23, 104, 122, 321, 326, 334, 339, 343, 353, 380, 388, 392, 393, 409, 413, 426, 427, 428, 446, 458, 480, 487, 504)),
    (1, 4, (34,)),
    (1, 5, (45,)),
    (10, 1, (10,)),
    (10, 2, (21,)),
    (10, 3, (32, 113, 128, 302, 377, 399, 416, 463, 515)),
    (10, 4, (43,)),
    (10, 5, (54,)),
    (11, 1, (11,)),
    (11, 2, (22,)),
    (11, 3, (33, 114, 301, 359, 391, 452, 473, 475)),
    (11, 4, (44,)),
    (11, 5, (55,)),
    (12, 1, (59, 94, 99)),
    (12, 2, (60, 95, 100)),
    (12, 3, (61, 96, 101, 121, 132, 133, 170, 171, 208)),
    (12, 4, (62, 97, 102)),
    (12, 5, (63, 98, 103)),
    (13, 1, (64,)),
    (13, 2, (70,)),
    (13, 3, (76, 115, 129, 306, 325, 356, 363, 372, 386, 390, 414, 417, 469, 489, 491, 516)),
    (13, 4, (82,)),
    (13, 5, (88,)),
    (14, 1, (65,)),
    (14, 2, (71,)),
    (14, 3, (77, 116, 406, 457)),
    (14, 4, (83,)),
    (14, 5, (89,)),
    (15, 1, (66,)),
    (15, 2, (72,)),
    (15, 3, (78, 117, 130, 331, 354, 370, 405, 440, 441, 465, 500)),
    (15, 4, (84,)),
    (15, 5, (90,)),
    (16, 1, (67,)),
    (16, 2, (73,)),
    (16, 3, (79, 118, 315, 360, 381, 411, 420, 455, 464, 490)),
    (16, 4, (85,)),
    (16, 5, (91,)),
    (17, 1, (68,)),
    (17, 2, (74,)),
    (17, 3, (80, 119, 312, 355, 373, 407, 418, 431, 436, 444, 470)),
    (17, 4, (86,)),
    (17, 5, (92,)),
    (18, 1, (69,)),
    (18, 2, (75,)),
    (18, 3, (81, 120, 131, 395)),
    (18, 4, (87,)),
    (18, 5, (93,)),
    (19, 1, (172,)),
    (19, 2, (145,)),
    (19, 3, (158, 184, 503)),
    (19, 4, (197,)),
    (2, 1, (2,)),
    (2, 2, (13,)),
    (2, 3, (24, 105, 346, 376, 433)),
    (2, 4, (35,)),
    (2, 5, (46,)),
    (20, 1, (173,)),
    (20, 2, (146,)),
    (20, 3, (159, 185, 350, 385, 422, 445, 454, 478, 483)),
    (20, 4, (198,)),
    (21, 1, (174,)),
    (21, 2, (147,)),
    (21, 3, (160, 186, 317, 338, 341, 357, 361, 384, 401, 408, 415, 429, 482, 486, 488, 494)),
    (21, 4, (199,)),
    (21, 6, (239,)),
    (22, 1, (175,)),
    (22, 2, (148,)),
    (22, 3, (161, 187, 305, 318, 335, 364, 365, 425, 453, 476, 505)),
    (22, 4, (200,)),
    (23, 1, (176,)),
    (23, 2, (149,)),
    (23, 3, (162, 188, 314, 352, 396, 437, 492, 507, 510)),
    (23, 4, (201,)),
    (24, 1, (177,)),
    (24, 2, (150,)),
    (24, 3, (163, 189, 340, 468, 472)),
    (24, 4, (202,)),
    (25, 1, (178,)),
    (25, 2, (151,)),
    (25, 3, (164, 190, 311, 342, 348, 368, 374, 481)),
    (25, 4, (203,)),
    (26, 1, (179,)),
    (26, 2, (152,)),
    (26, 3, (165, 191, 304, 421, 442, 447)),
    (27, 1, (180,)),
    (27, 2, (153,)),
    (27, 3, (166, 192, 337, 344, 400, 424, 497)),
    (27, 4, (205,)),
    (28, 1, (181,)),
    (28, 2, (154,)),
    (28, 3, (167, 193, 308, 322, 328, 367, 382, 398, 498)),
    (28, 4, (157,)),
    (29, 1, (182,)),
    (29, 2, (155,)),
    (29, 3, (168, 194, 313, 332, 349, 358, 362, 379, 438, 459, 466, 496)),
    (29, 4, (206,)),
    (3, 1, (3,)),
    (3, 2, (14,)),
    (3, 3, (25, 106, 123, 329, 336, 439, 461)),
    (3, 4, (36,)),
    (3, 5, (47,)),
    (30, 1, (183,)),
    (30, 2, (156,)),
    (30, 3, (169, 195, 371, 387, 443, 456, 474, 485, 493, 514)),
    (30, 4, (207,)),
    (4, 1, (4,)),
    (4, 2, (15,)),
    (4, 3, (26, 107, 124, 323, 345, 351, 451, 495, 502)),
    (4, 4, (37,)),
    (4, 5, (48,)),
    (5, 1, (5,)),
    (5, 2, (16,)),
    (5, 3, (27, 108, 125, 320, 383, 389, 397, 460, 499, 501, 513)),
    (5, 4, (38,)),
    (5, 5, (49,)),
    (6, 1, (6,)),
    (6, 2, (17,)),
    (6, 3, (28, 109, 126, 303, 310, 327, 330, 366, 394, 412, 419, 462, 467, 484)),
    (6, 4, (39,)),
    (6, 5, (50,)),
    (7, 1, (7,)),
    (7, 2, (18,)),
    (7, 3, (29, 110, 319, 347, 375, 404, 435, 471, 477, 511, 512)),
    (7, 4, (40,)),
    (7, 5, (51,)),
    (8, 1, (8,)),
    (8, 2, (19,)),
    (8, 3, (30, 111, 324, 378, 403, 430)),
    (8, 4, (41,)),
    (8, 5, (52,)),
    (9, 1, (9,)),
    (9, 2, (20,)),
    (9, 3, (31, 112, 127, 402, 423, 506)),
    (9, 4, (42,)),
    (9, 5, (53,)),
    ('Single Stat', 6, (250, 251, 253, 254, 258, 261, 262, 263, 265, 266, 267, 271, 274)),
    ('Single Stat', 7, (542,)),
    ('Single Stat', 8, (283,)),
    ('Special', 3, (134, 135)),
    ('Special', 4, (56, 57, 58, 142, 143, 144)),
)


def _booster_options():
    global _BOOSTER_LIST
    if _BOOSTER_LIST is not None:
        return _BOOSTER_LIST
    items = [
        (0, '0: Không có (None)'),
        (136, '136: Mở ô luyện Craft Booster (Mặc định)'),
        (777, '777: +10 TẤT CẢ chỉ số · mở ngưỡng (HAN)'),
        (100, '100: All Stats (+2 Tất cả chỉ số)'),
        (101, '101: All Stats (+3 Tất cả chỉ số)'),
        (102, '102: All Stats (+4 Tất cả chỉ số)'),
        (103, '103: All Stats (+5 Tất cả chỉ số)'),
    ]
    seen = {k for k, _ in items}
    rows = {}
    for kind, strength, ids in _BOOSTER_FALLBACK_GROUPS:
        name = BOOSTER_NAMES[kind] if isinstance(kind, int) else kind
        for bid in ids:
            rows[bid] = (name, strength)

    cat_file = BUNDLE / 'gateway-release/outputs/reference/efootxi-booster-catalog.json'
    try:
        data = json.loads(cat_file.read_text(encoding='utf-8-sig'))
        boosters = data.get('boosters')
        if not isinstance(boosters, dict) or not boosters:
            raise ValueError('empty or invalid booster catalog')
        catalog_rows = {}
        for bid, row in boosters.items():
            if not bid.isdecimal() or not 0 < int(bid) <= 1023 or not isinstance(row, dict):
                raise ValueError(f'invalid booster entry: {bid}')
            t, strength = row.get('type'), row.get('strength')
            if type(t) is not int or type(strength) is not int or not 1 <= strength <= 63:
                raise ValueError(f'invalid booster type/strength: {bid}')
            name = BOOSTER_NAMES.get(t)
            if not name:
                branch = row.get('native_name_branch')
                name = 'Single Stat' if branch == 'first-attribute' else ('Special' if branch == 'special-subtype' else 'Booster')
            catalog_rows[int(bid)] = (name, strength)
        # Merge only after validation; missing entries retain their real bundled IDs.
        rows.update(catalog_rows)
    except Exception as exc:
        logging.getLogger(__name__).warning(
            'EFX booster catalog unavailable (%s): %s; using bundled booster list', cat_file, exc)

    catalog_items = [(name, strength, bid) for bid, (name, strength) in rows.items() if bid not in seen]
    catalog_items.sort(key=lambda x: (x[0], x[1], x[2]))
    items.extend((bid, f"{bid}: {name} (+{strength})") for name, strength, bid in catalog_items)
    _BOOSTER_LIST = [dict(id=k, name=v) for k, v in items]
    return _BOOSTER_LIST


def _logic():
    import embedded_gateway
    logic = getattr(embedded_gateway, '_logic', None)
    if logic is None:
        raise ValueError('Máy chủ offline chưa sẵn sàng. Vào màn hình chính của game rồi mở lại bảng.')
    return logic


def _int(value, name, lo=None, hi=None):
    if isinstance(value, str) and value.strip().lstrip('-').isdigit():
        value = int(value)
    if type(value) is not int or (lo is not None and value < lo) or (hi is not None and value > hi):
        raise ValueError('%s không hợp lệ' % name)
    return value


def _guard(logic):
    if bool(getattr(logic, 'session_match_running', False)):
        raise ValueError('Đang có trận đấu. Kết thúc trận rồi chỉnh sửa.')


def _names():
    import player_parameters
    doc = player_parameters.card_policy()
    return doc.get('labels', {}), doc.get('cards', {})


_LATIN = None


def _latin(cid):
    global _LATIN
    if _LATIN is None:
        import gzip
        _LATIN = {}
        for base in (BUNDLE, BUNDLE / 'bridge'):
            f = base / 'player_names_latin.json.gz'
            if f.is_file():
                _LATIN = json.loads(gzip.decompress(f.read_bytes())); break
    return _LATIN.get(str(cid)) or _LATIN.get(str(int(cid) & 0xFFFFFFF))


def _card_name(conn, cid, labels=None):
    latin = _latin(cid)
    native = _native_name(conn, cid, labels)
    if latin and native and latin in native:
        return native
    if latin and native and native != latin and not native.isdigit():
        return '%s (%s)' % (latin, native)
    return latin or native


def _native_name(conn, cid, labels=None):
    labels = labels if labels is not None else _names()[0]
    label = labels.get(str(cid))
    if label and label[0]:
        return label[0]
    row = conn.execute('SELECT evidence FROM managed_cards WHERE card_id=?', (str(cid),)).fetchone()
    if row:
        try:
            ev = json.loads(row[0] or '{}'); name = ev.get('name') if isinstance(ev, dict) else None
            if name: return name
        except Exception:
            pass
    base = labels.get(str(int(cid) & 0xFFFFFFF))
    return base[0] if base and base[0] else str(cid)


def _rating(params):
    import native_overall
    try: return native_overall.rating(params)
    except Exception: return None


_X20_KIND_BY_CLASS = {0x50: 'Epic', 0x51: 'Epic', 0x60: 'Highlight', 0x61: 'Highlight', 0x30: 'Trending',
                      0x31: 'Trending', 0x40: 'Featured', 0x10: 'Standard', 0x00: 'Standard'}
_X20_KIND_VI = {'Epic': 'Epic', 'Legendary': 'Huyền thoại', 'Highlight': 'Big Time', 'BigTime': 'Big Time',
                'Featured': 'Featured', 'Trending': 'Trending', 'Standard': 'Thường'}
_X20_TEAMS = None


def _x20_team(team_id):
    global _X20_TEAMS
    if _X20_TEAMS is None:
        try:
            _X20_TEAMS = _team_names()
        except Exception:
            _X20_TEAMS = {}
    row = _X20_TEAMS.get(str(int(team_id or 0))) if team_id else None
    return (row or {}).get('name', '') if isinstance(row, dict) else ''


def _x20_squad_roles(conn):
    """{(id, serial): (vai trò, số áo)} của đội hình chính: 11 đầu = đá chính, sau đó dự bị."""
    try:
        import club_store as store
        sid = store.main_squad_id(conn)
        row = conn.execute('SELECT json FROM squads WHERE squad_id=?', (int(sid),)).fetchone()
        rows = (json.loads(row[0]).get('squad_data') or {}).get('player_list') or [] if row else []
    except Exception:
        return {}
    out = {}
    for n, item in enumerate(rows):
        gid = item.get('gameplayer_id') or {}
        try:
            out[(int(gid.get('id')), int(gid.get('serial')))] = ('main' if n < 11 else 'sub', item.get('uniform_number'), n)
        except Exception:
            pass
    return out


def _summary(conn, player, labels, cards=None, roles=None):
    gid = player['gameplayer_id']; li = player.get('level_info') or {}
    params = player.get('parameters') or []
    pos = params[0] if params and type(params[0]) is int and 0 <= params[0] < 13 else None
    out = dict(id=str(gid['id']), serial=str(gid['serial']), name=_card_name(conn, gid['id'], labels),
               position=POSITIONS[pos] if pos is not None else '?', overall=player.get('_overall') or _rating(params),
               level=li.get('level', 1), level_limit=li.get('level_limit', 1))
    try:
        if cards is None:
            cards = _names()[1]
        card = cards.get(str(gid['id']))
        kind = card[0] if isinstance(card, list) and card and isinstance(card[0], str) else \
            _X20_KIND_BY_CLASS.get((int(gid['id']) >> 40) & 0xFF, '')
        out['kind'] = special_only.category(gid['id']) or ''
        club = _x20_team(player.get('initial_base_team_id'))
        nation = _x20_team(player.get('initial_base_national_team_id'))
        out['team'] = club or nation
        out['nation'] = nation if club else ''
        out['acquired'] = int(player.get('acquisition_date') or 0)
        role = (roles if roles is not None else {}).get((int(gid['id']), int(gid['serial'])))
        out['role'] = role[0] if role else ''
        out['number'] = role[1] if role else None
        out['slot'] = role[2] if role else None
    except Exception:
        pass
    return out


def _player(conn, req):
    import club_store as store
    pid = _int(req.get('id'), 'ID cầu thủ', 1); serial = _int(req.get('serial'), 'serial', 0)
    player = store.player_by_key(conn, pid, serial)
    if not player or not special_only.allowed(pid):
        raise ValueError('Thẻ này đang được ẩn theo bộ lọc Epic / Big Time / Show Time.')
    return player


def _save(conn, player):
    import club_store as store
    pid, serial = store.player_key(player)
    conn.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?', (json.dumps(player, ensure_ascii=False), pid, serial))


def _skill_state(player, params=None):
    """(card's own innate skills, panel innate extras, panel slot skills, slot skills learned in the game)."""
    import player_skills
    if params is None:
        from player_parameters import owned_parameters
        params = owned_parameters(player)
    innate = player_skills.innate_skill_ids(params)
    extra = [x for x in (player.get('_efootxi_extra_skills') or []) if type(x) is int and x in innate]
    try: slots = [x for x in player_skills.learned_skill_ids(player) if x != player_skills.EMPTY_SKILL_ID]
    except Exception: slots = []
    mine = [x for x in (player.get('_efootxi_slot_skills') or []) if type(x) is int and x in slots]
    return innate - set(extra), extra, mine, [x for x in slots if x not in mine]


def set_default_skills(player, params, wanted):
    """Edit one owned copy, preserving learned slots and unknown original flags."""
    import player_skills
    if not isinstance(wanted, list):
        raise ValueError('Danh sách kỹ năng mặc định không hợp lệ.')
    own, extra, slots, learned = _skill_state(player)
    selected = [_int(x, 'kỹ năng mặc định', 0) for x in wanted]
    if len(selected) != len(set(selected)):
        raise ValueError('Kỹ năng mặc định bị trùng.')
    locked = own - player_skills.SELECTABLE_SKILL_IDS
    if any(x not in player_skills.SELECTABLE_SKILL_IDS and x not in locked for x in selected):
        raise ValueError('Kỹ năng này chưa được hỗ trợ trong bản game hiện tại.')
    selected = sorted(set(selected) | locked)
    if len(selected) > INNATE_MAX:
        raise ValueError('Tối đa %d kỹ năng mặc định.' % INNATE_MAX)
    if set(selected) & set(learned):
        raise ValueError('Kỹ năng này đã ở ô luyện thêm; hãy chọn kỹ năng mặc định khác.')
    changed = set(selected) != own
    if changed:
        player.setdefault('_efx_original_default_skills_v1', sorted(own))
        player['_efx_default_skills_v1'] = selected
        # A former panel extra promoted into the default list must not later
        # be cleared by place_skills as an unwanted old extra.
        player['_efootxi_extra_skills'] = [x for x in extra if x not in selected]
        for sid, index in player_skills.PARAMETER_BY_SKILL.items():
            if index < len(params):
                params[index] = int(sid in selected or sid in player['_efootxi_extra_skills'])
    return changed, extra + slots


def _default_skill_rows(player):
    import player_skills
    own, _, _, learned = _skill_state(player)
    return [dict(id=sid, name=player_skills.display_name(sid), selected=sid in own,
                 locked=sid not in player_skills.SELECTABLE_SKILL_IDS,
                 learned=sid in learned)
            for sid in sorted(player_skills.SELECTABLE_SKILL_IDS | own)]


def _capacity(player):
    own, _, _, learned = _skill_state(player)
    return max(0, INNATE_MAX - len(own)) + max(0, SLOTS_MAX - len(learned))


def place_skills(player, params, wanted):
    """Panel skills: innate flags while the card stays at <= INNATE_MAX skills, the rest in the native slots."""
    import player_skills
    own, old_extra, old_slots, learned = _skill_state(player, params)
    picked = []
    for sid in wanted:
        if sid not in player_skills.SELECTABLE_SKILL_IDS: raise ValueError('skill %d không dùng được' % sid)
        if sid in own or sid in learned or sid in picked: continue
        picked.append(sid)
    room_innate = max(0, INNATE_MAX - len(own)); room_slots = max(0, SLOTS_MAX - len(learned))
    if len(picked) > room_innate + room_slots:
        raise ValueError('Tối đa %d skill thêm cho cầu thủ này (%d skill sẵn có + %d ô luyện)' % (
            room_innate + room_slots, len(own), SLOTS_MAX))
    extra, slot_skills = picked[:room_innate], picked[room_innate:]
    for sid in old_extra:
        if sid not in extra: params[player_skills.PARAMETER_BY_SKILL[sid]] = 0
    for sid in extra:
        params[player_skills.PARAMETER_BY_SKILL[sid]] = 1
    try: current = player_skills.learned_skill_ids(player)
    except Exception: current = []
    if len(current) > SLOTS_MAX:
        raise ValueError('Danh sách kỹ năng luyện thêm vượt 5 ô; cần phục hồi dữ liệu cũ trước.')
    new = list(current)
    # Retain the index of every game-trained slot, including empty markers.
    # Clearing a panel skill frees that slot, not every subsequent learned slot.
    for index, sid in enumerate(new):
        if sid in old_slots and sid not in slot_skills:
            new[index] = player_skills.EMPTY_SKILL_ID
    for sid in slot_skills:
        if sid in new:
            continue
        if player_skills.EMPTY_SKILL_ID in new:
            new[new.index(player_skills.EMPTY_SKILL_ID)] = sid
        elif len(new) < SLOTS_MAX:
            new.append(sid)
        else:
            raise ValueError('Không còn ô luyện kỹ năng trống.')
    player['additional_skill_id'] = new
    player.pop('additional_skill', None)
    player['is_skill_added'] = 'YES' if any(x != player_skills.EMPTY_SKILL_ID for x in new) else 'NO'
    player['_efootxi_extra_skills'] = extra; player['_efootxi_slot_skills'] = slot_skills
    return extra, slot_skills


def repair_skill_overflow(player):
    """Players edited before 25 Oct 14:30 can have more than INNATE_MAX card skills (the game then shows none):
    move the panel extras over the limit to free native slots, drop what does not fit. True when changed."""
    import player_skills
    params = player.get('parameters')
    if not isinstance(params, list) or len(params) != 147 or not player.get('_efootxi_extra_skills'):
        return False
    own, extra, slots, learned = _skill_state(player)
    if len(own) + len(extra) <= INNATE_MAX:
        return False
    wanted = [s for s in extra + slots if s not in own]
    room = max(0, INNATE_MAX - len(own)) + max(0, SLOTS_MAX - len([x for x in learned if x not in slots]))
    place_skills(player, params, wanted[:room])   # 26 Oct: drop what does not fit instead of failing the install
    player['parameters'] = params
    return True


def _skill_rows(player):
    import player_skills
    own, extra, slots, learned = _skill_state(player)
    rows = []
    for sid in sorted(player_skills.SELECTABLE_SKILL_IDS):
        name = player_skills.display_name(sid)
        if sid in getattr(player_skills, 'NO_CLIENT_STRING_IDS', ()):
            name += ' · game có thể hiện "Dummy"'
        rows.append(dict(id=sid, name=name,
                         base=sid in own or sid in learned, extra=sid in extra or sid in slots,
                         slot=sid in learned or sid in slots))
    return rows


def _meta_int(conn, key):
    try:
        import club_store as store
        return int(store.get_meta(conn, key, '0') or 0)
    except Exception:
        return 0


# ------------------------------------------------------------------ commands
def cmd_info(conn, req, logic):
    import project_info, training_settings, opponent_squad
    buffed = (BUNDLE / 'legend_cards_buffed.json').is_file()
    power = conn.execute("SELECT value FROM meta WHERE key='efootxi-power-v2'").fetchone()
    mf = conn.execute("SELECT value FROM meta WHERE key='efootxi-match-form'").fetchone()
    match_form = mf[0] if mf and mf[0] else 'RANDOM'
    return dict(version=getattr(project_info, 'VERSION', '?'), repair_build=REPAIR_BUILD, buffed=buffed,
                power=json.loads(power[0]) if power else None, training_mode=training_settings.get(conn),
                match_form=match_form, ai_attribute_bonus=0,
                ai_attribute_bonus_options=[0],
                players=sum(special_only.allowed(r[0]) for r in conn.execute('SELECT id FROM gameplayers')),
                coaches=conn.execute('SELECT count(*) FROM coaches').fetchone()[0],
                cards=conn.execute('SELECT count(*) FROM managed_cards').fetchone()[0],
                coin=_meta_int(conn, 'coin'), gp=_meta_int(conn, 'gp'))


def cmd_install_check(conn, req, logic):
    """Report live module paths and native adapter state; never change a save."""
    import hashlib, sys
    import player_parameters, efootxi_form_ios, efootxi_ios
    paths = {}
    for name, module in ((__name__, sys.modules.get(__name__)),
                         ('player_parameters', player_parameters),
                         ('efootxi_form_ios', efootxi_form_ios), ('efootxi_ios', efootxi_ios)):
        path = getattr(module, '__file__', None)
        if path:
            source = Path(path)
            paths[name] = dict(path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    try:
        efootxi_form_ios.native()
        native_form = dict(available=True)
    except Exception as exc:
        native_form = dict(available=False, error=str(exc))
    counts = dict(style=0, boosters=0)
    for (raw,) in conn.execute('SELECT json FROM gameplayers'):
        player = json.loads(raw)
        counts['style'] += int('_efootxi_style' in player)
        counts['boosters'] += int('_efootxi_boosters' in player)
    row = conn.execute('SELECT value FROM meta WHERE key=?', (efootxi_form_ios.META_KEY,)).fetchone()
    counts['forms'] = len(json.loads(row[0])) if row else 0
    native_files = None
    root = getattr(efootxi_ios, '_data_root', None)
    if root is not None:
        manifest = json.loads((BUNDLE / 'livedata/native-manifest.json').read_text(encoding='utf-8'))
        expected = next((r['sha256'] for r in manifest if r['name'] == 'dt870_mobile_ios.cpk'), None)
        native_files = {}
        for folder in ('livedata', 'cpk', 'Download'):
            file = Path(root) / folder / 'dt870_mobile_ios.cpk'
            actual = None
            if file.is_file():
                with file.open('rb') as stream:
                    actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            native_files[folder] = dict(path=str(file), matches_bundle=bool(expected and actual == expected))
    result = dict(repair_build=REPAIR_BUILD, modules=paths,
                  html_sha256=hashlib.sha256((BUNDLE / 'panel/index.html').read_bytes()).hexdigest(),
                  booster_options=len(_booster_options()), native_form=native_form,
                  native_booster_files=native_files, saved_overrides=counts,
                  note='Kiểm tra file/code đang nạp; không xác nhận hiệu lực trong trận đấu.')
    session = getattr(efootxi_ios, '_session', None)
    if session:
        efootxi_ios.write_json(Path(session) / 'repair-install-check.json', result)
    return result


def _x20_recent(conn, labels, cards, roles, limit=6):
    seen, out = set(), []
    try:
        rows = conn.execute("SELECT detail FROM events WHERE kind='efootxi_panel_edit' ORDER BY id DESC LIMIT 200")
        for (detail,) in rows:
            try:
                gid = (json.loads(detail or '{}') or {}).get('player') or {}
                key = (int(gid['id']), int(gid['serial']))
            except Exception:
                continue
            if key in seen or not special_only.allowed(key[0]):
                continue
            seen.add(key)
            row = conn.execute('SELECT json FROM gameplayers WHERE id=? AND serial=?', key).fetchone()
            if row:
                out.append(_summary(conn, json.loads(row[0]), labels, cards, roles))
            if len(out) >= limit:
                break
    except Exception:
        return []
    return out


def cmd_squad_players(conn, req, logic):
    """Read only exact saved game-plan references; never match by player name."""
    import club_store as store
    plans = store.squads(conn)
    by_id = {int(p['squad_id']): p for p in plans}
    main_id = store.main_squad_id(conn)
    selected_id = _int(req['squad_id'], 'Đội hình', 1) if req.get('squad_id') is not None else main_id
    if selected_id not in by_id:
        if req.get('squad_id') is not None:
            raise ValueError('Đội hình này không còn trong danh sách; hãy tải lại.')
        selected_id = int(plans[0]['squad_id']) if plans else None
    options = [dict(id=str(p['squad_id']), name=p.get('name') or 'Đội hình %s' % p['squad_id'],
                    is_main=int(p['squad_id']) == main_id) for p in plans]
    if selected_id is None:
        return dict(squad=None, squads=options, players=[], missing=0)
    selected = by_id[selected_id]
    sd = selected.get('squad_data') or {}
    refs = sd.get('player_list') or []
    if not isinstance(refs, list):
        raise ValueError('Danh sách cầu thủ đội hình không hợp lệ.')
    labels, _ = _names()
    seen, players, missing = set(), [], 0
    for index, ref in enumerate(refs[:23]):
        gid = ref.get('gameplayer_id') if isinstance(ref, dict) else None
        if not isinstance(gid, dict):
            missing += 1
            continue
        # Empty placeholders remain empty; never substitute another Messi.
        if gid.get('id') in (0, '0', None) and gid.get('serial') in (0, '0', None):
            continue
        try:
            pid = _int(gid.get('id'), 'ID cầu thủ', 1)
            serial = _int(gid.get('serial'), 'Bản sao cầu thủ', 0)
        except ValueError:
            missing += 1
            continue
        if (pid, serial) in seen:
            continue
        seen.add((pid, serial))
        player = store.player_by_key(conn, pid, serial)
        if player is None:
            missing += 1
            continue
        row = _summary(conn, player, labels)
        # Decimal strings keep 64-bit identities exact through the WKWebView.
        row.update(id=str(pid), serial=str(serial), slot=index+1,
                   group='starting' if index < 11 else 'bench',
                   uniform_number=ref.get('uniform_number'))
        players.append(row)
    return dict(squad=dict(id=str(selected_id),name=selected.get('name') or 'Đội hình %s' % selected_id,
                           is_main=selected_id == main_id),
                squads=options, players=players, missing=missing)


def cmd_ai_attribute_bonus(conn, req, logic):
    raise ValueError("Tăng AI cũ đã được bỏ; bản này dùng AI của x35.")


def cmd_ai_attribute_increase(conn, req, logic):
    return cmd_ai_attribute_bonus(conn, req, logic)


def cmd_my_players(conn, req, logic):
    labels, cards = _names()
    roles = _x20_squad_roles(conn)
    query = str(req.get('query') or '').strip().casefold()[:60]
    sort = str(req.get('sort') or 'squad')
    only = str(req.get('only') or '')
    offset = max(0, int(req.get('offset') or 0))
    rows = []
    for pid, serial, raw in conn.execute('SELECT id,serial,json FROM gameplayers ORDER BY id,serial'):
        if not special_only.allowed(pid):continue
        if only == 'squad' and (int(pid), int(serial)) not in roles:
            continue
        name = _card_name(conn, pid, labels)
        if query and query not in name.casefold() and query not in str(pid):
            continue
        rows.append(_summary(conn, json.loads(raw), labels, cards, roles))
    order = {'main': 0, 'sub': 1}
    if sort == 'new':
        rows.sort(key=lambda p: (-(p.get('acquired') or 0), -(p.get('overall') or 0)))
    elif sort == 'ovr':
        rows.sort(key=lambda p: (-(p.get('overall') or 0), p['name']))
    elif sort == 'name':
        rows.sort(key=lambda p: (p['name'].casefold(), -(p.get('overall') or 0)))
    else:
        rows.sort(key=lambda p: (order.get(p.get('role'), 2), p.get('slot') if p.get('slot') is not None else 999,
                                 -(p.get('acquired') or 0)))
    page = rows[offset:offset + 40]
    out = dict(players=page, next_offset=offset + len(page), more=offset + len(page) < len(rows), total=len(rows))
    if offset == 0 and not query:
        out['recent'] = _x20_recent(conn, labels, cards, roles)
    return out


def cmd_player(conn, req, logic):
    player = _player(conn, req); labels, _ = _names()
    import club_store as store
    params = store.wire_player(player).get('parameters') or []
    style = params[61:63] if len(params) == 147 else [0, 0]
    style_warning = ''
    try:
        style = _style_pair(style)
    except ValueError as exc:
        # Show legacy conflicting IDs so opening the editor cannot erase them.
        style_warning = str(exc)
    init_bst = player.get('initial_booster_id_list') or []
    b1 = params[144] if len(params) == 147 and type(params[144]) is int else (init_bst[0] if len(init_bst) > 0 else 0)
    b2 = params[145] if len(params) == 147 and type(params[145]) is int else (init_bst[1] if len(init_bst) > 1 else 0)
    b3 = params[146] if len(params) == 147 and type(params[146]) is int else (init_bst[2] if len(init_bst) > 2 else 0)
    import efootxi_form_ios as live_form
    form_letter = live_form.current_form(conn, player['gameplayer_id']['id'])
    form_num = live_form.FORM_RANK.get(form_letter)
    return dict(player=_summary(conn, player, labels, None, _x20_squad_roles(conn)),
                stats=[dict(index=i, label=l, value=params[i]) for i, l in STATS if i < len(params) and type(params[i]) is int],
                gk=bool(params and params[0] == 0), style=list(style), style_attributes=STYLE_ATTRIBUTES, style_rules=STYLE_RULES,
                style_warning=style_warning, attack_styles=ATTACK_STYLES,
                defensive_styles=DEFENSIVE_STYLES, boosters=[b1, b2, b3], booster_options=_booster_options(),
                form=form_letter, form_num=form_num,
                skills=_skill_rows(player), default_skills=_default_skill_rows(player),
                default_skills_max=INNATE_MAX, learned_skill_count=len(_skill_state(player)[3]),
                original_default_skills=player.get('_efx_original_default_skills_v1', sorted(_skill_state(player)[0])),
                extra_max=_capacity(player), skill_slots_max=SLOTS_MAX,
                archived_skill_count=len(player.get('_efx_saved_skill_overflow_v1') or []),
                level_cap_max=max(LEVEL_CAP_MAX, int((player.get('level_info') or {}).get('level_limit') or 1),
                                  int((player.get('level_info') or {}).get('level') or 1)),
                stat_range=[STAT_MIN, STAT_MAX])


def cmd_save_player(conn, req, logic):
    import player_skills, player_training
    _guard(logic)
    player = _player(conn, req); before = copy.deepcopy(player)
    params = list(player.get('parameters') or [])
    if len(params) != 147:
        raise ValueError('Thẻ này có cấu trúc chỉ số lạ, không chỉnh được.')
    changes = {}
    form_choice = None
    # abilities: absolute targets, applied as a difference so trained points stay
    for key, value in (req.get('stats') or {}).items():
        i = _int(key, 'chỉ số'); v = _int(value, 'giá trị chỉ số', STAT_MIN, STAT_MAX)
        if i not in STAT_INDEX: raise ValueError('chỉ số %d không chỉnh được' % i)
        d = v - params[i]
        if d:
            params[i] = v
            base = player.get('_careerplan_base_parameters')
            if isinstance(base, list) and len(base) == 147 and type(base[i]) is int:
                base[i] = max(0, min(127, base[i] + d))
            changes[i] = d
    # Explicit default-list edits are per copy; never alter catalogue definitions.
    default_changed = False
    previous_extras = []
    if 'default_skills' in req:
        default_changed, previous_extras = set_default_skills(player, params, req['default_skills'])
        if default_changed:
            changes['default_skills'] = list(player['_efx_default_skills_v1'])
    # extra skills: innate flags up to INNATE_MAX card skills, then the native training slots
    if 'extra_skills' in req or default_changed:
        wanted = [_int(x, 'skill') for x in (req.get('extra_skills') or [])] if 'extra_skills' in req else previous_extras
        extra, slot_skills = place_skills(player, params, wanted)
        changes['extra_skills'] = extra + slot_skills
    if default_changed:
        base = player.get('_careerplan_base_parameters')
        if isinstance(base, list) and len(base) == 147:
            for index in player_skills.PARAMETER_BY_SKILL.values():
                base[index] = params[index]
    # playing style (owned_parameters applies the override after the card facts)
    if 'style' in req:
        a, b = _style_pair(req.get('style'))
        player['_efootxi_style'] = [a, b]; player['play_style'] = [a, b]; params[61], params[62] = a, b
        base = player.get('_careerplan_base_parameters')
        if isinstance(base, list) and len(base) == 147:
            base[61], base[62] = a, b
        changes['style'] = [a, b]
    # boosters (slot 1, slot 2 & slot 3)
    if 'boosters' in req:
        bst = req.get('boosters')
        if isinstance(bst, list) and len(bst) >= 2:
            b1 = _int(bst[0], 'booster 1', 0, 1023)
            b2 = _int(bst[1], 'booster 2', 0, 1023)
            b3 = _int(bst[2], 'booster 3', 0, 1023) if len(bst) >= 3 else (params[146] if len(params) == 147 and type(params[146]) is int else 0)
            if (params[144:147] != [b1, b2, b3]
                    or list(player.get('initial_booster_id_list') or [])[:3] != [b1, b2, b3]
                    or player.get('_efootxi_boosters') != [b1, b2, b3]):
                params[144] = b1
                params[145] = b2
                params[146] = b3
                init_bst = list(player.get('initial_booster_id_list') or [0, 0, 0])
                while len(init_bst) < 3: init_bst.append(0)
                init_bst[0] = b1
                init_bst[1] = b2
                init_bst[2] = b3
                player['initial_booster_id_list'] = init_bst
                player['_efootxi_boosters'] = [b1, b2, b3]
                changes['boosters'] = [b1, b2, b3]
    # Live Update A-E is independent of the owned parameter array.
    if req.get('form') is not None:
        import efootxi_form_ios as live_form
        value = req['form']
        if not isinstance(value, str) or value.strip().upper() not in live_form.FORM_RANK:
            raise ValueError('Phong độ phải là A, B, C, D hoặc E')
        form_choice = value.strip().upper()
        player.pop('_efootxi_form', None)  # obsolete parameter-49 override
        changes['form'] = form_choice
    player['parameters'] = params
    # level cap
    if 'level_limit' in req:
        li = player.setdefault('level_info', {})
        level = int(li.get('level') or 1)
        existing_cap = int(li.get('level_limit') or level)
        cap = _int(req.get('level_limit'), 'giới hạn level', max(1, level),
                   max(LEVEL_CAP_MAX, existing_cap, level))
        if cap != li.get('level_limit'):
            li['level_limit'] = cap
            player.pop('_level_training_curve', None)
            player['level_info'] = player_training.level_info_view(player)
            changes['level_limit'] = cap
    r = _rating(params)
    if r is not None and '_overall' in player:
        player['_overall'] = r
    verified = {}
    def persist():
        import club_store as store
        if player != before:
            _save(conn, player)
        # Validate the exact (card ID, serial) through the real game projection
        # while the transaction can still roll back. A toast is not a readback.
        saved_player = _player(conn, req)
        wire_params = store.wire_player(saved_player).get('parameters') or []
        for index in changes:
            if type(index) is int and (index >= len(wire_params) or wire_params[index] != params[index]):
                raise RuntimeError('Chỉ số lưu chưa khớp dữ liệu trả về game: %s' % index)
        if 'default_skills' in changes:
            from player_parameters import owned_parameters
            expected = set(changes['default_skills']) | set(player.get('_efootxi_extra_skills') or [])
            learned = set(player_skills.learned_skill_ids(saved_player)) - {player_skills.EMPTY_SKILL_ID}
            if (player_skills.innate_skill_ids(owned_parameters(saved_player)) != expected
                    or player_skills.innate_skill_ids(wire_params) != expected | learned):
                raise RuntimeError('Kỹ năng mặc định chưa khớp dữ liệu trả về game.')
        if 'style' in changes and wire_params[61:63] != changes['style']:
            raise RuntimeError('Style lưu chưa khớp dữ liệu trả về game.')
        if 'boosters' in changes and wire_params[144:147] != changes['boosters']:
            raise RuntimeError('Booster lưu chưa khớp dữ liệu trả về game.')
        verified.update(stats={str(i): wire_params[i] for i in changes if type(i) is int},
                        style=wire_params[61:63], boosters=wire_params[144:147])
        store.log_event(conn, 'efootxi_panel_edit', {'player': player['gameplayer_id'], 'changes': changes})
    if form_choice is not None:
        with live_form.edit(conn, player['gameplayer_id']['id'], form_choice):
            persist()
    else:
        with conn:
            persist()
    try:
        import efootxi_ios
        efootxi_ios.event('python.jsonl', event='efx_save_verified',
                          card_id=player['gameplayer_id']['id'], serial=player['gameplayer_id']['serial'],
                          changed_stats=verified['stats'], style=verified['style'],
                          boosters=verified['boosters'], saved=player != before)
    except Exception:
        pass
    return dict(saved=True, changes=changes, verified_stats=verified['stats'],
                message='Đã lưu và kiểm tra dữ liệu trả về game.')


def cmd_search_cards(conn, req, logic):
    labels, _ = _names()
    query = str(req.get('query') or '').strip().casefold()[:60]
    kind = str(req.get('kind') or '')
    if len(query) < 2 and not kind:
        raise ValueError('Nhập ít nhất 2 ký tự tên cầu thủ')
    out = []
    for cid, k, raw in conn.execute('SELECT card_id,card_type,payload FROM managed_cards'):
        k=special_only.category(cid)
        if k is None:continue
        if kind and k.replace(' ','').casefold() != kind.replace(' ','').casefold(): continue
        name = _card_name(conn, cid, labels)
        if query and query not in name.casefold() and query not in str(cid): continue
        p = json.loads(raw); params = p.get('parameters') or []
        pos = params[0] if params and type(params[0]) is int and 0 <= params[0] < 13 else None
        li = p.get('level_info') or {}
        out.append(dict(card_id=str(cid), name=name, kind=k, position=POSITIONS[pos] if pos is not None else '?',
                        overall=_rating(params), level_limit=li.get('level_limit', 1),
                        owned=conn.execute('SELECT count(*) FROM gameplayers WHERE id=?', (int(cid),)).fetchone()[0]))
        if len(out) >= 120: break
    out.sort(key=lambda x: -(x['overall'] or 0))
    return dict(cards=out, truncated=len(out) >= 120)


def cmd_grant_card(conn, req, logic):
    import club_store as store, managed_card_pool
    _guard(logic)
    cid = str(_int(req.get('card_id'), 'card id', 1))
    card = managed_card_pool.library_entry(conn, cid)
    if card is None: raise ValueError('Không có thẻ này trong danh sách thẻ')
    pid = int(cid)
    conn.execute('BEGIN IMMEDIATE')
    try:
        maximum = conn.execute('SELECT COALESCE(MAX(serial),0) FROM gameplayers WHERE id=?', (pid,)).fetchone()[0]
        next_row = conn.execute('SELECT next_serial FROM managed_serials WHERE card_id=?', (cid,)).fetchone()
        serial = (store.player_identity.allocate(conn) if store.player_identity.enabled(conn)
                  else max(maximum + 1, next_row[0] if next_row else 1, 1))
        conn.execute('INSERT INTO managed_serials VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET next_serial=excluded.next_serial', (cid, serial + 1))
        player = copy.deepcopy(card); player['gameplayer_id'] = {'id': pid, 'serial': serial}
        for field in ('games', 'goal', 'assist', 'red_card'): player[field] = 0
        player['acquisition_date'] = int(time.time()); player['is_lock'] = 'NO'
        if not store.add_player(conn, player, 'efootxi_panel_grant'):
            raise ValueError('Không thêm được thẻ (trùng serial), thử lại')
        got = store.player_by_key(conn, pid, player['gameplayer_id']['serial'])
        store.log_event(conn, 'efootxi_panel_grant', {'card_id': cid})
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, player=_summary(conn, got, _names()[0]),
                message='Đã thêm thẻ vào CLB. Vào myClub > Cầu thủ (hoặc thoát ra màn hình chính rồi vào lại) để thấy.')


def _coach_shop():
    for base in (BUNDLE, BUNDLE / 'bridge'):
        f = base / 'coach_shop.json'
        if f.is_file():
            return json.loads(f.read_text(encoding='utf-8'))['coaches']
    return []


def cmd_coaches(conn, req, logic):
    query = str(req.get('query') or '').strip().casefold()[:60]
    owned = {r[0] for r in conn.execute('SELECT coach_id FROM coaches')}
    out = []
    for c in _coach_shop():
        if query and query not in c['name'].casefold(): continue
        out.append(dict(c, owned=c['id'] in owned))
        if len(out) >= 150: break
    return dict(coaches=out, owned=len(owned))


TACTICS = ('possession', 'short_counter', 'long_counter', 'side_attack', 'long_ball', 'overload')


def cmd_buy_coach(conn, req, logic):
    _guard(logic)
    cid = _int(req.get('id'), 'HLV', 1)
    shop = {c['id']: c for c in _coach_shop()}
    if cid not in shop: raise ValueError('HLV không có trong danh sách')
    main = str(req.get('tactic') or 'possession')
    if main not in TACTICS: raise ValueError('lối chơi không hợp lệ')
    if conn.execute('SELECT 1 FROM coaches WHERE coach_id=?', (cid,)).fetchone():
        raise ValueError('Đã có HLV này trong CLB')
    serial = int(conn.execute('SELECT coalesce(max(serial),0) FROM coaches').fetchone()[0]) + 1
    payload = {'coach_id': {'id': cid, 'serial': serial}, 'sell_gp': 0, 'is_coach_texture_use': 'NO',
               'initial_base_team_id': int(shop[cid].get('team') or 0), 'age': 50,
               **{t: (88 if t == main else 72) for t in TACTICS},
               'compability': 'TRAINING_SKILL_NONE', 'team_style': 0, 'formation_data': '', 'is_lock': 'NO',
               'ability_id': [0, 0, 0, 0], 'type': 'NORMAL'}
    with conn:
        conn.execute('INSERT INTO coaches VALUES(?,?,?)', (cid, serial, json.dumps(payload, ensure_ascii=False)))
    return dict(saved=True, message='Đã thêm HLV %s. Vào myClub > Huấn luyện viên để chọn.' % shop[cid]['name'])


def _team_names():
    import club_store as store
    f = store.ROOT / 'outputs' / 'reference' / 'ziru-data' / 'team_names.json'
    try: return json.loads(f.read_text(encoding='utf-8'))
    except Exception: return {}


def cmd_kits(conn, req, logic):
    import club_store as store, team_kits
    query = str(req.get('query') or '').strip().casefold()[:60]
    names = _team_names(); cat = team_kits.catalog(); out = []
    for tid, info in names.items():
        name = info.get('name') or tid
        if query and query not in name.casefold() and query != tid: continue
        colors = {r.get('id'): r.get('shirt_rgb') for r in (cat.get(tid) or []) if isinstance(r, dict)}
        kits = [dict(id=k, slot=k % store.UNIFORM_STRIDE, rgb=colors.get(k)) for k in team_kits.uniform_ids(int(tid))]
        out.append(dict(team=int(tid), name=name, kits=kits))
        if len(out) >= 60: break
    current = store.equipped_uniforms(conn)
    return dict(teams=out, current=[dict(id=k, team=k // store.UNIFORM_STRIDE,
                                         name=(names.get(str(k // store.UNIFORM_STRIDE)) or {}).get('name'),
                                         slot=k % store.UNIFORM_STRIDE) for k in current])


def cmd_set_kits(conn, req, logic):
    import club_store as store
    _guard(logic)
    ids = [_int(i, 'áo') for i in (req.get('ids') or [])]
    if not 1 <= len(ids) <= 8 or any(i <= 0 for i in ids): raise ValueError('Chọn 1 đến 8 bộ áo')
    with conn:
        store.set_uniforms(conn, ids)
    return dict(saved=True, message='Đã đổi áo đấu của CLB. Áp dụng từ trận tiếp theo.')


def cmd_match_form(conn, req, logic):
    _guard(logic)
    form = str(req.get('form') or 'RANDOM').strip().upper()
    VALID_FORMS = {'RANDOM', 'EXCELLENT', 'GOOD', 'NORMAL', 'BAD', 'TERRIBLE', 'A', 'B', 'C', 'D', 'E'}
    if form not in VALID_FORMS:
        raise ValueError('Phong độ không hợp lệ')
    FORM_ALIASES = {'A': 'EXCELLENT', 'B': 'GOOD', 'C': 'NORMAL', 'D': 'BAD', 'E': 'TERRIBLE'}
    norm_form = FORM_ALIASES.get(form, form)
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('efootxi-match-form', ?)", (norm_form,))
    NAMES = {
        'RANDOM': 'Ngẫu nhiên',
        'EXCELLENT': 'Form A (Tuyệt vời)',
        'GOOD': 'Form B (Tốt)',
        'NORMAL': 'Form C (Bình thường)',
        'BAD': 'Form D (Kém)',
        'TERRIBLE': 'Form E (Rất tệ)',
    }
    return dict(saved=True, form=norm_form, message='Đã đổi phong độ vào trận: %s' % NAMES.get(norm_form, norm_form))



# ---------------------------------------------------------------- My League+ (Master League)
def _ml():
    import my_league as ML, my_league_plus as plus
    return ML, plus


def _ml_season(ML, conn):
    s = ML.state(conn)
    return s, (s['season'] if s else 0)


def _tx(conn):
    conn.execute('BEGIN IMMEDIATE')


def cmd_ml_info(conn, req, logic):
    ML, plus = _ml()
    labels = _names()[0]
    import season_honours
    with conn:
        st = ML.state(conn)
        season_honours.recover_history(conn, st)
        if st and st.get('completed'):
            season_honours.capture(conn, st, ML.ranking(st))
    result = plus.view(conn, st, ML.ranking, names=lambda pid: _card_name(conn, pid, labels))
    result['honours'] = season_honours.view(conn)
    return result


def cmd_ml_claim_title(conn, req, logic):
    _guard(logic)
    import season_honours
    with conn:
        if not conn.in_transaction:
            conn.execute('BEGIN IMMEDIATE')
        return season_honours.claim(conn, req.get('id'))


def cmd_ml_settings(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    with conn:
        cfg = plus.set_settings(conn, req.get('settings') or {})
        st = ML.state(conn)
        if st is not None and st.get('plus_realistic', True) != cfg['realistic_results']:
            st['plus_realistic'] = cfg['realistic_results']; ML.save(conn, st)
    return dict(settings=cfg, message='Đã lưu cài đặt. Cúp bật/tắt áp dụng từ mùa sau.')


def cmd_ml_market(conn, req, logic):
    ML, plus = _ml()
    res = cmd_search_cards(conn, req, logic)
    for c in res['cards']:
        c['age'] = plus.card_age(c['card_id'])
        c['ml_price'] = plus.value(c.get('overall'), c['age'])
        c['ml_wage'] = plus.wage(c['ml_price'])
    res['money'] = plus.career(conn)['money']
    return res


def _grant_payload(conn, card, cid, source):
    """Insert one owned copy of a card payload (own transaction); returns the stored player."""
    import club_store as store
    pid = int(cid)
    conn.execute('BEGIN IMMEDIATE')
    try:
        maximum = conn.execute('SELECT COALESCE(MAX(serial),0) FROM gameplayers WHERE id=?', (pid,)).fetchone()[0]
        next_row = conn.execute('SELECT next_serial FROM managed_serials WHERE card_id=?', (str(cid),)).fetchone()
        serial = (store.player_identity.allocate(conn) if store.player_identity.enabled(conn)
                  else max(maximum + 1, next_row[0] if next_row else 1, 1))
        conn.execute('INSERT INTO managed_serials VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET next_serial=excluded.next_serial', (str(cid), serial + 1))
        player = copy.deepcopy(card); player['gameplayer_id'] = {'id': pid, 'serial': serial}
        for field in ('games', 'goal', 'assist', 'red_card'): player[field] = 0
        player['acquisition_date'] = int(time.time()); player['is_lock'] = 'NO'
        if not store.add_player(conn, player, source):
            raise ValueError('Không thêm được thẻ (trùng serial), thử lại')
        got = store.player_by_key(conn, pid, player['gameplayer_id']['serial'])
        store.log_event(conn, source, {'card_id': str(cid)})
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return got


def _years(req):
    return _int(req.get('years', 3), 'số mùa hợp đồng', 1, 5)


def cmd_ml_buy(conn, req, logic):
    import club_store as store, managed_card_pool
    ML, plus = _ml()
    _guard(logic)
    cid = str(_int(req.get('card_id'), 'card id', 1)); years = _years(req)
    card = managed_card_pool.library_entry(conn, cid)
    if card is None: raise ValueError('Không có thẻ này')
    rating = _rating(card.get('parameters') or []); age = plus.card_age(cid)
    cost = plus.value(rating, age)
    if plus.career(conn)['money'] < cost:
        raise ValueError('Không đủ tiền (%s / %s). Thắng trận, về đích cao hoặc bán cầu thủ để có thêm tiền.' % (
            plus.money_text(plus.career(conn)['money']), plus.money_text(cost)))
    got = _grant_payload(conn, card, cid, 'my_league_transfer')
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        plus.book(c, season, 'Mua %s' % _card_name(conn, cid), -cost)
        plus.sign(c, int(cid), got['gameplayer_id']['serial'], season, _rating(got.get('parameters') or []), age, years)
        plus.save_career(conn, c)
        store.log_event(conn, 'my_league_transfer', {'card_id': cid, 'cost': cost, 'years': years})
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'],
                message='Đã mua (%s, hợp đồng %d mùa). Thêm cầu thủ vào đội hình My League trong game.' % (plus.money_text(cost), years))


def _owned_card(conn, req):
    player = _player(conn, req)
    if player.get('is_lock') == 'YES':
        raise ValueError('Cầu thủ đang bị khoá, mở khoá trong game trước.')
    return player


def cmd_ml_sell(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    player = _owned_card(conn, req); pid, serial = player['gameplayer_id']['id'], player['gameplayer_id']['serial']
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn); k = c['contracts'].get('%d:%d' % (pid, serial))
        age = plus.age_now(k, season) if k else plus.card_age(pid)
        fee = int(round(plus.value(_rating(player.get('parameters') or []), age) * .85, -4))
        name = _card_name(conn, pid)
        plus.release_in_tx(conn, [(pid, serial)])
        c['contracts'].pop('%d:%d' % (pid, serial), None)
        c['offers'] = [o for o in c['offers'] if (o['pid'], o['serial']) != (pid, serial)]
        plus.book(c, season, 'Bán %s' % name, fee)
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'], message='Đã bán %s (+%s).' % (name, plus.money_text(fee)))


def cmd_ml_offer(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    oid = str(req.get('offer') or ''); accept = bool(req.get('accept'))
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        offer = next((o for o in c['offers'] if o['id'] == oid), None)
        if offer is None: raise ValueError('Lời đề nghị đã hết hạn')
        c['offers'] = [o for o in c['offers'] if o['id'] != oid]
        msg = 'Đã từ chối.'
        if accept:
            import club_store as store
            player = store.player_by_key(conn, offer['pid'], offer['serial'])
            if not player: raise ValueError('Cầu thủ không còn trong CLB')
            if player.get('is_lock') == 'YES': raise ValueError('Cầu thủ đang bị khoá, mở khoá trong game trước.')
            name = _card_name(conn, offer['pid'])
            plus.release_in_tx(conn, [(offer['pid'], offer['serial'])])
            c['contracts'].pop('%d:%d' % (offer['pid'], offer['serial']), None)
            base = int(offer['pid']) & 0xFFFFFFF
            if plus.player_position(base) is not None:          # the buyer's roster gains the native player
                r = plus.roster(None, offer['team'])
                if base not in r:
                    c['world']['rosters'][str(offer['team'])] = r + [base]
            c['world']['moves'].append(dict(pid=int(offer['pid']), frm=s['team_id'] if s else 0, to=offer['team'],
                                            fee=offer['fee'], back=None, season=season, tag='offer'))
            plus.book(c, season, 'Bán %s cho %s' % (name, ziru_data_label(offer['team'])), offer['fee'])
            msg = 'Đã bán %s (+%s).' % (name, plus.money_text(offer['fee']))
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'], message=msg)


def ziru_data_label(team):
    import ziru_data
    return ziru_data.team_label(team)


def cmd_ml_renew(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    player = _player(conn, req); key = '%d:%d' % (player['gameplayer_id']['id'], player['gameplayer_id']['serial'])
    years = _years(req); s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        if key not in c['contracts']:
            plus.ensure_contracts(conn, c, season)
        if key not in c['contracts']: raise ValueError('Cầu thủ chưa có hợp đồng (chưa ở trong đội hình My League)')
        fee = plus.renew(c, key, season, years)
        if c['money'] < fee: raise ValueError('Không đủ tiền phí gia hạn (%s)' % plus.money_text(fee))
        plus.book(c, season, 'Gia hạn %s' % _card_name(conn, player['gameplayer_id']['id']), -fee)
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    k = c['contracts'][key]
    return dict(saved=True, money=c['money'], message='Đã gia hạn đến hết mùa %d, lương %s/mùa (phí %s).' % (
        k['until'], plus.money_text(k['wage']), plus.money_text(fee)))


def cmd_ml_sign(conn, req, logic):
    import managed_card_pool, opponent_squad
    ML, plus = _ml()
    _guard(logic)
    pid = _int(req.get('pid'), 'cầu thủ', 1)
    s, season = _ml_season(ML, conn)
    c = plus.career(conn)
    prospect = next((p for p in (c.get('academy') or {}).get('prospects') or [] if p['pid'] == pid), None)
    if prospect is None: raise ValueError('Cầu thủ trẻ này không còn trong học viện')
    if c['money'] < prospect['fee']: raise ValueError('Không đủ tiền (%s)' % plus.money_text(prospect['fee']))
    card = managed_card_pool.library_entry(conn, str(pid)) or opponent_squad._library_card(conn, pid)
    if card is None: raise ValueError('Không dựng được thẻ cho cầu thủ này')
    got = _grant_payload(conn, card, pid, 'my_league_academy')
    _tx(conn)
    try:
        c = plus.career(conn)
        plus.book(c, season, 'Học viện: ký %s' % _card_name(conn, pid), -prospect['fee'])
        plus.sign(c, pid, got['gameplayer_id']['serial'], season, prospect['rating'], prospect['age'], 3,
                  potential=prospect['potential'], academy=True)
        c['academy']['prospects'] = [p for p in c['academy']['prospects'] if p['pid'] != pid]
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'],
                message='Đã ký cầu thủ trẻ (tiềm năng %d). Cậu ấy tăng chỉ số mỗi mùa cho đến khi chạm tiềm năng.' % prospect['potential'])


def cmd_ml_native_reset(conn, req, logic):
    """26 Oct: clear the Master League save (backed up first) so the club can be chosen again."""
    _guard(logic)
    row = conn.execute('SELECT state_json,updated_at FROM ml_event_state WHERE id=1').fetchone()
    if row:
        conn.execute('CREATE TABLE IF NOT EXISTS efx_ml_state_backup(at REAL, state_json TEXT, updated_at)')
        conn.execute('INSERT INTO efx_ml_state_backup VALUES(?,?,?)', (time.time(), row[0], row[1]))
        conn.execute('DELETE FROM ml_event_state WHERE id=1')
        conn.commit()
    return dict(message='Đã đặt lại Master League (đã sao lưu). Vào Trận đấu → Master League để chọn CLB mới.')


def cmd_ml_native_info(conn, req, logic):
    import efootxi_master_league
    return efootxi_master_league.overview(logic)


_LAN_BUILD = None
_LAN_SQUAD = None


def _lan_snapshot(conn, squad_id=None):
    import club_store as store
    import efootxi_lan_ios as lan
    global _LAN_BUILD
    sid = int(squad_id or store.get_meta(conn, 'main_squad_id', '1'))
    row = conn.execute('SELECT json FROM squads WHERE squad_id=?', (sid,)).fetchone()
    if not row:
        raise ValueError('Không tìm thấy đội hình. Hãy chọn lại.')
    squad = json.loads(row[0])
    slots = (squad.get('squad_data') or {}).get('player_list') or []
    if not 11 <= len(slots) <= 32:
        raise ValueError('Đội hình LAN cần có từ 11 đến 32 vị trí.')
    labels, _ = _names()
    players = []
    for slot in slots:
        gid = slot.get('gameplayer_id') or {}
        pid, serial = int(gid.get('id') or 0), int(gid.get('serial') or 0)
        if not pid:
            continue
        player = store.player_by_key(conn, pid, serial)
        if player is None:
            raise ValueError('Đội hình có cầu thủ không còn trong CLB. Hãy xếp đội lại.')
        params = player.get('parameters') or []
        pos = params[0] if params else -1
        players.append(dict(name=_card_name(conn, pid, labels),
                            position=POSITIONS[pos] if type(pos) is int and 0 <= pos < len(POSITIONS) else '?',
                            wire=store.wire_player(player, 'list')))
    if _LAN_BUILD is None:
        _LAN_BUILD = lan.game_fingerprint(BUNDLE.parent / 'PESmobile', BUNDLE / 'livedata/native-manifest.json')
    return dict(protocol=1, build=_LAN_BUILD,
                team=(store.get_meta(conn, 'team_name', '') or squad.get('name') or 'EFX')[:80],
                squad=squad, players=players)


def cmd_lan(conn, req, logic):
    import club_store as store
    import efootxi_lan_ios as lan
    global _LAN_SQUAD
    action = req.get('action', 'status')
    if action not in ('status', 'host', 'join', 'leave'):
        raise ValueError('Lệnh phòng LAN không hợp lệ.')
    if action == 'leave':
        lan.ROOM.close()
        _LAN_SQUAD = None
    elif action in ('host', 'join'):
        if getattr(logic, 'session_match_running', False):
            raise ValueError('Hãy thoát trận hiện tại trước khi tạo hoặc vào phòng.')
        sid = int(req.get('squad_id') or store.get_meta(conn, 'main_squad_id', '1'))
        local = _lan_snapshot(conn, sid)
        lan.snapshot(local)
        if action == 'host':
            ips = lan.wifi_addresses()
            if not ips:
                raise ValueError('Chưa lấy được IP Wi-Fi. Hãy kết nối Wi-Fi rồi tạo phòng lại.')
            lan.ROOM.host(local, ips[0])
        else:
            lan.ROOM.join(local, req.get('address', ''))
        _LAN_SQUAD = sid
    elif lan.ROOM.server or lan.ROOM.remote:
        if lan.ROOM.server and lan.ROOM.server.server_address[0] not in lan.wifi_addresses():
            lan.ROOM.close()
            _LAN_SQUAD = None
            raise ValueError('IP Wi-Fi đã thay đổi. Hãy tạo phòng lại và gửi địa chỉ mới.')
        lan.ROOM.refresh(_lan_snapshot(conn, _LAN_SQUAD))
    out = lan.ROOM.view()
    out['squad_id'] = _LAN_SQUAD or int(store.get_meta(conn, 'main_squad_id', '1'))
    out['squads'] = [dict(id=s['squad_id'], name=s.get('name') or str(s['squad_id']))
                     for s in store.squads(conn)]
    return out


# ---------------------------------------------------------------- eFootbase (29 Oct 2026)
# Nhận mod từ app eFootbase Editor ngay trên iPhone: đổi tên/bật/tắt gói, đổi danh
# sách thẻ trong gói, tạo gói mới, tặng thẻ vào CLB. Mỗi lần áp dụng lưu một bản
# sao trước khi sửa để hoàn tác được (ebase_undo).
EBASE_FORMAT = 'efootbase-mod-v1'
EBASE_NEW_MIN, EBASE_NEW_MAX = 95000, 95999
EBASE_MAX_GRANTS = 60


def _ebase_docs():
    import os
    home = os.environ.get('HOME') or ''
    docs = Path(home) / 'Documents' if home else None
    if docs is None or not docs.is_dir():
        try:
            import efootxi_ios
            root = getattr(efootxi_ios, '_data_root', None)
            docs = Path(root).parent if root else None
        except Exception:
            docs = None
    if docs is None:
        raise ValueError('Không tìm thấy thư mục Documents của game')
    folder = docs / 'eFootbase'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _ebase_decode(req):
    mod = req.get('mod')
    text = req.get('code')
    if text is None and req.get('file'):
        name = str(req['file'])
        if '/' in name or '\\' in name or name.startswith('.'):
            raise ValueError('Tên file không hợp lệ')
        text = (_ebase_docs() / name).read_text(encoding='utf-8')
    if text is not None:
        import base64, re, zlib
        text = str(text).strip()
        if text.startswith(('EFB1:', 'EFB0:')):
            body = re.sub(r'\s+', '', text[5:])
            raw = base64.b64decode(body + '=' * (-len(body) % 4))
            text = (zlib.decompress(raw) if text.startswith('EFB1:') else raw).decode('utf-8')
        mod = json.loads(text)
    if not isinstance(mod, dict) or mod.get('format') != EBASE_FORMAT:
        raise ValueError('Đây không phải file mod của eFootbase (%s)' % EBASE_FORMAT)
    return mod


def _ebase_snapshot(conn, ids):
    snap = []
    for aid in ids:
        agent = conn.execute('SELECT json FROM agents WHERE agent_id=?', (aid,)).fetchone()
        managed = conn.execute('SELECT name,enabled,replacement,mode FROM managed_agents WHERE agent_id=?', (aid,)).fetchone()
        members = conn.execute('SELECT card_id,weight FROM managed_members WHERE agent_id=?', (aid,)).fetchall()
        snap.append(dict(agent_id=aid, agent=agent[0] if agent else None, managed=list(managed) if managed else None,
                         members=[list(m) for m in members],
                         consumed=[r[0] for r in conn.execute('SELECT card_id FROM managed_consumed WHERE agent_id=?', (aid,))]))
    return snap


def _ebase_restore(conn, snap):
    for s in snap:
        aid = s['agent_id']
        conn.execute('DELETE FROM managed_members WHERE agent_id=?', (aid,))
        if s['managed'] is None:
            conn.execute('DELETE FROM managed_agents WHERE agent_id=?', (aid,))
        else:
            conn.execute('INSERT OR REPLACE INTO managed_agents VALUES(?,?,?,?,?)', (aid, *s['managed']))
        if s['agent'] is None:
            conn.execute('DELETE FROM agents WHERE agent_id=?', (aid,))
        else:
            conn.execute('INSERT OR REPLACE INTO agents VALUES(?,?)', (aid, s['agent']))
        conn.executemany('INSERT OR REPLACE INTO managed_members VALUES(?,?,?)', [(aid, c, w) for c, w in s['members']])
        if 'consumed' in s:
            conn.execute('DELETE FROM managed_consumed WHERE agent_id=?', (aid,))
            conn.executemany('INSERT INTO managed_consumed VALUES(?,?)', [(aid, cid) for cid in s['consumed']])


def _ebase_title(value, fallback):
    title = ' '.join(str(value or '').split())[:72]
    return title or fallback


def cmd_ebase_info(conn, req, logic):
    packs = []
    for aid, name, enabled, mode in conn.execute('SELECT agent_id,name,enabled,mode FROM managed_agents ORDER BY agent_id'):
        row = conn.execute('SELECT json FROM agents WHERE agent_id=?', (aid,)).fetchone()
        title = name
        if row:
            try: title = json.loads(row[0]).get('title') or name
            except Exception: pass
        count = conn.execute('SELECT count(*) FROM managed_members WHERE agent_id=? AND weight>0', (aid,)).fetchone()[0]
        packs.append(dict(agent_id=aid, title=title, enabled=bool(enabled), members=count))
    try:
        files = sorted((p.name for p in _ebase_docs().glob('*.json') if not p.name.startswith('efootxi_catalog')), reverse=True)[:30]
    except Exception:
        files = []
    backups = conn.execute("SELECT count(*) FROM sqlite_master WHERE name='efootbase_backups'").fetchone()[0]
    last = conn.execute('SELECT id,created,note FROM efootbase_backups ORDER BY id DESC LIMIT 1').fetchone() if backups else None
    return dict(packs=packs, files=files, cards=conn.execute('SELECT count(*) FROM managed_cards').fetchone()[0],
                last_backup=dict(id=last[0], created=last[1], note=last[2]) if last else None)


def cmd_ebase_apply(conn, req, logic):
    _guard(logic)
    mod = _ebase_decode(req)
    packs = mod.get('packs') or []
    grants = [str(c) for c in (mod.get('grant') or [])]
    if not isinstance(packs, list) or not packs and not grants:
        raise ValueError('File mod không có thay đổi nào')
    if len(grants) > EBASE_MAX_GRANTS:
        raise ValueError('Mỗi lần chỉ tặng tối đa %d thẻ' % EBASE_MAX_GRANTS)
    library = {r[0] for r in conn.execute('SELECT card_id FROM managed_cards')}
    existing = {r[0] for r in conn.execute('SELECT agent_id FROM managed_agents')}
    report = dict(packs_changed=0, packs_created=0, cards_set=0, unknown_cards=[], granted=0, grant_errors=[])
    touched = []
    for pk in packs:
        aid = _int(pk.get('agent_id'), 'agent_id', 1)
        if aid not in existing and not EBASE_NEW_MIN <= aid <= EBASE_NEW_MAX:
            raise ValueError('Gói mới phải có id %d..%d (nhận %d)' % (EBASE_NEW_MIN, EBASE_NEW_MAX, aid))
        touched.append(aid)
    conn.execute('CREATE TABLE IF NOT EXISTS efootbase_backups(id INTEGER PRIMARY KEY AUTOINCREMENT, created INTEGER, note TEXT, snapshot TEXT)')
    conn.execute('BEGIN IMMEDIATE')
    try:
        if touched:
            conn.execute('INSERT INTO efootbase_backups(created,note,snapshot) VALUES(?,?,?)',
                         (int(time.time()), str(mod.get('name') or 'eFootbase mod')[:80],
                          json.dumps(_ebase_snapshot(conn, touched), ensure_ascii=False)))
        for pk in packs:
            aid = int(pk['agent_id'])
            if aid not in existing:
                base = int(pk.get('base_agent') or 91001)
                tpl = conn.execute('SELECT json FROM agents WHERE agent_id=?', (base,)).fetchone() or \
                    conn.execute('SELECT json FROM agents WHERE agent_id=91001').fetchone() or \
                    conn.execute('SELECT json FROM agents ORDER BY agent_id LIMIT 1').fetchone()
                agent = json.loads(tpl[0])
                agent.update(agent_id=aid, pickup_list=[], banner_a_pickup_list=[], banner_c_pickup_list=[],
                             pickup_cardtype_list=[], acquired_list=[], use_count=0)
                agent['title'] = _ebase_title(pk.get('title'), 'Gói eFootbase %d' % aid)
                conn.execute('INSERT OR REPLACE INTO agents VALUES(?,?)', (aid, json.dumps(agent, ensure_ascii=False)))
                conn.execute('INSERT OR REPLACE INTO managed_agents VALUES(?,?,?,?,?)',
                             (aid, agent['title'], 1 if pk.get('enabled', True) else 0, 1 if pk.get('replacement', True) else 0,
                              'LEAGUE_POSITION'))
                existing.add(aid); report['packs_created'] += 1
            row = conn.execute('SELECT json FROM agents WHERE agent_id=?', (aid,)).fetchone()
            if 'title' in pk and row:
                agent = json.loads(row[0]); agent['title'] = _ebase_title(pk['title'], agent.get('title') or str(aid))
                conn.execute('UPDATE agents SET json=? WHERE agent_id=?', (json.dumps(agent, ensure_ascii=False), aid))
                conn.execute('UPDATE managed_agents SET name=? WHERE agent_id=?', (agent['title'], aid))
            if 'enabled' in pk:
                conn.execute('UPDATE managed_agents SET enabled=? WHERE agent_id=?', (1 if pk['enabled'] else 0, aid))
            members = pk.get('members')
            if isinstance(members, list):
                keep = []
                for cid in dict.fromkeys(str(c) for c in members):
                    (keep if cid in library else report['unknown_cards']).append(cid)
                conn.execute('DELETE FROM managed_members WHERE agent_id=?', (aid,))
                conn.executemany('INSERT INTO managed_members VALUES(?,?,1)', [(aid, cid) for cid in keep])
                # a finite pack must not count cards that are no longer in it as drawn
                conn.execute('DELETE FROM managed_consumed WHERE agent_id=? AND card_id NOT IN '
                             '(SELECT card_id FROM managed_members WHERE agent_id=?)', (aid, aid))
                report['cards_set'] += len(keep)
            report['packs_changed'] += 1
        conn.commit()
    except Exception:
        conn.rollback(); raise
    for cid in grants:
        if cid not in library:
            report['grant_errors'].append('%s: không có trong danh sách thẻ' % cid); continue
        try:
            cmd_grant_card(conn, {'card_id': cid}, logic); report['granted'] += 1
        except Exception as exc:
            report['grant_errors'].append('%s: %s' % (cid, exc))
    report['unknown_cards'] = report['unknown_cards'][:40]
    parts = []
    if report['packs_changed']: parts.append('%d gói đã cập nhật' % report['packs_changed'])
    if report['packs_created']: parts.append('%d gói mới' % report['packs_created'])
    if report['granted']: parts.append('%d thẻ đã vào CLB' % report['granted'])
    report['message'] = (', '.join(parts) or 'Không có gì thay đổi') + \
        '. Thoát ra màn hình chính của game rồi vào lại Hợp đồng / myClub để thấy.'
    return report


def cmd_ebase_undo(conn, req, logic):
    _guard(logic)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootbase_backups'").fetchone():
        raise ValueError('Chưa có lần áp dụng nào để hoàn tác')
    row = conn.execute('SELECT id,note,snapshot FROM efootbase_backups ORDER BY id DESC LIMIT 1').fetchone()
    if not row:
        raise ValueError('Chưa có lần áp dụng nào để hoàn tác')
    conn.execute('BEGIN IMMEDIATE')
    try:
        _ebase_restore(conn, json.loads(row[2]))
        conn.execute('DELETE FROM efootbase_backups WHERE id=?', (row[0],))
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(message='Đã hoàn tác: %s. Thẻ đã tặng vào CLB vẫn giữ nguyên.' % row[1])


def cmd_ebase_catalog(conn, req, logic):
    """Ghi danh sách gói + thẻ hiện có trong máy ra Tệp > Efootxi > eFootbase để app eFootbase nhập."""
    labels = _names()[0]
    cards = {}
    for cid, kind, raw in conn.execute('SELECT card_id,card_type,payload FROM managed_cards'):
        p = json.loads(raw); params = p.get('parameters') or []
        pos = params[0] if params and type(params[0]) is int and 0 <= params[0] < 13 else None
        li = p.get('level_info') or {}
        cards[str(cid)] = [_card_name(conn, cid, labels), POSITIONS[pos] if pos is not None else '?',
                           int(p.get('_overall') or _rating(params) or 0), kind, int(li.get('level_limit') or 1)]
    packs = []
    for aid, name, enabled in conn.execute('SELECT agent_id,name,enabled FROM managed_agents ORDER BY agent_id'):
        row = conn.execute('SELECT json FROM agents WHERE agent_id=?', (aid,)).fetchone()
        title = name
        if row:
            try: title = json.loads(row[0]).get('title') or name
            except Exception: pass
        members = [r[0] for r in conn.execute('SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0', (aid,))]
        packs.append(dict(agent_id=aid, title=title, enabled=bool(enabled), members=members))
    doc = dict(format='efootbase-efootxi-catalog-v1', source='iPhone: file save của game',
               generated=time.strftime('%Y-%m-%d %H:%M'), packs=packs, cards=cards)
    target = _ebase_docs() / 'efootxi_catalog.json'
    target.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return dict(path='Tệp > Trên iPhone > eFootball > eFootbase > efootxi_catalog.json', cards=len(cards), packs=len(packs),
                message='Đã lưu danh sách %d thẻ, %d gói. Mở eFootbase > Cài đặt > Nhập dữ liệu từ game.' % (len(cards), len(packs)))


def _legacy(command):
    def run(conn, req, logic):
        import efootxi_panel
        return efootxi_panel.handle(conn, command, req, match_running=bool(getattr(logic, 'session_match_running', False)))
    return run


def cmd_v25(conn, req, logic):
    raise ValueError("Các tiện ích UCL/My League port cũ đã được bỏ.")

def cmd_ucl36(conn, req, logic):
    import ucl36
    return ucl36.panel(logic, req)


def cmd_ucl36_native_view(conn, req, logic):
    import ucl36_ui
    return ucl36_ui.model(logic, req)

def cmd_ucl36_native_claim(conn, req, logic):
    import ucl36_ui
    return ucl36_ui.claim(logic, req.get('instance'))

COMMANDS = {'ucl36_native_view': cmd_ucl36_native_view, 'ucl36_native_claim': cmd_ucl36_native_claim, 'ucl36': cmd_ucl36, 'v25': cmd_v25, 'squad_players': cmd_squad_players, 'ai_attribute_bonus': cmd_ai_attribute_bonus, 'ai_attribute_increase': cmd_ai_attribute_increase, 'install_check': cmd_install_check, 'lan': cmd_lan, 'ml_native_info': cmd_ml_native_info, 'ml_native_reset': cmd_ml_native_reset, 'info': cmd_info, 'my_players': cmd_my_players, 'player': cmd_player, 'save_player': cmd_save_player,
            'search_cards': cmd_search_cards, 'grant_card': cmd_grant_card, 'coaches': cmd_coaches,
            'buy_coach': cmd_buy_coach, 'kits': cmd_kits, 'set_kits': cmd_set_kits, 'match_form': cmd_match_form,
            'ml_claim_title': cmd_ml_claim_title, 'ml_info': cmd_ml_info, 'ml_settings': cmd_ml_settings, 'ml_market': cmd_ml_market, 'ml_buy': cmd_ml_buy, 'ml_sell': cmd_ml_sell, 'ml_offer': cmd_ml_offer, 'ml_renew': cmd_ml_renew, 'ml_sign': cmd_ml_sign, 'training_mode': _legacy('training_mode'),
            'reset_progression': _legacy('reset_progression'), 'diagnostics': _legacy('diagnostics'),
            'ebase_info': cmd_ebase_info, 'ebase_apply': cmd_ebase_apply, 'ebase_undo': cmd_ebase_undo, 'ebase_catalog': cmd_ebase_catalog}


def dispatch(command, request_json='{}'):
    try:
        handler = COMMANDS.get(str(command))
        if handler is None:
            raise ValueError('Lệnh không hỗ trợ: %s' % command)
        request = json.loads(str(request_json or '{}'))
        if not isinstance(request, dict):
            raise ValueError('Yêu cầu không hợp lệ')
        logic = _logic()
        return json.dumps(dict(ok=True, data=handler(logic.conn, request, logic)), ensure_ascii=False)
    except Exception as exc:
        try:
            import traceback, sys
            traceback.print_exc(file=sys.stderr)
        except Exception:
            pass
        return json.dumps(dict(ok=False, error=str(exc) or exc.__class__.__name__), ensure_ascii=False)

