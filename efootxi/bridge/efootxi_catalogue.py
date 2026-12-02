"""Restore the shipped league pools hidden by the weekly special-pool rollout.

Only the known 7000..7029 managed pools with real members are re-enabled.
Consumed cards, draw receipts, account state and retired weekly pools survive.
"""
import copy
import json
from pathlib import Path
import sqlite3

REVISION = 'ios-league-catalogue-v1'
LABELS = {7000: 'Arsenal - All Stars'}
for first, league in ((7001, 'Premier League'), (7006, 'La Liga'), (7010, 'Serie A'),
                      (7014, 'European Clubs'), (7018, 'France & Europe'),
                      (7022, 'World Cup Legends'), (7026, 'Global Clubs')):
    positions = ('FW', 'AMF / LMF / RMF', 'CMF / DMF', 'DF', 'GK') if first == 7001 else ('FW', 'MF', 'DF', 'GK')
    LABELS.update({first+i: league+' - '+position for i, position in enumerate(positions)})

LABELS.update({
    91000: 'Cầu thủ đặc biệt - Special Players',
    91001: 'Big Time - Siêu sao',
    91002: 'Show Time - Phần 1',
    91003: 'Show Time - Phần 2',
    91004: 'Show Time - Phần 3',
    91005: 'Epic - Phần 1',
    91006: 'Epic - Phần 2',
    91007: 'Epic - Phần 3',
    91008: 'Huyền thoại · V21 (114 thẻ)',
})


def restore(connection):
    """Single transaction; repeating this migration does not reset later choices."""
    if connection.execute('SELECT 1 FROM meta WHERE key=?', (REVISION,)).fetchone():
        return []
    rows = connection.execute('''SELECT a.agent_id FROM managed_agents a
        JOIN agents b ON b.agent_id=a.agent_id
        WHERE a.agent_id BETWEEN 7000 AND 7029 AND a.mode='LEAGUE_POSITION'
        AND EXISTS (SELECT 1 FROM managed_members m JOIN managed_cards c ON c.card_id=m.card_id
                    WHERE m.agent_id=a.agent_id AND m.weight>0)
        ORDER BY a.agent_id''').fetchall()
    ids = [r[0] for r in rows]
    if not ids:
        return []
    def meta(key, default):
        row = connection.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default
    active = meta('league_position_agent_ids', [])
    prices = meta('agent_price_list', [])
    # Reuse a real native purchase schema, never a fabricated captured reward.
    template = next((p for p in prices if p.get('agent_id') in active and p.get('price_list')), None)
    if template is None:
        raise ValueError('No valid agent price template for restored pools')
    with connection:
        for aid in ids:
            connection.execute('UPDATE managed_agents SET enabled=1 WHERE agent_id=?', (aid,))
            if aid not in active:
                active.append(aid)
            if not any(p.get('agent_id') == aid for p in prices):
                price = copy.deepcopy(template)
                price.update(agent_id=aid, discount_limit_count=0, discount_use_count=0)
                prices.append(price)
        for key, value in (('league_position_agent_ids', active), ('agent_price_list', prices), (REVISION, ids)):
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))
    return ids


def install(target):
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    # Open only an existing gateway database; never create an empty account.
    with sqlite3.connect(database.as_uri()+'?mode=rw', uri=True) as connection:
        if connection.execute('SELECT 1 FROM meta WHERE key=?', (REVISION,)).fetchone():
            return []
        backup = database.with_name('before-ios-league-catalogue.sqlite3')
        if not backup.exists():
            with sqlite3.connect(backup) as destination:
                connection.backup(destination)
        return restore(connection)


def active_count(target):
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database.as_uri()+'?mode=ro', uri=True) as connection:
        row = connection.execute("SELECT value FROM meta WHERE key='league_position_agent_ids'").fetchone()
        return len(json.loads(row[0])) if row else None


# Link-up IDs are the last two CoachBooster slots (native CoachLink rows 1..32).
# The special-coach catalogue shipped two coaches whose second link-up pointed at
# an unreleased CoachLink row, which the client renders as "Dummy". Values below
# match the CoachLink centre-piece/key-man roles of the real cards:
#   Conte 16-17:    Over-the-Top Pass C (7, Build Up -> Prolific Winger)
#                   1-2 Cut-in B        (12, Prolific Winger -> Fox in the Box)
#   Mourinho 11-12: Shadow Link A       (17, centre forward -> Classic No. 10)
#                   1-2 Cut-in C        (13, Prolific Winger -> Deep-lying Forward)
COACH_REVISION = 'ios-coach-linkup-v1'
COACH_LINKUPS = {
    17609097478250: ((7, 24), (7, 12)),
    17608560707469: ((17, 28), (17, 13)),
}


def fix_coach_linkups(target):
    """Idempotent: only rewrites the exact known-bad slots, keeps boosters/serials/locks."""
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database.as_uri()+'?mode=rw', uri=True) as connection:
        if connection.execute('SELECT 1 FROM meta WHERE key=?', (COACH_REVISION,)).fetchone():
            return []
        changed = []
        rows = connection.execute('SELECT coach_id, serial, json FROM coaches WHERE coach_id IN (%s)'
                                  % ','.join('?'*len(COACH_LINKUPS)), tuple(COACH_LINKUPS)).fetchall()
        pending = []
        for coach_id, serial, raw in rows:
            coach = json.loads(raw)
            abilities = coach.get('ability_id')
            bad, good = COACH_LINKUPS[coach_id]
            if isinstance(abilities, list) and len(abilities) == 4 and tuple(abilities[2:]) == bad:
                coach['ability_id'] = abilities[:2] + list(good)
                pending.append((json.dumps(coach, ensure_ascii=False, separators=(',', ':')), coach_id, serial))
                changed.append({'coach_id': coach_id, 'serial': serial, 'before': list(bad), 'after': list(good)})
        if pending:
            backup = database.with_name('before-ios-coach-linkup.sqlite3')
            if not backup.exists():
                with sqlite3.connect(backup) as destination:
                    connection.backup(destination)
        with connection:
            connection.executemany('UPDATE coaches SET json=? WHERE coach_id=? AND serial=?', pending)
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (COACH_REVISION, json.dumps(changed)))
        return changed


# The factory seed gifts every special card (~13.5k) into the main list, which
# makes CMD_LOGIN ~14 MB and the club lists slow. Members should draw instead.
# Untouched gifts are removed from the owned list (receipts stay, so they are
# never re-gifted); every removed card that no pack offers is published in new
# finite "Kho cầu thủ" packs so no card becomes unobtainable.
TRIM_REVISION = 'ios-trim-factory-gifts-v1'
GIFT_SOURCE = 'efootxi:reserve-gift:v1'
ARCHIVE_FIRST_ID = 92000
ARCHIVE_SIZE = 500
POSITION_GROUPS = (('GK', 'Thủ môn', (0,)), ('DF', 'Hậu vệ', (1, 2, 3)),
                   ('MF', 'Tiền vệ', (4, 5, 6, 7, 8)), ('FW', 'Tiền đạo', (9, 10, 11, 12)))
TYPE_GROUPS = (('featured', 'Featured', ('Featured',)), ('trending', 'Trending', ('Trending',)),
               ('special', 'Epic & Huyền thoại', ('Epic', 'Legendary', 'Highlight', 'BigTime', 'ShowTime')))


def _references(value, out):
    if isinstance(value, dict):
        ident = value.get('gameplayer_id')
        if isinstance(ident, dict) and 'id' in ident and 'serial' in ident:
            out.add((ident['id'], ident['serial']))
        for item in value.values():
            _references(item, out)
    elif isinstance(value, list):
        for item in value:
            _references(item, out)


def _untouched(player):
    return (not any(player.get(k, 0) for k in ('games', 'goal', 'assist', 'red_card'))
            and player.get('is_lock') != 'YES'
            and not any(v != 74 for v in player.get('additional_skill_id') or [])
            and not any(player.get('additional_position') or [])
            and not player.get('_efootxi_skill_revision')
            and not player.get('_training_auto_allocation'))


def trim_factory_gifts(target):
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database.as_uri() + '?mode=rw', uri=True) as connection:
        if connection.execute('SELECT 1 FROM meta WHERE key=?', (TRIM_REVISION,)).fetchone():
            return {'already_applied': True}
        # efootxi 1.5 (01 Nov): its own inventory policy already releases untouched factory gifts and
        # opens every catalogued card in the GP store; a second trim would clash with its pending cards.
        if connection.execute("SELECT 1 FROM meta WHERE key='efootxi_inventory_cleanup_v1'").fetchone():
            return {'skipped': 'efootxi-1.5-inventory-policy'}
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'gameplayers', 'managed_cards', 'managed_members', 'efootxi_special_pools', 'efootxi_reserve_gifts'} <= tables:
            return {'skipped': 'schema'}
        keep = set()
        for (raw,) in connection.execute('SELECT json FROM squads'):
            _references(json.loads(raw), keep)
        removable = []
        for pid, serial, raw in connection.execute('SELECT id,serial,json FROM gameplayers WHERE source=?', (GIFT_SOURCE,)):
            if (pid, serial) not in keep and _untouched(json.loads(raw)):
                removable.append((pid, serial))
        if not removable:
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (TRIM_REVISION, json.dumps({'removed': 0})))
            connection.commit()
            return {'removed': 0}
        backup = database.with_name('before-ios-trim-gifts.sqlite3')
        if not backup.exists():
            with sqlite3.connect(backup) as destination:
                connection.backup(destination)
        import special_pools
        offered = {r[0] for r in connection.execute('SELECT DISTINCT card_id FROM managed_members WHERE weight>0')}
        removed_cards = sorted({str(pid) for pid, _ in removable})
        groups = {}
        for cid in removed_cards:
            if cid in offered:
                continue
            row = connection.execute('SELECT card_type,payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
            if not row or row[0] in ('Standard', 'UNKNOWN'):
                continue
            payload = json.loads(row[1])
            position = (payload.get('parameters') or [12])[0]
            tkey = next((k for k, _, kinds in TYPE_GROUPS if row[0] in kinds), 'special')
            pkey = next((k for k, _, codes in POSITION_GROUPS if position in codes), 'FW')
            if tkey == 'special':
                pkey = 'ALL'  # under a hundred cards: one pack, not four tiny ones
            groups.setdefault((tkey, pkey), []).append((-(payload.get('_overall') or 0), cid, row[0]))
        pools, agent_id = [], ARCHIVE_FIRST_ID
        while connection.execute('SELECT 1 FROM agents WHERE agent_id=?', (agent_id,)).fetchone():
            agent_id += 100
        for tkey, tname, _ in TYPE_GROUPS:
            for pkey, pname, _ in (POSITION_GROUPS if tkey != 'special' else (('ALL', 'Tất cả vị trí', ()),)):
                cards = sorted(groups.get((tkey, pkey), []))
                parts = [cards[i:i + ARCHIVE_SIZE] for i in range(0, len(cards), ARCHIVE_SIZE)]
                for n, part in enumerate(parts, 1):
                    suffix = ' %d' % n if len(parts) > 1 else ''
                    pools.append({'pool_key': 'ios-archive-%s-%s-%02d' % (tkey, pkey.lower(), n), 'agent_id': agent_id,
                                  'title': 'Kho cầu thủ · %s · %s%s' % (tname, pname, suffix), 'category': 'ARCHIVE',
                                  'generation': 'ios-archive-v1', 'member_card_ids': [c for _, c, _ in part],
                                  'cover_card_ids': [c for _, c, _ in part[:3]],
                                  'member_categories': {c: k for _, c, k in part}})
                    agent_id += 1
        with connection:
            for pool in pools:
                special_pools._put_pool(connection, pool)
            def meta(key, default):
                row = connection.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
                return json.loads(row[0]) if row else default
            active, prices = meta('league_position_agent_ids', []), meta('agent_price_list', [])
            for pool in pools:
                if pool['agent_id'] not in active:
                    active.append(pool['agent_id'])
                prices.append({'agent_id': pool['agent_id'], 'discount_limit_count': 0, 'discount_use_count': 0,
                               'price_list': [{'multiple_count': count, 'price': {'can_use_coin': 'YES', 'can_use_gp': 'NO',
                                   'coin_price': coin, 'coin_price_base': coin, 'gp_price': 0, 'gp_price_base': 0}}
                                   for count, coin in ((1, 100), (10, 900))]})
            for pid, serial in removable:
                for table in ('gameplayers', 'warehouse', 'careerplan'):
                    if table in tables:
                        connection.execute('DELETE FROM %s WHERE id=? AND serial=?' % table, (pid, serial))
            report = {'removed': len(removable), 'kept_in_squads': len(keep), 'new_packs': len(pools),
                      'cards_in_new_packs': sum(len(p['member_card_ids']) for p in pools)}
            for key, value in (('league_position_agent_ids', active), ('agent_price_list', prices),
                               (TRIM_REVISION, report)):
                connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))
        return report


# Cards with no card art and no base-player photo in any iOS/Android data set
# (mostly fake-name unlicensed legends). They stay owned if already owned, but
# packs no longer offer them (weight 0 keeps the membership row reversible).
ARTLESS_REVISION = 'ios-hide-artless-cards-v2'   # x17: +6 cards; re-run is idempotent (weight>0 only)
ARTLESS_CARDS = (
    '88045755827099', '88045755829934', '88045755960808', '88045755960809', '88045755960810',
    '88045755960847', 
    '105592576279511', '105592576326312', '105636599735981', '105636599756769', '105648679323740', '105648679325457',
    '17593259920868', '17593796657382', '17593796657960', '17593796658038', '17593796658075', '17593796658077',
    '17593796658129', '17593796659501', '17593796661920', '17593796662070', '17593796663560', '17593796664224',
    '17593796664301', '17593796664596', '17593796693708', '17593796695746', '17593796791754', '17593796791755',
    '17593796791775', '17593796791779', '17593796791800', '17593796791801', '17593796791803', '17593796791817',
    '17593796791819', '17593796791820', '17593796791823', '17593796791827', '17593796791829', '17593796795111',
    '17593796795120', '17593796803742', '17593796803743', '17593796805177', '17593796805366', '53876069804536',
    '53876338230181', '53876338231746', '53876338233036', '53876338238982', '53876338339533', '70373844564769',
    '70379750033946', '87960930356657', '88045755829779', '88045755835027', '88045755859255', '90138210258002',
    '90138210259180', '90138210259184', '90138210259191', '90138210259211', '90138210263185', '90138210263302',
    '90138210263452', '90138210263497', '90138210263571', '90138210263973', '90138478693458', '90138478694636',
    '90138478694640', '90138478694647', '90138478694667', '90138478698641', '90138478698758', '90138478698908',
    '90138478698953', '90138478699027', '90138478699429', '90138747128914', '90138747130092', '90138747130096',
    '90138747130103', '90138747130123', '90138747134097', '90138747134214', '90138747134364', '90138747134409',
    '90138747134483', '90138747134885',
)


def hide_artless_cards(target):
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database.as_uri() + '?mode=rw', uri=True) as connection:
        if connection.execute('SELECT 1 FROM meta WHERE key=?', (ARTLESS_REVISION,)).fetchone():
            return {'already_applied': True}
        marks = ','.join('?' * len(ARTLESS_CARDS))
        with connection:
            hidden = connection.execute('UPDATE managed_members SET weight=0 WHERE weight>0 AND card_id IN (%s)' % marks,
                                        ARTLESS_CARDS).rowcount
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (ARTLESS_REVISION, json.dumps({'hidden': hidden})))
        return {'hidden': hidden}


LEGENDS_REVISION = 'efootxi-legends-v1'
LEGENDS_AGENT = 91008



# First V16 import (24 Oct) used V16's own ids, whose 3D face does not exist (default face in game).
# The game loads SK_<id & 0xFFFFFFF>_Face, so those cards moved to ids with a real face. Owned copies,
# their training records and squads follow the card; the pool keeps its draw state.
LEGEND_ID_MOVES = {88046312750111: 89136409140225, 89136418985302: 89136409140226, 89136418985303: 89136409140227,
                   89136418985304: 89136409140229, 89136418985305: 89136409140230, 89136418985306: 89136409123906,
                   89136418985307: 580542676376992, 89136418985308: 89136409091233,
                   # Neymar (24 Oct, 2nd move): the face variant comes from the id too,
                   # SK_<face><class byte>v<12-bit variation>_Face. 0x210_002_0009da0 -> SK_40352lg00v0002_Face,
                   # the white-haired PSG 19-20 head that V16's portrait shows (0x5111b... had no variant: black hair).
                   89136409124256: 580542676376992}


def _move_legend_ids(connection):
    """Rename moved legend ids everywhere in the club database. Idempotent; returns the moved ids."""
    moved = []
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for old, new in LEGEND_ID_MOVES.items():
        if not connection.execute('SELECT 1 FROM managed_cards WHERE card_id=?', (str(old),)).fetchone() and \
           not connection.execute('SELECT 1 FROM gameplayers WHERE id=?', (old,)).fetchone():
            continue
        os_, ns = str(old), str(new)
        with connection:
            if connection.execute('SELECT 1 FROM managed_cards WHERE card_id=?', (ns,)).fetchone():
                connection.execute('DELETE FROM managed_cards WHERE card_id=?', (os_,))
            for table in tables:
                cols = [(c[1], (c[2] or '').upper()) for c in connection.execute('PRAGMA table_info("%s")' % table)]
                for col, kind in cols:
                    q = '"%s"' % col
                    if 'INT' in kind or kind == '':
                        connection.execute('UPDATE OR IGNORE "%s" SET %s=? WHERE %s=?' % (table, q, q), (new, old))
                    if 'INT' not in kind:
                        connection.execute('UPDATE OR IGNORE "%s" SET %s=? WHERE %s=?' % (table, q, q), (ns, os_))
                        connection.execute('UPDATE "%s" SET %s=REPLACE(%s,?,?) WHERE typeof(%s)=\'text\' AND instr(%s,?)>0'
                                           % (table, q, q, q, q), (os_, ns, os_))
            connection.execute('DELETE FROM managed_members WHERE card_id=?', (os_,))
        moved.append(new)
    return moved



# ---------------------------------------------------------------- power balance v2 (25 Oct)
# One rule for every card (all types incl. Standard; AI squads, previews and the pool read managed_cards):
# the max-level rating is stretched from the original, FLOOR stays, the strongest original card (TOP_OLD,
# the best legend) becomes TOP_NEW. Owned copies receive the same per-stat difference (training stays).
# Originals are kept in efootxi_power_backup; efootxi_power_done lists the cards already stretched, so cards
# added later (V17 import, live updates) are stretched on the next start. Legend cards come stretched by the
# same rule in legend_cards_buffed.json (tools/legends/build_buffed.py) and are skipped here.
POWER_REVISION = 'efootxi-power-v2'
POWER_OLD_REVISIONS = ('efootxi-power-v1',)
POWER_STATS = [i for i in range(14, 41) if i not in (16, 29, 30, 31, 32, 33)]
POWER_GK = [16, 29, 30, 31, 32]
POWER_CAP = 120              # per-stat ceiling (wire values are 0..127)
POWER_GROWTH = 0.24          # rating gained per level of the level cap (measured on the legends: 34 levels -> +8)
POWER_FLOOR, POWER_TOP_OLD, POWER_TOP_NEW = 60, 101, 122


def power_final(old_final):
    """Max-level rating after the stretch (same rule for every card)."""
    if old_final <= POWER_FLOOR:
        return old_final
    k = (POWER_TOP_NEW - POWER_TOP_OLD) / (POWER_TOP_OLD - POWER_FLOOR)
    return min(POWER_TOP_NEW, int(round(old_final + (old_final - POWER_FLOOR) * k)))


def power_target(base, cap):
    grow = int(round(POWER_GROWTH * max(0, cap - 1)))
    old = base + grow
    return base + power_final(old) - old


def _power_raise(params, target, rating):
    idx = POWER_GK if params[0] == 0 else POWER_STATS
    def at(d):
        b = list(params)
        for i in idx:
            if type(b[i]) is int:
                b[i] = max(b[i], min(POWER_CAP, params[i] + (d if params[i] >= 60 else d // 2)))
        return b
    lo, hi = 0, 80
    if rating(at(hi)) < target:
        return at(hi)
    while lo < hi:
        mid = (lo + hi) // 2
        if rating(at(mid)) >= target: hi = mid
        else: lo = mid + 1
    return at(lo)


def power_card(payload, rating):
    """Stretched copy of a card definition, or None when nothing changes."""
    a = payload.get('parameters')
    if not isinstance(a, list) or len(a) != 147 or any(type(a[i]) is not int for i in POWER_STATS + POWER_GK):
        return None
    base = rating(a)
    cap = (payload.get('level_info') or {}).get('level_limit') or 1
    cap = cap if type(cap) is int else 1
    target = power_target(base, cap)
    if target <= base:
        return None
    b = _power_raise(a, target, rating)
    if b == a:
        return None
    p = dict(payload); p['parameters'] = b
    if '_overall' in p:
        p['_overall'] = rating(b)
    return p


def _owned_delta(connection, changes, sign, rating):
    owned = 0
    for pid, serial, raw in connection.execute('SELECT id,serial,json FROM gameplayers').fetchall():
        delta = changes.get(str(pid))
        if not delta:
            continue
        player = json.loads(raw)
        for key in ('parameters', '_careerplan_base_parameters'):
            v = player.get(key)
            if isinstance(v, list) and len(v) == 147:
                player[key] = [max(0, min(127, x + sign * d)) if d and type(x) is int else x for x, d in zip(v, delta)]
        if '_overall' in player and isinstance(player.get('parameters'), list):
            try: player['_overall'] = rating(player['parameters'])
            except Exception: pass
        connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                           (json.dumps(player, ensure_ascii=False), pid, serial)); owned += 1
    return owned


def balance_power(connection, skip=()):
    import native_overall
    rating = native_overall.rating
    old = [k for (k,) in connection.execute('SELECT key FROM meta').fetchall() if k in POWER_OLD_REVISIONS]
    reverted = _revert_power(connection, rating) if old else None
    legends = {str(i) for i in LEGEND_IDS} | {str(i) for i in skip}
    changes, counts = {}, {}
    with connection:
        connection.execute('CREATE TABLE IF NOT EXISTS efootxi_power_backup(card_id TEXT PRIMARY KEY, payload TEXT)')
        connection.execute('CREATE TABLE IF NOT EXISTS efootxi_power_done(card_id TEXT PRIMARY KEY)')
        done = {r[0] for r in connection.execute('SELECT card_id FROM efootxi_power_done')}
        for cid, kind in connection.execute('SELECT card_id,card_type FROM managed_cards').fetchall():
            cid = str(cid)
            if cid in legends or cid in done:
                continue
            raw = connection.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()[0]
            connection.execute('INSERT OR IGNORE INTO efootxi_power_done VALUES(?)', (cid,))
            try:
                p = power_card(json.loads(raw), rating)
            except Exception:
                p = None
            if p is None:
                continue
            connection.execute('INSERT OR IGNORE INTO efootxi_power_backup VALUES(?,?)', (cid, raw))
            connection.execute('UPDATE managed_cards SET payload=? WHERE card_id=?', (json.dumps(p, ensure_ascii=False), cid))
            a = json.loads(raw)['parameters']
            changes[cid] = [y - x if type(x) is int and type(y) is int else 0 for x, y in zip(a, p['parameters'])]
            counts[kind] = counts.get(kind, 0) + 1
        owned = _owned_delta(connection, changes, 1, rating) if changes else 0
        if changes or not connection.execute('SELECT 1 FROM meta WHERE key=?', (POWER_REVISION,)).fetchone():
            result = {'cards': len(changes), 'by_type': counts, 'owned_copies': owned, 'reverted_v1': reverted,
                      'rule': [POWER_FLOOR, POWER_TOP_OLD, POWER_TOP_NEW]}
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (POWER_REVISION, json.dumps(result)))
        connection.execute('DELETE FROM meta WHERE key=?', (POWER_RESTORED,))
    return {'new_cards': len(changes), 'owned_copies': owned, 'reverted_v1': reverted}


POWER_RESTORED = 'efootxi-power-restored-v1'


def _revert_power(connection, rating):
    """Put every stretched definition back to its backup; owned copies lose the same difference."""
    has_backup = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_power_backup'").fetchone()
    changes = {}
    with connection:
        if has_backup:
            for cid, raw in connection.execute('SELECT card_id,payload FROM efootxi_power_backup').fetchall():
                row = connection.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
                if not row:
                    continue
                orig, cur = json.loads(raw), json.loads(row[0])
                a, b = orig.get('parameters'), cur.get('parameters')
                if not (isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 147):
                    continue
                delta = [y - x if type(x) is int and type(y) is int else 0 for x, y in zip(a, b)]
                cur['parameters'] = list(a)
                if '_overall' in orig:
                    cur['_overall'] = orig['_overall']
                connection.execute('UPDATE managed_cards SET payload=? WHERE card_id=?',
                                   (json.dumps(cur, ensure_ascii=False), cid))
                if any(delta):
                    changes[str(cid)] = delta
        owned = _owned_delta(connection, changes, -1, rating) if changes else 0
        connection.execute('CREATE TABLE IF NOT EXISTS efootxi_power_done(card_id TEXT PRIMARY KEY)')
        connection.execute('DELETE FROM efootxi_power_done')
        for key in POWER_OLD_REVISIONS + (POWER_REVISION,):
            connection.execute('DELETE FROM meta WHERE key=?', (key,))
    return {'cards': len(changes), 'owned_copies': owned}


def restore_power(connection):
    if connection.execute('SELECT 1 FROM meta WHERE key=?', (POWER_RESTORED,)).fetchone():
        return {'already_restored': True}
    import native_overall
    result = _revert_power(connection, native_overall.rating)
    with connection:
        connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (POWER_RESTORED, json.dumps(result)))
    return result


# ---------------------------------------------------------------- 73efootball V17 cards (25 Oct)
# extra_cards_v17.json (bundle): card definitions V17 added over this build, only those whose card art exists
# in the iOS containers. Each card joins the same league pools as in V17 and the pool EXTRA_AGENT ("Thẻ mới V17").
# Incremental and idempotent; runs before the power balance so the new cards get the same stretch.
EXTRA_REVISION = 'efootxi-extra-v17'
EXTRA_AGENT = 91009
LABELS[EXTRA_AGENT] = 'Thẻ mới V17 - 73efootball'


def _install_extra_cards(connection, bundle, name='extra_cards_v17.json', EXTRA_AGENT=EXTRA_AGENT,
                         EXTRA_REVISION=EXTRA_REVISION):
    path = Path(bundle) / name
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding='utf-8'))
    cards = data['cards']
    have = {r[0] for r in connection.execute('SELECT card_id FROM managed_members WHERE agent_id=?', (EXTRA_AGENT,))}
    if {c['card_id'] for c in cards} <= have and \
            connection.execute('SELECT 1 FROM agents WHERE agent_id=?', (EXTRA_AGENT,)).fetchone():
        return {'already_applied': True, 'cards': len(have)}
    template = connection.execute('SELECT json FROM agents WHERE agent_id=?', (EXTRA_AGENT,)).fetchone() or \
        connection.execute('SELECT json FROM agents WHERE agent_id=91000').fetchone() or \
        connection.execute('SELECT json FROM agents ORDER BY agent_id LIMIT 1').fetchone()
    if template is None:
        return {'error': 'no agent template'}
    agents = {r[0] for r in connection.execute('SELECT agent_id FROM managed_agents')}
    def meta(key, default):
        row = connection.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default
    added, joined = [], 0
    with connection:
        for c in cards:
            cid = c['card_id']
            if not connection.execute('SELECT 1 FROM managed_cards WHERE card_id=?', (cid,)).fetchone():
                connection.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)',
                                   (cid, c['fingerprint'], json.dumps(c['payload'], ensure_ascii=False), c['card_type'],
                                    c.get('subtype'), json.dumps({'source': EXTRA_REVISION, 'v17': c.get('evidence')})))
                added.append(cid)
            for aid, weight in c.get('agents', []):
                if aid in agents:
                    joined += connection.execute('INSERT OR IGNORE INTO managed_members VALUES(?,?,?)',
                                                 (aid, cid, weight)).rowcount
        members = sorted(have | {c['card_id'] for c in cards}, key=int)
        agent = json.loads(template[0])
        counts = [0] * 5
        for cid in members:
            payload = json.loads(connection.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()[0])
            counts[min(4, max(0, int(payload.get('default_rarity', 4)) - 1))] += 1
        agent.update(agent_id=EXTRA_AGENT, title=LABELS[EXTRA_AGENT], player_list_total=len(members),
                     base_player_count=counts, remaining_player_count=list(counts),
                     pickup_list=[], banner_a_pickup_list=[], banner_c_pickup_list=[], pickup_cardtype_list=[],
                     can_reset='YES', expiration_date=2147483647, start_date=0)
        agent.setdefault('acquired_list', [])
        connection.execute('INSERT OR REPLACE INTO agents VALUES(?,?)', (EXTRA_AGENT, json.dumps(agent, ensure_ascii=False)))
        connection.execute('INSERT OR REPLACE INTO managed_agents VALUES(?,?,1,1,?)',
                           (EXTRA_AGENT, LABELS[EXTRA_AGENT], 'LEAGUE_POSITION'))
        connection.executemany('INSERT OR IGNORE INTO managed_members VALUES(?,?,1)', [(EXTRA_AGENT, cid) for cid in members])
        active = meta('league_position_agent_ids', [])
        if EXTRA_AGENT not in active:
            active.insert(2 if len(active) >= 2 else len(active), EXTRA_AGENT)
        prices = meta('agent_price_list', [])
        if not any(p.get('agent_id') == EXTRA_AGENT for p in prices):
            source = next((p for p in prices if p.get('price_list')), None)
            if source is not None:
                price = copy.deepcopy(source)
                price.update(agent_id=EXTRA_AGENT, discount_limit_count=0, discount_use_count=0)
                prices.append(price)
        result = {'added': len(added), 'league_memberships': joined, 'members': len(members)}
        for key, value in (('league_position_agent_ids', active), ('agent_price_list', prices), (EXTRA_REVISION, result)):
            connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))
    return result


# 73efootball V21 (02 Nov): Konami cards V21 added to its New player pool that this build lacks
# (EFHub 29 Oct new cards). Same incremental, idempotent mechanism and pool layout as the V17 cards.
EXTRA21_REVISION = 'efootxi-extra-v21'
EXTRA21_AGENT = 91010
LABELS[EXTRA21_AGENT] = 'Thẻ mới V21 - 73efootball'


def _install_extra_cards_v21(connection, bundle):
    return _install_extra_cards(connection, bundle, 'extra_cards_v21.json', EXTRA21_AGENT, EXTRA21_REVISION)


# x31 (03 Nov): Ziru 11.1.1 new cards (dt870 29 Oct; art in the IPA or pc9330). Cards this build already defines
# keep their own payload and only join this pool. Same incremental, idempotent mechanism as V17 / V21.
EXTRAZ_REVISION = 'efootxi-extra-ziru'
EXTRAZ_AGENT = 91011
LABELS[EXTRAZ_AGENT] = 'Thẻ mới Ziru 11.1.1'


def _install_extra_cards_ziru(connection, bundle):
    return _install_extra_cards(connection, bundle, 'extra_cards_ziru.json', EXTRAZ_AGENT, EXTRAZ_REVISION)


# x17 (02 Nov): the V17/V21 extra cards were reviewed here (147 parameters, art present on the phone), so they
# leave efootxi 1.5's acquisition quarantine; every other pending ID stays quarantined.
def _allow_reviewed_extras(bundle):
    import pending_cards
    if getattr(pending_cards.ids, '_efootxi_reviewed', False):
        return
    allowed = set()
    for name in ('extra_cards_v17.json', 'extra_cards_v21.json', 'extra_cards_ziru.json'):
        path = Path(bundle) / name
        if path.is_file():
            allowed |= {str(c['card_id']) for c in json.loads(path.read_text(encoding='utf-8'))['cards']}
    original = pending_cards.ids

    def ids(conn):
        return original(conn) - allowed
    ids._efootxi_reviewed = True
    ids.__wrapped__ = original
    pending_cards.ids = ids


def wrap_hidden_covers():
    """Pool covers stay the pool's own published cards, also after they are drawn. Only a cover with no art on
    the phone (ARTLESS_CARDS, shown as an empty "Kristian Prades" square) is replaced, by the best-rated other
    card of the same pool - a fixed choice, so the cover does not change while the pool empties."""
    import special_pools
    original = getattr(special_pools.representatives, '__wrapped__', special_pools.representatives)
    hidden = set(ARTLESS_CARDS)

    def representatives(conn, agent_id):
        chosen = original(conn, agent_id)
        if not chosen or not hidden.intersection(map(str, chosen)):
            return chosen
        keep = [c for c in chosen if str(c) not in hidden]
        rows = conn.execute("SELECT m.card_id,json_extract(c.payload,'$._overall') FROM managed_members m "
                            "JOIN managed_cards c ON c.card_id=m.card_id WHERE m.agent_id=? AND m.weight>0",
                            (agent_id,)).fetchall()
        ranked = [cid for cid, _ in sorted(rows, key=lambda r: (-(r[1] or 0), -int(r[0])))
                  if cid not in hidden and cid not in map(str, keep)]
        return (keep + ranked)[:len(chosen)] or chosen
    representatives.__wrapped__ = original
    special_pools.representatives = representatives


# x20 (02 Nov): Master League in the game. A new club starts with its 23-player official roster, and the native
# ML squad limit is also 23 -> every purchase was refused (ERR_INVALID_PARAM) until a player was sold; a new career
# also starts with 0 points while a player costs 100. The game's squad holds 40, so the limit becomes 40, and each
# career (new or already running) gets a one-time 1,000 starting points.
ML_SQUAD_MAX = 40
ML_START_POINTS = 1000


def _ml_start_points(conn):
    import efx_ml_event_v16 as v16
    state = v16.state(conn)
    if state.get('phase') != 'ACTIVE' or state.get('efx_start_points'):
        return None
    state['point'] = int(state.get('point') or 0) + ML_START_POINTS
    state['efx_start_points'] = ML_START_POINTS
    v16.save(conn, state)
    return state['point']


ML_EVENT_ID = 1030006


def _ml_entry_log(logic, req):
    """x20: Konami's SET_EVENT_ENTER reply carries the event's event_log. The iOS client keeps it and the
    pre-match check (TaskEvCompeMainMenuCheckBeforeMatch) needs entry_status ENTRY, otherwise "Next" after
    choosing the difficulty silently returns to the menu. Build it from the list reply of the same event."""
    lst = logic.handle('CMD_GET_EVENT_LIST_AND_LOG', dict(msgid='CMD_GET_EVENT_LIST_AND_LOG', rqid=req.get('rqid'),
                       event_id=[ML_EVENT_ID], data_category=['BOTH_VSUSER', 'BOTH_VSCOM']))
    log = None
    for row in (lst or {}).get('event_log_list') or []:
        if isinstance(row, dict) and row.get('event_id') == ML_EVENT_ID:
            log = dict(row)
            break
    if log is None:
        log = dict(event_id=ML_EVENT_ID, use_preset_team_id=0, age_category='FULL', is_ranking_fix='NO')
    log['entry_status'] = 'ENTRY'
    team = req.get('select_team_id')
    if isinstance(team, int) and team > 0:
        log['use_preset_team_id'] = team
    if req.get('cpu_level'):
        log['pt_selected_com_lv'] = req.get('cpu_level')
    return log


WEATHER_MIDS = ('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO', 'CMD_GET_EVENT_LIST',
                'CMD_GET_MAINMENU_MATCH_CREATIVE_INFO', 'CMD_GET_SEASON_INFO', 'CMD_SET_SEASON_ENTER',
                'CMD_GET_VSCOM_OPPONENT', 'CMD_START_GAME')
WEATHER_TABLE = (('WEATHER_TYPE_FINE', 45), ('WEATHER_TYPE_RAIN', 35), ('WEATHER_TYPE_SNOW', 20))


def _weather_round(conn):
    import club_store as store
    try:
        return int(store.get_meta(conn, 'efx_weather_round', '0') or 0)
    except Exception:
        return 0


def _weather_salt(conn):
    """x29: random per save. Before, the draw used only the match counter, so every install / new save got the
    same weather sequence (match 1 sunny, match 2 snow ... for everybody)."""
    import club_store as store
    try:
        salt = store.get_meta(conn, 'efx_weather_salt', '')
        if not salt:
            import os
            salt = os.urandom(8).hex()
            store.set_meta(conn, 'efx_weather_salt', salt)
            conn.commit()
        return salt
    except Exception:
        return ''


def _weather_season(conn, key):
    """x29: summer or winter at random (before: always the match's own season, winter only with snow)."""
    import hashlib
    seed = hashlib.sha256(('efx-season|%s|%d|%s' % (_weather_salt(conn), _weather_round(conn), key)).encode()).digest()
    return 'SEASON_TYPE_WINTER' if seed[0] & 1 else 'SEASON_TYPE_SUMMER'


def _weather_pick(conn, key):
    """x23: same weather for every read between two matches; new draw after each match."""
    import hashlib
    seed = hashlib.sha256(('efx-weather|%s|%d|%s' % (_weather_salt(conn), _weather_round(conn), key)).encode()).digest()
    roll = seed[0] * 100 // 256
    for name, weight in WEATHER_TABLE:
        if roll < weight:
            break
        roll -= weight
    return name, 'TIME_ZONE_TYPE_DAY' if seed[1] & 1 else 'TIME_ZONE_TYPE_NIGHT'


CUP_EVENTS = (90002, 90003)
IOS_EVENT_MIDS = ('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO')
_IOS_ADAPTER = []


def _wrap_ios_adapter():
    """x24: the iOS bridge replaces the event list with its captured template (squad challenges) after the
    gateway, in efootxi_ios._adapt_ios_response; apply weather / stadium / extra time there instead."""
    import sys as _sys
    mod = next((m for m in list(_sys.modules.values())
                if getattr(m, '_adapt_ios_response', None) is not None and hasattr(m, '_gateway')), None)
    if mod is None or getattr(mod._adapt_ios_response, '_efx_weather', False):
        return
    original = mod._adapt_ios_response

    def adapted(request, resp):
        out = original(request, resp)
        try:
            mid = (out.get('msgid') if isinstance(out, dict) else None) or                 (request.get('msgid') if isinstance(request, dict) else None)
            if mid in IOS_EVENT_MIDS and isinstance(out, dict) and out.get('result', 'NOERR') == 'NOERR':
                logic = getattr(mod._gateway, '_logic', None)
                conn = getattr(logic, 'conn', None)
                if conn is not None:
                    try:
                        import efx_cup16
                        efx_cup16.project(logic, out)
                    except Exception:
                        _efx_dbg_exc('ios_adapter:cup16')
                    _ko_apply(out)
                    import club_store as store
                    if store.get_meta(conn, 'efx_weather', '') != 'off':
                        _weather_apply(conn, out, mid)
        except Exception:
            _efx_dbg_exc('ios_adapter')
        try:
            _efx_dbg_request(getattr(mod._gateway, '_logic', None), request, out)
        except Exception:
            pass
        return out
    adapted._efx_weather = True
    adapted.__wrapped__ = original
    mod._adapt_ios_response = adapted
    _IOS_ADAPTER.append(mod)


CUP_MIDS = ('CMD_LOGIN', 'CMD_LOGINBACKUP', 'CMD_CHECK_MATCH_ENABLE', 'CMD_SET_EVENT_ENTER', 'CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST', 'CMD_GET_EVENT_MISSION_AI_MATCH_LIST',
            'CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT', 'CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT',
            'CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO')


def _wrap_cup16(compat):
    """x24: 16-team knockout cup (efx_cup16, engine from 73efootball V22). Registered before the weather
    wrappers so weather/stadium and the per-match counter still apply to cup matches."""
    import efx_cup16
    efx_cup16.install()
    for mid in CUP_MIDS:
        handler = compat.HANDLERS.get(mid)
        if handler is not None and getattr(handler, '_efx_cup16', False):
            continue

        def cupped(self, previous, mid, req, _handler=handler):
            reply = None
            if mid not in efx_cup16.LIST_COMMANDS:
                try:
                    reply = efx_cup16.handle(self, mid, req)
                except Exception:
                    _efx_dbg_exc('cup16:' + str(mid))
                    if efx_cup16._explicit(req if isinstance(req, dict) else {}):
                        reply = dict(msgid=mid, rqid=(req or {}).get('rqid'), result='ERR_INVALID_PARAM')
            if reply is not None:
                log = reply.get('event_log') or {}
                mission = (log.get('ch_mission_log') or [{}])[0]
                _efx_dbg('cup16', msgid=mid, result=reply.get('result'), game_id=reply.get('game_id'),
                         rival=mission.get('ch_rival_team_id'), team=reply.get('team_data'),
                         context=bool(getattr(self, '_efx_cup16_context', False)))
                return reply
            out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
            if mid in efx_cup16.LIST_COMMANDS:
                try:
                    out = efx_cup16.project(self, out)
                except Exception:
                    pass
            return out
        cupped._efx_cup16 = True
        cupped.__wrapped__ = handler
        compat.HANDLERS[mid] = cupped


def _wrap_ml_level(compat):
    """x25: Master League keeps a started match whose app was closed or which was abandoned; a new difficulty
    then hits "started difficulty is immutable" -> ERR_INVALID_PARAM -> "lỗi mạng" (log 02/11 22:4x: LEGEND
    failed, HARDEST = the old match's level worked). Drop that stale started match and prepare the new one."""
    handler = compat.HANDLERS.get('CMD_GET_VSCOM_OPPONENT')
    if handler is not None and getattr(handler, '_efx_ml_level', False):
        return

    def fixed(self, previous, mid, req, _handler=handler):
        call = (lambda: _handler(self, previous, mid, req)) if _handler is not None else (lambda: previous(self, mid, req))
        out = call()
        try:
            if (isinstance(out, dict) and out.get('result') != 'NOERR' and isinstance(req, dict)
                    and req.get('event_id') in (1030006, 100004) and req.get('cpu_level')):
                import efx_ml_event_v16 as v16
                import club_store as store
                s = v16.state(self.conn)
                active = s.get('active_match')
                level = ((active or {}).get('opponent') or {}).get('cpu_level')
                note = dict(want=req.get('cpu_level'), first=out.get('result'), active_level=level,
                            started=bool(isinstance(active, dict) and active.get('started')),
                            game_id=(active or {}).get('game_id') if isinstance(active, dict) else None,
                            episode=s.get('episode'))
                if isinstance(active, dict) and active.get('started') and level != req.get('cpu_level'):
                    store.set_meta(self.conn, 'ml_event_abandoned_%s' % active.get('game_id'), 'YES')
                    s.pop('active_match', None)
                    v16.save(self.conn, s)
                    out = call()
                    note['dropped'] = True
                note['retry'] = out.get('result') if isinstance(out, dict) else None
                _efx_dbg('ml_level', **note)
        except Exception:
            _efx_dbg_exc('ml_level')
        return out
    fixed._efx_ml_level = True
    fixed.__wrapped__ = handler
    compat.HANDLERS['CMD_GET_VSCOM_OPPONENT'] = fixed


STADIUM_CHOICES = (0, 7, 30, 51, 52, 85, 100)   # 0 = sân mặc định của trận; còn lại: bản đồ có sẵn trên máy


def _stadium_on(conn):
    import club_store as store
    try:
        return store.get_meta(conn, 'efx_stadium', '') != 'off'
    except Exception:
        return True


def _stadium_pick(conn, key):
    import hashlib
    seed = hashlib.sha256(('efx-stadium|%s|%d|%s' % (_weather_salt(conn), _weather_round(conn), key)).encode()).digest()
    return STADIUM_CHOICES[seed[0] % len(STADIUM_CHOICES)]


# UCL/World Cup/Euro decide ET/PK per fixture themselves (two-legged ties, group shoot-outs).
KO_SELF_MANAGED = frozenset(range(1120106, 1120114))


def _ko_apply(node):
    """x37: knockout events always get extra time + penalties, independent of the weather switch
    (before x37 this only ran when EFX weather was on)."""
    if isinstance(node, list):
        for item in node:
            _ko_apply(item)
        return
    if not isinstance(node, dict):
        return
    env = node.get('match_env')
    if isinstance(env, dict) and isinstance(node.get('event_id'), int) and (
            node['event_id'] in CUP_EVENTS or (node.get('ch_event_type') == 'TOURNAMENT'
                                                and node['event_id'] not in KO_SELF_MANAGED)):
        if env.get('exTime') == 'NO':
            env['exTime'] = 'YES'
        if env.get('pk') == 'NO':
            env['pk'] = 'YES'
    if isinstance(env, dict) and env.get('injury') == 'NO':
        env['injury'] = 'YES'
    for v in node.values():
        if isinstance(v, (dict, list)):
            _ko_apply(v)


def _weather_apply(conn, node, key):
    if isinstance(node, list):
        for i, item in enumerate(node):
            _weather_apply(conn, item, key + '/%d' % i)
        return
    if not isinstance(node, dict):
        return
    for k in ('event_id', 'fixture', 'compe_unit_id'):
        if isinstance(node.get(k), int):
            key = key + '|%s=%d' % (k, node[k])
            break
    value = node.get('weather')
    if isinstance(value, str) and value.startswith('WEATHER_TYPE_') and value != 'WEATHER_TYPE_NONE':
        weather, zone = _weather_pick(conn, key)
        node['weather'] = weather
        if node.get('stadium_id') == 0 and _stadium_on(conn):
            node['stadium_id'] = _stadium_pick(conn, key)
        if isinstance(node.get('timezone'), str) and node['timezone'].startswith('TIME_ZONE_TYPE_'):
            node['timezone'] = zone
        if isinstance(node.get('season'), str) and node['season'].startswith('SEASON_TYPE_'):
            node['season'] = 'SEASON_TYPE_WINTER' if weather == 'WEATHER_TYPE_SNOW' else _weather_season(conn, key)
        if isinstance(node.get('pitch_condition'), str) and node['pitch_condition'].startswith('PITCH_CONDITION_'):
            node['pitch_condition'] = 'PITCH_CONDITION_WET' if weather == 'WEATHER_TYPE_RAIN' else 'PITCH_CONDITION_NORMAL'
    for k, v in node.items():
        if isinstance(v, (dict, list)):
            _weather_apply(conn, v, key + '/' + k)


def _wrap_weather(compat):
    import club_store as store
    for mid in WEATHER_MIDS + ('CMD_GET_VSCOM_GAME_RESULT',):
        handler = compat.HANDLERS.get(mid)
        if handler is not None and getattr(handler, '_efx_weather', False):
            continue

        def weathered(self, previous, mid, req, _handler=handler):
            out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
            try:
                if not isinstance(out, dict) or out.get('result') != 'NOERR':
                    return out
                if mid != 'CMD_GET_VSCOM_GAME_RESULT' and not (mid in IOS_EVENT_MIDS and _IOS_ADAPTER):
                    _ko_apply(out)
                if store.get_meta(self.conn, 'efx_weather', '') == 'off':
                    return out
                if mid == 'CMD_GET_VSCOM_GAME_RESULT':
                    store.set_meta(self.conn, 'efx_weather_round', str(_weather_round(self.conn) + 1))
                    self.conn.commit()
                elif not (mid in IOS_EVENT_MIDS and _IOS_ADAPTER):
                    _weather_apply(self.conn, out, mid)
            except Exception:
                pass
            return out
        weathered._efx_weather = True
        weathered.__wrapped__ = handler
        compat.HANDLERS[mid] = weathered
    try:
        _wrap_ios_adapter()
    except Exception:
        pass


EFX_BUILD = 'x37j'
EFX_DEBUG_LIMIT = 4 * 1024 * 1024
EFX_DEBUG_KEYS = ('ML_EVENT', 'VSCOM', 'START_GAME', 'EVENT_ENTER', 'EVENT_COMPE', 'EVENT_MISSION', 'EVENT_LIST',
                  'SEASON_INFO', 'SEASON_ENTER', 'MATCH_CREATIVE')
EFX_DEBUG_SECRET = ('session_id', 's_keyword', 'user_id', 'password', 'token', 'uuid', 'device_id')


def _efx_dbg_path():
    import os
    home = os.environ.get('EFOOTXI_DOCUMENTS')
    return (Path(home) if home else Path.home() / 'Documents' / 'Efootxi-China-logs') / 'efx_debug.log'


def _efx_dbg(kind, **data):
    """x25: one JSON line per event; diagnostics never break a reply."""
    try:
        import json as _json
        from datetime import datetime as _dt
        path = _efx_dbg_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > EFX_DEBUG_LIMIT:
            old = path.with_name('efx_debug.1.log')
            if old.exists():
                old.unlink()
            path.rename(old)
        row = dict(at=_dt.now().isoformat(timespec='milliseconds'), build=EFX_BUILD, kind=kind)
        row.update(data)
        with path.open('a', encoding='utf-8') as f:
            f.write(_json.dumps(row, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass


def _efx_dbg_exc(where, **data):
    import traceback as _tb
    _efx_dbg('error', where=where, traceback=_tb.format_exc()[-4000:], **data)


def _efx_clean(req):
    if not isinstance(req, dict):
        return req
    return {k: ('***' if k in EFX_DEBUG_SECRET else v) for k, v in req.items()}


def _efx_event_summary(out):
    rows = []
    logs = {l.get('event_id'): l for l in out.get('event_log_list') or [] if isinstance(l, dict)}
    for e in out.get('event_list') or []:
        if not isinstance(e, dict):
            continue
        env = e.get('match_env') if isinstance(e.get('match_env'), dict) else {}
        st = e.get('stadium_setting') if isinstance(e.get('stadium_setting'), dict) else {}
        rows.append(dict(id=e.get('event_id'), entry=(logs.get(e.get('event_id')) or {}).get('entry_status'),
                         weather=st.get('weather'), time=st.get('timezone'), stadium=st.get('stadium_id'),
                         et=env.get('exTime'), pk=env.get('pk'), lv=env.get('cpu_level')))
    return rows


def _efx_ml_state(logic):
    try:
        import efx_ml_event_v16 as v16
        s = v16.state(logic.conn)
        active = s.get('active_match') if isinstance(s.get('active_match'), dict) else None
        return dict(episode=s.get('episode'), season=s.get('season'), team=s.get('team_id'), level=s.get('cpu_level'),
                    point=s.get('point'), life=s.get('life'),
                    active=None if active is None else dict(game_id=active.get('game_id'), started=active.get('started'),
                                                            level=(active.get('opponent') or {}).get('cpu_level')))
    except Exception as exc:
        return dict(error=repr(exc))


def _efx_dbg_request(logic, request, out):
    try:
        mid = (out.get('msgid') if isinstance(out, dict) else None) or \
            (request.get('msgid') if isinstance(request, dict) else None)
        if not isinstance(mid, str) or not any(k in mid for k in EFX_DEBUG_KEYS):
            return
        result = out.get('result') if isinstance(out, dict) else type(out).__name__
        row = dict(msgid=mid, request=_efx_clean(request), result=result)
        if isinstance(out, dict):
            if mid in ('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO', 'CMD_GET_EVENT_LIST'):
                row['events'] = _efx_event_summary(out)
            elif mid in ('CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT'):
                row['opponent'] = dict(game_id=out.get('game_id'), cpu_level=out.get('cpu_level'),
                                       team=(out.get('opponent_team') or {}).get('team_id')
                                       if isinstance(out.get('opponent_team'), dict) else None)
            else:
                row['keys'] = sorted(out)[:40]
            if result != 'NOERR':
                row['reply'] = out
        if 'ML_EVENT' in mid or (isinstance(request, dict) and request.get('event_id') in (1030006, 100004)):
            row['ml'] = _efx_ml_state(logic) if logic is not None else None
        _efx_dbg('req', **row)
    except Exception:
        _efx_dbg_exc('request_log')


def _efx_install_report(compat):
    try:
        def flags(handler):
            seen = []
            while handler is not None and len(seen) < 20:
                seen += [k for k in vars(handler) if k.startswith('_efx')] if hasattr(handler, '__dict__') else []
                handler = getattr(handler, '__wrapped__', None)
            return sorted(set(seen))
        mids = ('CMD_GET_VSCOM_OPPONENT', 'CMD_SET_EVENT_ENTER', 'CMD_START_GAME', 'CMD_GET_VSCOM_GAME_RESULT',
                'CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_ML_EVENT_INFO', 'CMD_BUY_ML_EVENT_MARKET_PLAYER')
        try:
            import efx_cup16
            cup = dict(ok=True, installed=efx_cup16._state.get('installed'))
        except Exception as exc:
            cup = dict(ok=False, error=repr(exc))
        _efx_dbg('install', handlers={m: flags(compat.HANDLERS.get(m)) for m in mids}, cup16=cup,
                 ios_adapter=bool(_IOS_ADAPTER), log=str(_efx_dbg_path()))
    except Exception:
        _efx_dbg_exc('install_report')


ML_EPISODE_MIDS = ('CMD_GET_ML_EVENT_INFO', 'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO',
                   'CMD_GET_ML_EVENT_EPISODE_HISTORY')
ML_EPISODE_RESEND = 120
ML_EPISODE_MAX_SENDS = 3
ML_EPISODE_CHANCE = 45
ML_EPISODE_TEST = False
ML_EPISODE_TEST_ORDER = ('SUPER_TRAINING', 'CONVERSION_CONSULTATION', 'TRY_ACQUIRING_PLAYER', 'SPECIAL_OFFER', 'IN_BEST_FORM',
                         'HIT_IT_OFF', 'INJURY_MINOR', 'EXTRA_INCOME', 'IN_WORST_SLUMP', 'INJURY_MODERATE')
ML_EPISODE_KINDS = (('SUPER_TRAINING', 20), ('EXTRA_INCOME', 15), ('IN_BEST_FORM', 15), ('HIT_IT_OFF', 10),
                    ('CONVERSION_CONSULTATION', 10), ('TRY_ACQUIRING_PLAYER', 10), ('IN_WORST_SLUMP', 7),
                    ('SPECIAL_OFFER', 5), ('INJURY_MINOR', 5), ('INJURY_MODERATE', 3))
ML_EPISODE_CONDITION = {2: 'CONDITION_EXCELLENT', 1: 'CONDITION_GOOD', -1: 'CONDITION_BAD', -2: 'CONDITION_TERRIBLE'}
ML_EPISODE_TRAINING_SUCCESS = 70
ML_EPISODE_SQUAD_MIN_FOR_SALE = 24
# client Position enum (formation roles): GK 0, CB 1, LB 2, RB 3, DMF 4, CMF 5, LMF 6, RMF 7, AMF 8, LWF 9, RWF 10, SS 11, CF 12
ML_EPISODE_POS_NAME = {12: 'CF', 11: 'ST', 9: 'LWG', 10: 'RWG', 8: 'OMF', 4: 'DMF', 5: 'CMF', 6: 'LMF', 7: 'RMF',
                       1: 'CB', 2: 'LSB', 3: 'RSB', 0: 'GK'}
ML_EPISODE_POS_NEXT = {1: (4, 3, 2), 2: (6, 3, 1), 3: (7, 2, 1), 4: (5, 1, 8), 5: (4, 8, 6, 7), 6: (9, 2, 5),
                       7: (10, 3, 5), 8: (11, 5, 12), 9: (6, 12, 10), 10: (7, 12, 9), 11: (12, 8), 12: (11, 9, 10)}
ML_EPISODE_SKILLS = {'GK': (50, 53, 54, 46, 48, 45), 'DF': (56, 58, 59, 60, 61, 62, 64, 65, 66, 47),
                     'MF': (32, 33, 34, 35, 41, 44, 57, 58, 17, 12, 10, 40),
                     'FW': (16, 18, 22, 24, 29, 30, 27, 23, 12, 11, 19)}
_EPISODE_SENT = {}


def _ep_on(conn):
    import club_store as store
    try:
        return store.get_meta(conn, 'efx_ml_episode', '') != 'off'
    except Exception:
        return False


def _ep_ident(player):
    ident = player.get('gameplayer_id') if isinstance(player, dict) else None
    return dict(id=int((ident or {}).get('id') or 0), serial=int((ident or {}).get('serial') or 0))


def _ep_effect(kind, value, team, player=None, matches=0):
    return dict(kind=kind, value=int(value), period=dict(kind='', value=int(matches)), gameplayer_id=_ep_ident(player),
                player_info=dict(team_id=int(team or 0), uniform_number=int((player or {}).get('uniform_number') or 0)))


def _ep_key(ident):
    return '%s:%s' % (int((ident or {}).get('id') or 0), int((ident or {}).get('serial') or 0))


def _ep_episode(label, fixture, effects, choices=False, result=None):
    return dict(label=label, fixture=int(fixture), effect_info_list=effects,
                detail_info=dict(choices_info_list=[dict(id=0), dict(id=1)] if choices else [],
                                 result_info_list=[dict(kind=result)] if result else []))


def _ep_lineup(state):
    """[(player, role)] for the squad, role = client Position of the formation slot (None for reserves)."""
    import efx_ml_event_v16 as v16
    players = [p for p in (v16.squad_players(state) or []) if isinstance(p, dict) and isinstance(p.get('gameplayer_id'), dict)]
    roles = []
    try:
        form = (state.get('squad') or {}).get('squad_gameplan', {}).get('formation') or []
        roles = [r.get('role') for r in (form[0].get('formation_offensive') or [])]
    except Exception:
        roles = []
    return [(p, roles[i] if i < len(roles) and isinstance(roles[i], int) else None) for i, p in enumerate(players)]


def _ep_ml_player(state, ident):
    key = _ep_key(ident)
    for p in state.get('ml_players') or []:
        if isinstance(p, dict) and _ep_key(p.get('gameplayer_id')) == key:
            return p
    return None


def _ep_group(role):
    return 'GK' if role == 0 else 'DF' if role in (1, 2, 3) else 'MF' if role in (4, 5, 6, 7, 8) else 'FW'


def _ep_pick_skill(state, player, role, seed):
    import player_skills as ps
    ml = _ep_ml_player(state, player.get('gameplayer_id'))
    if ml is None:
        return None
    have = [v for v in ml.get('additional_skill_id') or [] if v != ps.EMPTY_SKILL_ID]
    if len(have) >= ps.MAX_ADDITIONAL_SKILLS:
        return None
    innate = ps.innate_skill_ids(ml.get('parameters') or [])
    pool = [s for s in ML_EPISODE_SKILLS[_ep_group(role)] if s in ps.SELECTABLE_SKILL_IDS
            and s not in ps.NO_CLIENT_STRING_IDS and s not in innate and s not in have]
    return pool[seed % len(pool)] if pool else None


def _ep_pick_position(state, player, role):
    ml = _ep_ml_player(state, player.get('gameplayer_id'))
    params = list((ml or {}).get('parameters') or [])
    if ml is None or role in (None, 0) or len(params) < 14:
        return None
    slots = [s for s in ml.get('additional_position') or [] if s]
    if len(slots) >= 2:
        return None
    base = list(ml.get('_position_training_base_aptitudes') or params[1:14])
    order = ('CF', 'ST', 'LWG', 'RWG', 'OMF', 'DMF', 'CMF', 'LMF', 'RMF', 'CB', 'LSB', 'RSB', 'GK')
    for pos in ML_EPISODE_POS_NEXT.get(role, ()):
        name = ML_EPISODE_POS_NAME[pos]
        if name not in slots and base[order.index(name)] < 2:
            return pos
    return None


def _ep_make(self, previous, state, fixture):
    """Deterministic per career / season / fixture; None = no episode this round."""
    import hashlib
    test_tag = ''
    if ML_EPISODE_TEST:   # x27c: test build re-rolls player / outcome on every story of the same round
        import club_store as store
        test_tag = '|t' + str(store.get_meta(self.conn, 'efx_ep_test_n', '0'))
    seed = hashlib.sha256(('efx-episode|%s|%s|%s%s' % (state.get('career_id'), state.get('season'), fixture, test_tag)).encode()).digest()
    team = state.get('team_id')
    lineup = _ep_lineup(state)
    starters = [(p, r) for p, r in lineup[:11]] or lineup
    reserves = lineup[11:]
    if fixture == 1 and not ML_EPISODE_TEST:
        return _ep_episode('SEASON_OPENING', fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', 100, team)]), {}
    if ML_EPISODE_TEST:
        # test build: every round, the types in a fixed order (transfer before the sale offer: squad >= 24)
        import club_store as store
        n = int(store.get_meta(self.conn, 'efx_ep_test_n', '0') or 0)
        store.set_meta(self.conn, 'efx_ep_test_n', str(n + 1))
        label = ML_EPISODE_TEST_ORDER[n % len(ML_EPISODE_TEST_ORDER)]
    elif seed[0] * 100 // 256 >= ML_EPISODE_CHANCE:
        return None, None
    else:
        roll = seed[1] * 100 // 256
        for label, weight in ML_EPISODE_KINDS:
            if roll < weight:
                break
            roll -= weight
    pick = lambda rows, k: rows[seed[k] % len(rows)] if rows else (None, None)
    income = (_ep_episode('EXTRA_INCOME', fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', (50, 80, 100, 150)[seed[2] % 4], team)]), {})
    if label == 'EXTRA_INCOME' or not starters:
        return income
    if label in ('IN_BEST_FORM', 'IN_WORST_SLUMP'):
        p, _ = pick(starters, 2)
        return _ep_episode(label, fixture, [_ep_effect('FLUCTUATE_CONDITION', 2 if label == 'IN_BEST_FORM' else -2, team, p, 1)]), {}
    if label == 'HIT_IT_OFF' and len(starters) >= 2:
        a = seed[2] % len(starters)
        b = (a + 1 + seed[3] % (len(starters) - 1)) % len(starters)
        return _ep_episode(label, fixture, [_ep_effect('FLUCTUATE_CONDITION', 1, team, starters[a][0], 1),
                                            _ep_effect('FLUCTUATE_CONDITION', 1, team, starters[b][0], 1)]), {}
    if label in ('INJURY_MINOR', 'INJURY_MODERATE'):
        p, _ = pick(starters, 2)
        n = 1 if label == 'INJURY_MINOR' else 2
        return _ep_episode(label, fixture, [_ep_effect('FLUCTUATE_CONDITION', -2, team, p, n)]), dict(matches=n)
    if label == 'SUPER_TRAINING':
        for k in range(len(starters)):
            p, r = starters[(seed[2] + k) % len(starters)]
            skill = _ep_pick_skill(state, p, r, seed[3])
            if skill is not None:
                return (_ep_episode(label, fixture, [_ep_effect('ADD_SKILL', skill, team, p)], choices=True),
                        dict(skill=skill, player=_ep_ident(p), uniform=p.get('uniform_number'),
                             success=seed[4] * 100 // 256 < ML_EPISODE_TRAINING_SUCCESS))
        return income
    if label == 'CONVERSION_CONSULTATION':
        for k in range(len(starters)):
            p, r = starters[(seed[2] + k) % len(starters)]
            pos = _ep_pick_position(state, p, r)
            if pos is not None:
                return (_ep_episode(label, fixture, [_ep_effect('ADD_POSITION_APTITUDE', pos, team, p)], choices=True),
                        dict(position=pos, player=_ep_ident(p), uniform=p.get('uniform_number')))
        return income
    if label == 'SPECIAL_OFFER':
        if len(lineup) < ML_EPISODE_SQUAD_MIN_FOR_SALE or not reserves:
            return income
        p, _ = pick(reserves, 2)
        offer = (150, 200, 250)[seed[3] % 3]
        return (_ep_episode(label, fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', offer, team, p)], choices=True),
                dict(offer=offer, player=_ep_ident(p), uniform=p.get('uniform_number')))
    if label == 'TRY_ACQUIRING_PLAYER':
        # x27c: shown as 'Bắt đầu kỳ chuyển nhượng' with one OK button: transfer budget, no purchase
        return _ep_episode(label, fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', 100, team)]), {}
        import efx_ml_compat as compat
        mid = 'CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST'
        handler = compat.HANDLERS.get(mid)
        req = dict(msgid=mid, rqid='efx-episode', event_id=1030006, search_info={}, start_index=0)
        out = handler(self, previous, mid, req) if handler is not None else previous(self, mid, req)
        point = int(state.get('point') or 0)
        rows = [r for r in (out or {}).get('gameplayer_list') or [] if isinstance(r, dict)
                and isinstance(r.get('player_info'), dict) and r.get('is_sale', 'YES') != 'NO'
                and 0 < int(r.get('price') or 0) // 2 <= point]
        if not rows:
            return income
        row = rows[seed[2] % min(len(rows), 20)]
        info = row['player_info']
        gp = info.get('gameplayer') if isinstance(info.get('gameplayer'), dict) else info
        target = dict(gameplayer_id=_ep_ident(gp), uniform_number=0)
        price = int(row['price'])
        return (_ep_episode(label, fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', price // 2, 0, target)], choices=True),
                dict(player_info=info, price=price, player=_ep_ident(gp)))
    return income


def _ep_conditions(state, fixture):
    rows = state.get('efx_ep_condition') if isinstance(state.get('efx_ep_condition'), dict) else {}
    out = {}
    if not isinstance(fixture, int):
        return out
    for k, v in rows.items():
        if isinstance(v, dict) and int(v.get('fixture') or 0) <= fixture <= int(v.get('until') or v.get('fixture') or 0):
            out[k] = v['condition']
    return out


ML_CONDITION_TABLE = (('CONDITION_EXCELLENT', 15), ('CONDITION_GOOD', 25), ('CONDITION_NORMAL', 40),
                      ('CONDITION_BAD', 15), ('CONDITION_TERRIBLE', 5))


def _ep_round_conditions(conn, state, fixture, players):
    """x27c: deterministic condition per career / season / round / player instead of CONDITION_RANDOM."""
    import hashlib
    import club_store as store
    if store.get_meta(conn, 'efx_ml_condition', '') == 'off' or type(fixture) is not int:
        return {}
    counts = {}
    for row in players or []:
        if not isinstance(row, dict) or row.get('condition') != 'CONDITION_RANDOM':
            continue
        gp = row.get('gameplayer') if isinstance(row.get('gameplayer'), dict) else row
        seed = hashlib.sha256(('efx-cond|%s|%s|%s|%s' % (state.get('career_id'), state.get('season'), fixture,
                                                          _ep_key(gp.get('gameplayer_id')))).encode()).digest()
        roll = seed[0] * 100 // 256
        for name, weight in ML_CONDITION_TABLE:
            if roll < weight:
                break
            roll -= weight
        row['condition'] = name
        counts[name] = counts.get(name, 0) + 1
    return counts


def _ep_apply_conditions(players, conditions):
    for row in players or []:
        if not isinstance(row, dict):
            continue
        gp = row.get('gameplayer') if isinstance(row.get('gameplayer'), dict) else row
        cond = conditions.get(_ep_key(gp.get('gameplayer_id')))
        if cond and 'condition' in row:
            row['condition'] = cond


def _ep_info(self, previous, out, send=True):
    import time
    import efx_ml_event_v16 as v16
    info = out.get('ml_event_info') if isinstance(out.get('ml_event_info'), dict) else {}
    fixture = info.get('fixture')
    state = v16.state(self.conn)
    if state.get('phase') != 'ACTIVE' or type(fixture) is not int or fixture < 1:
        return
    _ep_apply_conditions(((out.get('ml_event_team') or {}).get('player_list')), _ep_conditions(state, fixture))
    try:
        counts = _ep_round_conditions(self.conn, state, fixture, (out.get('ml_event_team') or {}).get('player_list'))
        if counts and state.get('efx_cond_logged') != '%s/%s' % (state.get('season'), fixture):
            state['efx_cond_logged'] = '%s/%s' % (state.get('season'), fixture)
            v16.save(self.conn, state)
            _efx_dbg('condition', fixture=fixture, counts=counts)
    except Exception:
        _efx_dbg_exc('condition')
    if not send or not _ep_on(self.conn):
        return
    pending = state.get('efx_ep_pending') if isinstance(state.get('efx_ep_pending'), dict) else None
    changed = False
    season = state.get('season')
    if pending and (pending.get('season') != season or int(pending.get('fixture') or 0) != fixture
                    or int(pending.get('sends') or 0) >= ML_EPISODE_MAX_SENDS):
        capped = int(pending.get('sends') or 0) >= ML_EPISODE_MAX_SENDS and int(pending.get('fixture') or 0) == fixture
        _efx_dbg('episode', step='drop', label=pending.get('label'), fixture=pending.get('fixture'),
                 sends=pending.get('sends'), now_fixture=fixture, reason='never confirmed' if capped else 'round passed')
        state.pop('efx_ep_pending', None)
        pending, changed = None, True
        if capped:
            # sent several times (also across app restarts) and never confirmed: the game may be failing on it
            import club_store as store
            store.set_meta(self.conn, 'efx_ml_episode', 'off')
            _efx_dbg('episode', step='auto_off', reason='episode sent %d times without confirmation' % ML_EPISODE_MAX_SENDS)
            v16.save(self.conn, state)
            return
    done = state.get('efx_ep_done') if isinstance(state.get('efx_ep_done'), list) else []
    if pending is None and (ML_EPISODE_TEST or '%s/%s' % (season, fixture) not in done):
        episode, data = _ep_make(self, previous, state, fixture)
        state = v16.state(self.conn)  # the market lookup may have touched the save
        done.append('%s/%s' % (season, fixture))
        state['efx_ep_done'] = done[-200:]
        changed = True
        if episode is not None:
            pending = dict(episode=episode, label=episode['label'], fixture=fixture, season=season, sends=0, data=data or {},
                           created=int(time.time() * 1000))
            state['efx_ep_pending'] = pending
            _efx_dbg('episode', step='new', episode=episode, data=data)
    if pending is not None:
        tag = '%s/%s/%s/%s' % (season, fixture, pending.get('label'), pending.get('created', ''))
        last = _EPISODE_SENT.get(tag)
        if last is None or time.time() - last >= ML_EPISODE_RESEND:
            _EPISODE_SENT[tag] = time.time()
            pending['sends'] = int(pending.get('sends') or 0) + 1
            changed = True
            out['episode_info_list'] = [pending['episode']]
            _efx_dbg('episode', step='send', label=pending.get('label'), fixture=fixture, sends=pending['sends'])
    if changed:
        v16.save(self.conn, state)


def _ep_learn_skill(state, data):
    import player_skills as ps
    ml = _ep_ml_player(state, data.get('player'))
    if ml is None:
        return False
    have = [v for v in ml.get('additional_skill_id') or [] if v != ps.EMPTY_SKILL_ID]
    if data['skill'] in have or len(have) >= ps.MAX_ADDITIONAL_SKILLS:
        return False
    ml['additional_skill_id'] = have + [data['skill']]
    return True


def _ep_learn_position(state, data):
    ml = _ep_ml_player(state, data.get('player'))
    params = list((ml or {}).get('parameters') or [])
    name = ML_EPISODE_POS_NAME.get(data.get('position'))
    if ml is None or len(params) < 14 or not name or name == 'GK':
        return False
    order = ('CF', 'ST', 'LWG', 'RWG', 'OMF', 'DMF', 'CMF', 'LMF', 'RMF', 'CB', 'LSB', 'RSB', 'GK')
    base = list(ml.get('_position_training_base_aptitudes') or params[1:14])
    slots = [s for s in ml.get('additional_position') or [] if s]
    if name in slots or len(slots) >= 2:
        return False
    slots.append(name)
    params[1:14] = base
    for pos in slots:
        params[1 + order.index(pos)] = 2
    ml.update(parameters=params, additional_position=slots, _position_training_base_aptitudes=base)
    return True


def _ep_call(self, previous, mid, req):
    import efx_ml_compat as compat
    handler = compat.HANDLERS.get(mid)
    import time
    req = dict(req, msgid=mid, rqid=int(time.time() * 1000) % 1000000000 + 1000000000, event_id=1030006)
    return handler(self, previous, mid, req) if handler is not None else previous(self, mid, req)


def _ep_choice(self, previous, req):
    """Apply the pending episode the game confirmed. Returns (episode, result episode or None) or None."""
    import efx_ml_event_v16 as v16
    state = v16.state(self.conn)
    pending = state.get('efx_ep_pending') if isinstance(state.get('efx_ep_pending'), dict) else None
    fixture = req.get('fixture') if isinstance(req, dict) else None
    if pending is None or int(pending.get('fixture') or 0) != fixture:
        _efx_dbg('episode', step='choice_unmatched', fixture=fixture,
                 pending=None if pending is None else pending.get('fixture'))
        return None
    episode, data, label = pending['episode'], pending.get('data') or {}, pending['label']
    team = state.get('team_id')
    chosen = [c.get('id') for c in req.get('choices_info_list') or [] if isinstance(c, dict)]
    # x27c: the game sends the index of the pressed button (0 = 'Tiếp tục' / the only 'OK'), not our ids
    accept = bool(chosen) and chosen[0] == 0
    applied, result = [], None
    conds = state.get('efx_ep_condition') if isinstance(state.get('efx_ep_condition'), dict) else {}

    def condition(eff):
        cond = ML_EPISODE_CONDITION.get(int(eff.get('value') or 0))
        if cond:
            n = max(1, int((eff.get('period') or {}).get('value') or 1))
            conds[_ep_key(eff.get('gameplayer_id'))] = dict(condition=cond, fixture=fixture, until=fixture + n - 1)
            applied.append(('condition', _ep_key(eff.get('gameplayer_id')), cond, n))

    target = dict(gameplayer_id=data.get('player'), uniform_number=data.get('uniform') or 0)
    if not episode['detail_info']['choices_info_list']:
        for eff in episode.get('effect_info_list') or []:
            if eff.get('kind') == 'ACQUIRE_ML_EVENT_POINT':
                state['point'] = int(state.get('point') or 0) + int(eff.get('value') or 0)
                applied.append(('point', eff.get('value'), state['point']))
            elif eff.get('kind') == 'FLUCTUATE_CONDITION':
                condition(eff)
    elif not accept:
        result = _ep_episode(label, fixture, [], result='CANCEL')
        applied.append(('declined', chosen))
    elif label == 'SUPER_TRAINING':
        if data.get('success') and _ep_learn_skill(state, data):
            result = _ep_episode(label, fixture, [_ep_effect('ADD_SKILL', data['skill'], team, target)], result='SUCCESS')
            applied.append(('skill', _ep_key(data.get('player')), data['skill']))
        else:
            eff = _ep_effect('FLUCTUATE_CONDITION', -1, team, target, 1)
            condition(eff)
            result = _ep_episode(label, fixture, [eff], result='FAILED')
    elif label == 'CONVERSION_CONSULTATION':
        ok = _ep_learn_position(state, data)
        result = _ep_episode(label, fixture, [_ep_effect('ADD_POSITION_APTITUDE', data.get('position') or 0, team, target)]
                             if ok else [], result='SUCCESS' if ok else 'FAILED')
        applied.append(('position', _ep_key(data.get('player')), data.get('position'), ok))
    elif label in ('SPECIAL_OFFER', 'TRY_ACQUIRING_PLAYER'):
        v16.save(self.conn, state)  # the market commands below read and write the save themselves
        if label == 'SPECIAL_OFFER':
            out = _ep_call(self, previous, 'CMD_SELL_ML_EVENT_PLAYER', dict(gameplayer_id_list=[data.get('player')]))
            ok = isinstance(out, dict) and out.get('result') == 'NOERR'
            bonus = int(data.get('offer') or 0) - int((out or {}).get('gain_point') or 0) if ok else 0
        else:
            out = _ep_call(self, previous, 'CMD_BUY_ML_EVENT_MARKET_PLAYER', dict(target_player=data.get('player_info')))
            ok = isinstance(out, dict) and out.get('result') == 'NOERR'
            bonus = int(data.get('price') or 0) // 2 if ok else 0
        state = v16.state(self.conn)
        conds = state.get('efx_ep_condition') if isinstance(state.get('efx_ep_condition'), dict) else {}
        if ok and bonus > 0:
            state['point'] = int(state.get('point') or 0) + bonus
        applied.append((label, ok, bonus, (out or {}).get('result')))
        shown = int(data.get('offer') or 0) if label == 'SPECIAL_OFFER' else bonus   # sale: the whole offer
        result = _ep_episode(label, fixture, [_ep_effect('ACQUIRE_ML_EVENT_POINT', shown, team if label == 'SPECIAL_OFFER' else 0,
                                                         target)] if ok else [], result='SUCCESS' if ok else 'FAILED')
    state['efx_ep_condition'] = {k: v for k, v in conds.items() if int(v.get('until') or v.get('fixture') or 0) >= fixture}
    history = state.get('efx_ep_history') if isinstance(state.get('efx_ep_history'), list) else []
    history.append(dict(result or episode, season=pending.get('season')))
    state['efx_ep_history'] = history[-120:]
    state.pop('efx_ep_pending', None)
    v16.save(self.conn, state)
    _efx_dbg('episode', step='confirmed', label=label, fixture=fixture, choices=chosen, applied=applied,
             result=(result or {}).get('detail_info', {}).get('result_info_list'))
    return episode, result


def _wrap_ml_episodes(compat):
    """x26: Master League stories (see port_x26)."""
    for mid in ML_EPISODE_MIDS:
        handler = compat.HANDLERS.get(mid)
        if handler is not None and getattr(handler, '_efx_episode', False):
            continue

        def storied(self, previous, mid, req, _handler=handler):
            confirmed = None
            if mid == 'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO':
                try:
                    confirmed = _ep_choice(self, previous, req)
                except Exception:
                    _efx_dbg_exc('episode:choice')
            out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
            try:
                if not isinstance(out, dict):
                    return out
                if mid == 'CMD_GET_ML_EVENT_INFO' and out.get('result') == 'NOERR':
                    # game requests only (internal calls use string rqids)
                    _ep_info(self, previous, out, send=isinstance(req.get('rqid'), int))
                elif mid == 'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO':
                    if confirmed is not None and out.get('result') != 'NOERR':
                        _efx_dbg('episode', step='choice_reply_error', reply=out)
                        out = dict(msgid=mid, rqid=req.get('rqid'), result='NOERR', ml_event_match_result_list=[],
                                   episode_update_info=dict(gameplayer_exp_list=[], gameplayer_list=[],
                                                            ml_event_player_list=[]))
                    import efx_ml_event_v16 as v16
                    state = v16.state(self.conn)
                    upd = out.get('episode_update_info') if isinstance(out.get('episode_update_info'), dict) else {}
                    fixture = req.get('fixture') if isinstance(req.get('fixture'), int) else None
                    _ep_apply_conditions(upd.get('ml_event_player_list'), _ep_conditions(state, fixture))
                    _ep_round_conditions(self.conn, state, fixture, upd.get('ml_event_player_list'))
                    # x28: the per-player update of the match result list too (it reset the team spirit to 0)
                    for _res in out.get('ml_event_match_result_list') or []:
                        if isinstance(_res, dict):
                            _rows = _res.get('ml_event_player_update_info')
                            _ep_apply_conditions(_rows, _ep_conditions(state, fixture))
                            _ep_round_conditions(self.conn, state, fixture, _rows)
                    if confirmed is not None and confirmed[1] is not None:
                        results = out.get('ml_event_match_result_list')
                        if not isinstance(results, list) or not results or not isinstance(results[0], dict):
                            results = out['ml_event_match_result_list'] = [dict(progress_info={}, ml_event_player_update_info=[],
                                                                                episode_info_list=[])]
                        results[0]['episode_info_list'] = [confirmed[1]]
                    info = out.get('ml_event_info')
                    if isinstance(info, dict) and 'point' in info:
                        info['point'] = state.get('point', info['point'])
                elif mid == 'CMD_GET_ML_EVENT_EPISODE_HISTORY' and out.get('result') == 'NOERR':
                    import efx_ml_event_v16 as v16
                    state = v16.state(self.conn)
                    season = state.get('season')
                    mine = [dict(label=e['label'], fixture=e['fixture'], effect_info_list=e.get('effect_info_list') or [],
                                 detail_info=e.get('detail_info') or dict(choices_info_list=[], result_info_list=[]))
                            for e in state.get('efx_ep_history') or []
                            if isinstance(e, dict) and e.get('season') == season]
                    if mine:
                        # v16 records every confirmation as a label-less story; use the round summaries instead
                        have = {e['fixture'] for e in mine}
                        try:
                            rounds = compat._played_round_episodes(state)
                        except Exception:
                            rounds = []
                        rounds = [e for e in rounds or [] if isinstance(e, dict) and e.get('label')
                                  and int(e.get('fixture') or 0) > 0 and e.get('fixture') not in have]
                        out['ml_event_episode_list'] = sorted(mine + rounds, key=lambda e: int(e.get('fixture') or 0))
            except Exception:
                _efx_dbg_exc('episode:' + str(mid))
            return out
        storied._efx_episode = True
        storied.__wrapped__ = handler
        compat.HANDLERS[mid] = storied
    _efx_dbg('episode', step='install')


# --- x26: Master League careerplan (log 03/11 09:08), market search, fans ---------------------------

ML_TRAIN_CHUNK = 23


def _ml_train_budget(conn, uses):
    """The client allocates 2 progression points per level above 1 (log: Lv23 -> 44, Lv25 -> 48 points) while
    v16 stores customize_point 2 for market players of any level, so the x21 training rejected the whole request
    ("Not enough earned training points") and the game could not enter Master League. Raise the stored budget to
    the client's figure before training."""
    import efx_ml_event_v16 as v16
    state = v16.state(conn)
    raised = []
    keys = {'%s:%s' % (int(((u or {}).get('gameplayer_id') or {}).get('id') or 0),
                       int(((u or {}).get('gameplayer_id') or {}).get('serial') or 0))
            for u in uses if isinstance(u, dict)}
    for player in state.get('ml_players') or []:
        if not isinstance(player, dict) or _ep_key(player.get('gameplayer_id')) not in keys:
            continue
        info = player.setdefault('level_info', {})
        level = int(info.get('level') or 1)
        spent = sum(int(v or 0) for v in (player.get('_efx_ml_allocation') or {}).values())
        budget = int(info.get('customize_point') or 0) + spent
        want = 2 * max(0, level - 1)
        if want > budget:
            info['customize_point'] = want - spent
            raised.append((_ep_key(player.get('gameplayer_id')), level, budget, want))
    if raised:
        v16.save(conn, state)
    return raised


def _wrap_ml_careerplan(compat):
    mid0 = 'CMD_USE_ML_EVENT_CAREERPLAN'
    handler = compat.HANDLERS.get(mid0)
    if handler is not None and getattr(handler, '_efx_train', False):
        return

    def planned(self, previous, mid, req, _handler=handler):
        call = (lambda r: _handler(self, previous, mid, r)) if _handler is not None else (lambda r: previous(self, mid, r))
        uses = req.get('gameplayer_use_list') if isinstance(req, dict) else None
        if not isinstance(uses, list) or not uses:
            return call(req)
        try:
            raised = _ml_train_budget(self.conn, uses)
            if raised:
                _efx_dbg('careerplan', step='budget', raised=raised)
        except Exception:
            _efx_dbg_exc('careerplan:budget')
        if len(uses) <= ML_TRAIN_CHUNK:
            out = call(req)
        else:
            # x20 allows 40 ML players; the x21 training accepts at most 23 per request
            results, out = [], None
            for k in range(0, len(uses), ML_TRAIN_CHUNK):
                part = call(dict(req, rqid='%s#%d' % (req.get('rqid'), k), gameplayer_use_list=uses[k:k + ML_TRAIN_CHUNK]))
                if not isinstance(part, dict) or part.get('result') != 'NOERR':
                    out = part
                    break
                results.extend(part.get('careerplan_result_list') or [])
            if out is None:
                out = dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), careerplan_result_list=results)
        if isinstance(out, dict) and out.get('result') == 'NOERR':
            return out
        # never block the Master League screen: answer with the players unchanged
        _efx_dbg('careerplan', step='fallback', first=out, players=len(uses))
        try:
            return compat.use_careerplan(self, previous, mid, req)
        except Exception:
            _efx_dbg_exc('careerplan:fallback')
            return out
    planned._efx_train = True
    planned.__wrapped__ = handler
    compat.HANDLERS[mid0] = planned


ML_POSITION_NAMES = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
ML_RARITY_NAMES = {'WHITE': 1, 'BRONZE': 2, 'SILVER': 3, 'GOLD': 4, 'BLACK': 5}
ML_SKILL_ALIAS = {'heading': 'headingSkill', 'aerial_fort': 'aerialForte', 'won_ballon_dor': 'wonBallonDor',
                  'phenomenal_pass': 'phenomenalPassing'}
_ML_LIBRARY_EXTRA = {}


def _ml_library_extra(conn):
    sig = conn.execute('SELECT count(*), coalesce(max(rowid),0) FROM managed_cards').fetchone()
    if sig not in _ML_LIBRARY_EXTRA:
        table = {}
        for card_id, nation, league, skills in conn.execute(
                "SELECT card_id, json_extract(payload,'$._nation_id'), json_extract(payload,'$._league_id'), "
                "json_extract(payload,'$._skills') FROM managed_cards"):
            try:
                table[int(card_id)] = (nation, league, set(json.loads(skills)) if skills else set())
            except Exception:
                continue
        _ML_LIBRARY_EXTRA.clear()
        _ML_LIBRARY_EXTRA[sig] = table
    return _ML_LIBRARY_EXTRA[sig]


def _ml_skill_name(raw):
    s = str(raw)
    if s.upper().startswith('SKILL_CARD_'):
        s = s[len('SKILL_CARD_'):]
    s = s.lower()
    return ML_SKILL_ALIAS.get(s, ''.join(w if i == 0 else w.capitalize() for i, w in enumerate(s.split('_'))))


def _ml_search_parse(search):
    def ids(key):
        return [v for v in (search.get(key) or []) if type(v) is int]

    def rng(key):
        v = ids(key)
        return (min(v[0], v[-1]), max(v[0], v[-1])) if len(v) >= 2 else (v[0], v[0]) if v else None
    rarity = set(ids('rarity'))
    for r in search.get('rarity') or []:
        if isinstance(r, str):
            name = r.split('::')[-1].upper()
            if name in ML_RARITY_NAMES:
                rarity.add(ML_RARITY_NAMES[name])
    return dict(nation=set(ids('nation_id')), league=set(ids('league_id')), team=set(ids('team_id')), rarity=rarity,
                position={ML_POSITION_NAMES.index(p) for p in search.get('position') or [] if p in ML_POSITION_NAMES},
                skills={_ml_skill_name(s) for s in search.get('skill') or [] if isinstance(s, str) and s},
                age=rng('age'), height=rng('height'), overall=rng('overall'))


def _ml_search_match(item, crit, extra):
    p = item.get('player_info') or {}
    t = p.get('parameters') or []
    get = lambda i: t[i] if len(t) > i else 0  # noqa: E731
    ident = p.get('gameplayer_id') or {}
    nation, league, skills = extra.get(int(ident.get('id') or 0), (None, None, set()))
    if crit['nation'] and nation not in crit['nation']:
        return False
    if crit['league'] and league not in crit['league']:
        return False
    if crit['team'] and p.get('initial_base_team_id') not in crit['team']:
        return False
    if crit['position'] and get(0) not in crit['position']:
        return False
    if crit['rarity'] and p.get('default_rarity') not in crit['rarity']:
        return False
    if crit['skills']:
        import player_skills as ps
        have = set(skills)
        learned = set(ps.innate_skill_ids(t)) | {v for v in p.get('additional_skill_id') or [] if type(v) is int}
        for sid in learned:
            if 0 <= sid < len(ps.SKILL_NAMES):
                have.add(_ml_skill_name(ps.SKILL_NAMES[sid]))
        if not crit['skills'] <= have:
            return False
    if crit['age'] and not crit['age'][0] <= get(46) <= crit['age'][1]:
        return False
    if crit['height'] and not crit['height'][0] <= get(47) <= crit['height'][1]:
        return False
    if crit['overall'] and not crit['overall'][0] <= int(item.get('_overall') or 0) <= crit['overall'][1]:
        return False
    return True


def _ml_search_sort(items, search):
    kind = str(search.get('sort_type') or '').upper()
    ascending = str(search.get('ascending_order') or '').upper() in ('YES', 'TRUE', '1')
    par = lambda i, k: ((i.get('player_info') or {}).get('parameters') or [0] * 48)[k]  # noqa: E731
    keys = {'PRICE': lambda i: i.get('price') or 0, 'AGE': lambda i: par(i, 46), 'HEIGHT': lambda i: par(i, 47),
            'POSITION': lambda i: par(i, 0), 'RARITY': lambda i: (i.get('player_info') or {}).get('default_rarity') or 0,
            'LEVEL': lambda i: int(((i.get('player_info') or {}).get('level_info') or {}).get('level') or 0)}
    key = next((f for name, f in keys.items() if name in kind), lambda i: int(i.get('_overall') or 0))
    return sorted(items, key=key, reverse=not ascending)


def _wrap_ml_market_search(compat):
    """The search screen sends position names, SKILL_CARD_* names, id lists and [min, max] ranges (same
    search_info as the My Club scout); the v16 compat layer compared them as raw values, matched nothing and
    then showed the whole market ("filter does not work"). Filter / sort before paging, like the scout."""
    import efx_ml_event_v16 as v16
    for mid0 in ('CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST', 'CMD_GET_ML_EVENT_MARKET_FREE_PLAYERLIST',
                 'CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST'):
        handler = compat.HANDLERS.get(mid0)
        if handler is not None and getattr(handler, '_efx_search', False):
            continue

        def searched(self, previous, mid, req, _handler=handler):
            fallback = lambda: _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)  # noqa: E731
            try:
                items, failed = compat._full_list(self, previous, mid, req)
                if items is None:
                    return failed
                search = req.get('search_info') if isinstance(req.get('search_info'), dict) else {}
                crit = _ml_search_parse(search)
                extra = _ml_library_extra(self.conn)
                rows = items
                if mid != 'CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST':
                    state = v16.state(self.conn)
                    owned = {_ep_key(p.get('gameplayer_id')) for p in state.get('ml_players') or [] if isinstance(p, dict)}
                    rows = [i for i in rows if not v16.squad_contains(state, (i.get('player_info') or {}).get('gameplayer_id') or {})
                            and _ep_key((i.get('player_info') or {}).get('gameplayer_id')) not in owned]
                kept = _ml_search_sort([i for i in rows if _ml_search_match(i, crit, extra)], search)
                try:
                    start = max(0, int(req.get('start_index') or search.get('start_index') or 0))
                except (TypeError, ValueError):
                    start = 0
                page = [{k: v for k, v in i.items() if k != '_overall'} for i in kept[start:start + compat.PAGE_SIZE]]
                active = {k: (sorted(v) if isinstance(v, set) else v) for k, v in crit.items() if v}
                if active:
                    _efx_dbg('market', msgid=mid, search=search, criteria=active, total=len(rows), found=len(kept))
                return dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), gameplayer_list=copy.deepcopy(page),
                            gameplayer_list_total=len(kept))
            except Exception:
                _efx_dbg_exc('market:' + str(mid))
                return fallback()
        searched._efx_search = True
        searched.__wrapped__ = handler
        compat.HANDLERS[mid0] = searched


def _wrap_ml_result(compat):
    """v16 adds fans / points after an ML match (win 100%, draw 50%, loss 0% of the difficulty's fans), but the
    GET_VSCOM_GAME_RESULT reply had no game_end_result.ml_event_match_result, so the game kept its old
    progress (fans, points, table) until the next GET_ML_EVENT_INFO. Add it, built like the episode reply."""
    mid0 = 'CMD_GET_VSCOM_GAME_RESULT'
    handler = compat.HANDLERS.get(mid0)
    if handler is not None and getattr(handler, '_efx_ml_result', False):
        return

    def resulted(self, previous, mid, req, _handler=handler):
        ml_game, gid = False, None
        try:
            # x27: the game's result request carries no match_category; recognise the ML match by its game id
            import efx_ml_event_v16 as v16
            active = v16.state(self.conn).get('active_match')
            gid = req.get('game_id') or ((req.get('match_result') or {}).get('game_id')
                                         if isinstance(req.get('match_result'), dict) else None)
            ml_game = (isinstance(active, dict) and gid is not None and active.get('game_id') == gid) or \
                req.get('match_category') in ('ML_EVENT', 'EVENT_ML')
        except Exception:
            _efx_dbg_exc('ml_result:detect')
        out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
        try:
            if (isinstance(out, dict) and out.get('result') == 'NOERR' and isinstance(req, dict)
                    and ml_game
                    and isinstance(out.get('game_end_result'), dict)
                    and 'ml_event_match_result' not in out['game_end_result']):
                team = compat._team(self, previous, dict(event_id=1030006))
                result = compat._match_result(team)
                try:   # x28: conditions of the next round, same as GET_ML_EVENT_INFO shows
                    import efx_ml_event_v16 as _v16
                    _state = _v16.state(self.conn)
                    _fix = ((team.get('ml_event_info') or {}).get('fixture'))
                    _rows = result.get('ml_event_player_update_info')
                    _ep_apply_conditions(_rows, _ep_conditions(_state, _fix))
                    _ep_round_conditions(self.conn, _state, _fix, _rows)
                except Exception:
                    _efx_dbg_exc('ml_result:condition')
                out['game_end_result']['ml_event_match_result'] = result
                fans = ((result.get('progress_info') or {}).get('fans_info') or {}).get('fans')
                _efx_dbg('ml_result', game_id=gid, fans=fans,
                         point=((result.get('progress_info') or {}).get('point_info') or {}).get('point'))
        except Exception:
            _efx_dbg_exc('ml_result')
        return out
    resulted._efx_ml_result = True
    resulted.__wrapped__ = handler
    compat.HANDLERS[mid0] = resulted


# x29: player profile, as Ziru 11.1.1 (29 Oct, ProfileStore): name check list, full avatar list (69 icons,
# 129 backgrounds), profile banners and titles (fame). Data: the CMD_GET_AVATAR_INFO_LIST / USER_BANNER_INFO_LIST /
# FAME_LIST responses of ziru_noland_v11.1.1.apk. Off: meta efx_profile = off.
EFX_PROFILE_DATA = (
    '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')
_EFX_PROFILE = []
PROFILE_MIDS = ('CMD_CHECK_STRING', 'CMD_GET_AVATAR_INFO_LIST', 'CMD_SET_AVATAR_INFO', 'CMD_GET_USER_BANNER_INFO_LIST',
                'CMD_SET_USER_BANNER_ID', 'CMD_GET_FAME_LIST', 'CMD_SET_USER_FAME')
FAME_NONE = {'fame_type': 'NONE_CATEGORY', 'fame_detail_type': 'NONE_DETAIL', 'fame_tiar': 0, 'fame_rank': 0,
             'fame_value': 0, 'is_limited': 'NO', 'fame_detail_short_str': '', 'fame_season_str': '',
             'fame_ranking_index_str': '', 'fame_limited_index': ''}


def _pf_data():
    if not _EFX_PROFILE:
        import base64, gzip
        _EFX_PROFILE.append(json.loads(gzip.decompress(base64.b64decode(''.join(EFX_PROFILE_DATA))).decode('utf-8')))
    return _EFX_PROFILE[0]


def _pf_on(conn):
    import club_store as store
    try:
        return store.get_meta(conn, 'efx_profile', '') != 'off'
    except Exception:
        return True


def _pf_meta(conn, key, default):
    import club_store as store
    try:
        value = json.loads(store.get_meta(conn, key, '') or 'null')
    except Exception:
        value = None
    return value if isinstance(value, type(default)) and not isinstance(value, bool) else copy.deepcopy(default)


def _pf_save(conn, key, value):
    import club_store as store
    store.set_meta(conn, key, json.dumps(value))
    conn.commit()


def _pf_avatar_lists(conn):
    """Owned avatar ids = the native login's ids + the Ziru 11.1.1 list (account_state accepts owned ids only)."""
    import account_state as acc
    d = _pf_data()
    for meta, rows, field in ((acc.AVATAR_ICONS, d['avatar_icon_list'], 'player_id'),
                              (acc.AVATAR_BACKGROUNDS, d['avatar_bg_list'], 'background_id')):
        have = [v for v in _pf_meta(conn, meta, []) if type(v) is int]
        seen = set(have)
        add = [r[field] for r in rows if type(r.get(field)) is int and r[field] not in seen]
        if add:
            _pf_save(conn, meta, have + add)


def _pf_extend_login(resp):
    d = _pf_data()
    for key, rows, field in (('avatar_icon_info_id_list', d['avatar_icon_list'], 'player_id'),
                             ('avatar_bg_info_id_list', d['avatar_bg_list'], 'background_id')):
        if isinstance(resp.get(key), list):
            seen = set(v for v in resp[key] if type(v) is int)
            resp[key] = list(resp[key]) + [r[field] for r in rows if r[field] not in seen]
    have = resp.get('user_banner_id_list') if isinstance(resp.get('user_banner_id_list'), list) else []
    seen = set(r.get('unique_id') for r in have if isinstance(r, dict))
    resp['user_banner_id_list'] = list(have) + [copy.deepcopy(r['banner_info']['banner_id'])
                                                for r in d['user_banner_detail_info_list']
                                                if r['banner_info']['banner_id']['unique_id'] not in seen]


def _pf_banner_ids():
    return [r['banner_info']['banner_id']['unique_id'] for r in _pf_data()['user_banner_detail_info_list']]


def _pf_find_banner(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ('msgid', 'rqid', 'user_id'):
                continue
            if (k == 'unique_id' or 'banner' in k) and type(v) is int:
                return v
            if isinstance(v, (dict, list)):
                found = _pf_find_banner(v)
                if found is not None:
                    return found
    elif isinstance(node, list):
        for v in node:
            found = _pf_find_banner(v)
            if found is not None:
                return found
    return None


def _pf_fames(conn):
    stored = _pf_meta(conn, 'efx_fame', {})
    if not stored:
        return None
    return [copy.deepcopy(stored.get(str(i)) if isinstance(stored.get(str(i)), dict) else FAME_NONE) for i in (1, 2, 3)]


def _pf_decorate(conn, value):
    if not isinstance(value, dict) or not _pf_on(conn):
        return value
    banner = _pf_meta(conn, 'efx_banner', 0)
    if banner > 0:
        value['user_banner'] = {'banner_id': {'unique_id': banner}, 'is_valid': 'YES'}
    fames = _pf_fames(conn)
    if fames:
        value['fameIdList'] = fames
    return value


def _pf_handle(logic, base, mid, req):
    conn = logic.conn
    d = _pf_data()
    if mid == 'CMD_CHECK_STRING':
        # The name box waits for verified_str_list (Ziru checkString); without it a new name never gets accepted.
        out = base()
        if isinstance(out, dict) and out.get('result', 'NOERR') == 'NOERR' and isinstance(req.get('str_list'), list):
            out['verified_str_list'] = list(req['str_list'])
        _efx_dbg('profile', action='check_string', strings=len(req.get('str_list') or []),
                 result=out.get('result') if isinstance(out, dict) else None)
        return out
    if mid in ('CMD_GET_AVATAR_INFO_LIST', 'CMD_SET_AVATAR_INFO'):
        _pf_avatar_lists(conn)
        out = base()
        if not isinstance(out, dict) or out.get('result') != 'NOERR':
            _efx_dbg('profile', action=mid, result=out.get('result') if isinstance(out, dict) else None,
                     request=_efx_clean(req))
            return out
        icons = {r['player_id']: r for r in d['avatar_icon_list']}
        bgs = {r['background_id']: r for r in d['avatar_bg_list']}
        if mid == 'CMD_GET_AVATAR_INFO_LIST':
            for key, table, field in (('avatar_icon_list', icons, 'player_id'), ('avatar_bg_list', bgs, 'background_id')):
                for row in out.get(key) or []:
                    src = table.get(row.get(field)) if isinstance(row, dict) else None
                    if src:
                        row.update({k: copy.deepcopy(v) for k, v in src.items() if k != field})
            _efx_dbg('profile', action='avatar_list', icons=len(out.get('avatar_icon_list') or []),
                     backgrounds=len(out.get('avatar_bg_list') or []))
            return out
        import account_state as acc
        avatar = acc._saved(conn, 'avatar', {})
        icon, bg = icons.get(avatar.get('player_id')), bgs.get(avatar.get('background_id'))
        changed = False
        if icon and avatar.get('special_id') != icon.get('special_id', 0):
            avatar['special_id'] = icon.get('special_id', 0)
            avatar['material_key_player'] = icon.get('material_key_player', 'MATERIAL_KEY_NONE')
            changed = True
        if bg and avatar.get('special_id_background') != bg.get('special_id', 0):
            avatar['special_id_background'] = bg.get('special_id', 0)
            avatar['material_key_background'] = bg.get('material_key_background', 'MATERIAL_KEY_NONE')
            changed = True
        if changed:
            _pf_save(conn, 'avatar', avatar)
        out['avatar_info'] = copy.deepcopy(avatar)
        if 'avatar' in out:
            out['avatar'] = copy.deepcopy(avatar)
        _efx_dbg('profile', action='avatar', player_id=avatar.get('player_id'),
                 background_id=avatar.get('background_id'))
        return out
    if mid == 'CMD_GET_USER_BANNER_INFO_LIST':
        out = base()
        if isinstance(out, dict) and out.get('result', 'NOERR') == 'NOERR':
            out['user_banner_detail_info_list'] = copy.deepcopy(d['user_banner_detail_info_list'])
            out['result'] = 'NOERR'
        return out
    if mid == 'CMD_SET_USER_BANNER_ID':
        out = base()
        if not isinstance(out, dict):
            return out
        banner = _pf_find_banner(req)
        if banner in _pf_banner_ids():
            _pf_save(conn, 'efx_banner', banner)
        else:
            banner = _pf_meta(conn, 'efx_banner', 0) or 1
        out = dict(out, result='NOERR')
        out['result_user_banner_info'] = {'banner_id': {'unique_id': banner}, 'is_valid': 'YES'}
        out.setdefault('achievement_notification', [])
        _efx_dbg('profile', action='banner', banner=banner)
        return out
    if mid == 'CMD_GET_FAME_LIST':
        out = base()
        if isinstance(out, dict) and out.get('result', 'NOERR') == 'NOERR':
            out['fame_list'] = copy.deepcopy(d['fame_list'])
            out['fame_limited_list'] = copy.deepcopy(d['fame_limited_list'])
            out['result'] = 'NOERR'
        return out
    if mid == 'CMD_SET_USER_FAME':
        out = base()
        index = req.get('index')
        if not isinstance(out, dict) or type(index) is not int or not 1 <= index <= 3:
            return out
        src = req.get('fame_id') if isinstance(req.get('fame_id'), dict) else req
        want = (src.get('fame_type', 'NONE_CATEGORY'), src.get('fame_detail_type', 'NONE_DETAIL'), src.get('fame_tiar', 0))
        pool = d['fame_limited_list'] if src.get('is_limited') == 'YES' else d['fame_list']
        fame = next((copy.deepcopy(r['fame_id']) for r in pool if isinstance(r.get('fame_id'), dict) and
                     (r['fame_id'].get('fame_type'), r['fame_id'].get('fame_detail_type'),
                      r['fame_id'].get('fame_tiar')) == want), None)
        stored = _pf_meta(conn, 'efx_fame', {})
        stored[str(index)] = fame or dict(FAME_NONE)
        _pf_save(conn, 'efx_fame', stored)
        out = dict(out, result='NOERR')
        out['fameIdList'] = _pf_fames(conn)
        _efx_dbg('profile', action='fame', index=index, fame='%s/%s/%s' % want, found=fame is not None)
        return out
    return base()


def _wrap_profile(compat):
    import account_state as acc
    if not getattr(acc.apply, '_efx_profile', False):
        apply0 = acc.apply

        def apply(conn, resp, mid, req, _orig=apply0):
            on = False
            try:
                on = isinstance(resp, dict) and _pf_on(conn)
                if on and mid == 'CMD_LOGIN' and resp.get('result', 'NOERR') == 'NOERR':
                    _pf_extend_login(resp)
            except Exception:
                _efx_dbg_exc('profile:login')
            out = _orig(conn, resp, mid, req)
            try:
                if on and mid == 'CMD_GET_MAINMENU_INFO' and isinstance(resp.get('fameIdList'), list):
                    fames = _pf_fames(conn)
                    if fames:
                        resp['fameIdList'] = fames
            except Exception:
                _efx_dbg_exc('profile:mainmenu')
            return out
        apply._efx_profile = True
        apply.__wrapped__ = apply0
        acc.apply = apply
    if not getattr(acc._present, '_efx_profile', False):
        present0 = acc._present

        def present(conn, value, _orig=present0):
            _orig(conn, value)
            try:
                _pf_decorate(conn, value)
            except Exception:
                _efx_dbg_exc('profile:present')
        present._efx_profile = True
        present.__wrapped__ = present0
        acc._present = present
    if not getattr(acc._profile, '_efx_profile', False):
        profile0 = acc._profile

        def profile(conn, _orig=profile0):
            out = _orig(conn)
            try:
                _pf_decorate(conn, out)
            except Exception:
                _efx_dbg_exc('profile:detail')
            return out
        profile._efx_profile = True
        profile.__wrapped__ = profile0
        acc._profile = profile
    for mid in PROFILE_MIDS:
        handler = compat.HANDLERS.get(mid)
        if handler is not None and getattr(handler, '_efx_profile', False):
            continue

        def profiled(self, previous, mid, req, _handler=handler):
            def base():
                return _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
            try:
                if not _pf_on(self.conn):
                    return base()
            except Exception:
                return base()
            try:
                return _pf_handle(self, base, mid, req)
            except Exception:
                _efx_dbg_exc('profile:' + mid)
                return base()
        profiled._efx_profile = True
        profiled.__wrapped__ = handler
        compat.HANDLERS[mid] = profiled


# x30: Ziru 11.1.1 content Efootxi lacks (ziru_noland_v11.1.1.apk, 29 Oct): 5 point-tour events + the Championship
# Club Event (3 rounds), the strip shop, favourite player, season record / eFootball League page, and the small
# account replies Ziru answers (event user check, age kind, manner warning, standard draft list). Off: efx_ziru = off.
EFX_ZIRU_DATA = (
    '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')
_EFX_ZIRU = []
ZIRU_FILL_MIDS = ('CMD_GET_EVENT_COMPE_INFO', 'CMD_ENTER_EVENT_COMPE', 'CMD_CHECK_EVENT_COMPE_USER', 'CMD_GET_ASSET_SHOP_LIST',
                  'CMD_GET_LEAGUE_INFO', 'CMD_GET_SEASON_RECORD', 'CMD_GET_KID_USER_AGE_KIND', 'CMD_GET_MANNER_WARN',
                  'CMD_GET_MYCLUB_STANDARD_DRAFT_LIST')
ZIRU_MIDS = ZIRU_FILL_MIDS + ('CMD_SET_EVENT_ENTER', 'CMD_SET_FAVORITE_PLAYER')
ZIRU_LIST_MIDS = ('CMD_GET_EVENT_LIST_AND_LOG', 'CMD_GET_EVENT_LIST_AND_INFO')


def _zr_data():
    if not _EFX_ZIRU:
        import base64, gzip
        _EFX_ZIRU.append(json.loads(gzip.decompress(base64.b64decode(''.join(EFX_ZIRU_DATA))).decode('utf-8')))
    return _EFX_ZIRU[0]


def _zr_on(conn):
    import club_store as store
    try:
        return store.get_meta(conn, 'efx_ziru', '') != 'off'
    except Exception:
        return True


def _zr_event_ids():
    d = _zr_data()
    return {e['event_id'] for e in d['events']['event_list'] + d['compe_events']['event_list']}


def _zr_entered(conn):
    return [v for v in _pf_meta(conn, 'efx_ziru_entered', []) if type(v) is int]


def _zr_enter_reply(event_id, select_team):
    d = _zr_data()
    tpl = d['enter'].get(str(event_id)) or d['enter'].get('10897')
    out = copy.deepcopy(tpl)
    log = out.get('event_log')
    if isinstance(log, dict):
        log['event_id'] = event_id
        if select_team > 0:
            log['use_preset_team_id'] = select_team
    sq = out.get('special_dream_squad_data')
    if isinstance(sq, dict) and select_team > 0:
        sq['rental_team_id'] = select_team
    return out


def _zr_log(conn, event_id):
    """event_log_list entry: the entry reply's log once entered, else Ziru's list log (NO_ENTRY / ENTRY)."""
    d = _zr_data()
    if event_id in _zr_entered(conn):
        return copy.deepcopy(_zr_enter_reply(event_id, _zr_team_for_event(conn, event_id))['event_log'])
    for src in (d['events'], d['compe_events']):
        for log in src.get('event_log_list') or []:
            if isinstance(log, dict) and log.get('event_id') == event_id:
                return copy.deepcopy(log)
    return {'event_id': event_id, 'entry_status': 'NO_ENTRY'}


# x31b: Championship Club Event — the compe pages follow this save: the team picked for the compe, no foreign
# results, the rounds' own dates (as the rounds list), VS AI rounds (offline), short round names.
def _zr_compe_teams(conn):
    teams = _pf_meta(conn, 'efx_ziru_compe_team', {})
    return {k: v for k, v in teams.items() if type(v) is int and v > 0}


def _zr_save_compe_team(conn, compe, team):
    if type(compe) is int and compe > 0 and type(team) is int and team > 0:
        teams = _zr_compe_teams(conn)
        if teams.get(str(compe)) != team:
            teams[str(compe)] = team
            _pf_save(conn, 'efx_ziru_compe_team', teams)


def _zr_team_for_event(conn, event_id):
    teams = _zr_compe_teams(conn)
    for info in _zr_data()['compe_info'].get('info_list') or []:
        core = info.get('core_info') if isinstance(info, dict) else None
        if isinstance(core, dict) and event_id in (core.get('child_event_id_list') or []):
            return teams.get(str(info.get('event_compe_id')), 0)
    return 0


def _zr_round_row(row):
    for key in ('event_name', 'event_list_disp_name'):
        if isinstance(row.get(key), str):
            row[key] = row[key].replace('Club Event \u00b7 ', '').replace(' (Ziru)', '').strip()
    if row.get('is_vs_user') == 'YES':
        row['is_vs_user'] = 'NO'
    return row


def _zr_compe_fix(conn, mid, req, out):
    if not isinstance(out, dict):
        return
    if mid == 'CMD_ENTER_EVENT_COMPE':
        _zr_save_compe_team(conn, req.get('event_compe_id'), req.get('select_team_id'))
    teams = _zr_compe_teams(conn)
    infos = list(out.get('info_list') or []) + [out.get('event_compe_info')]
    for info in infos:
        detail = info.get('detail_info') if isinstance(info, dict) else None
        if not isinstance(detail, dict):
            continue
        for child in detail.get('chlid_event_detail_info') or []:
            if isinstance(child, dict):
                child.update(event_start_time=1700000000, event_end_time=1999999999)
                if child.get('is_vs_user') == 'YES':
                    child['is_vs_user'] = 'NO'
                name = child.get('event_name')
                if isinstance(name, str) and name.startswith('Round '):
                    child['event_name'] = 'V\u00f2ng ' + name[6:]
    logs = list(out.get('log_list') or []) + [out.get('event_compe_log')]
    fixed = []
    for log in logs:
        detail = log.get('detail_log') if isinstance(log, dict) else None
        if not isinstance(detail, dict):
            continue
        team = teams.get(str(log.get('event_compe_id')), 0)
        if team:
            detail['selected_team_id'] = team
        else:
            team = detail.get('selected_team_id', 0)  # x37: keep the cup gateway's (iOS auto) team
        detail.update(game_result_list=[], top_scorer_gameplayer_id=[], top_scorer_myclub_gameplayer=[],
                      top_scorer_goals=0, progress_match_count=0)
        fixed.append((log.get('event_compe_id'), team))
    _efx_dbg('ziru', action='compe', msgid=mid, teams=fixed)


def _zr_fill(out, tpl):
    if isinstance(out, dict) and out.get('result', 'NOERR') == 'NOERR':
        for k, v in tpl.items():
            if k not in out or out[k] in (None, [], {}, ''):
                out[k] = copy.deepcopy(v)
        out['result'] = 'NOERR'
    return out


def _zr_handle(logic, base, mid, req):
    conn = logic.conn
    d = _zr_data()
    if mid == 'CMD_SET_EVENT_ENTER':
        eid = req.get('event_id')
        if type(eid) is not int or eid not in _zr_event_ids():
            return base()
        out = base()
        team = req.get('select_team_id') if type(req.get('select_team_id')) is int else 0
        reply = _zr_enter_reply(eid, team)
        if isinstance(out, dict):
            for k in ('rqid', 'msgid'):
                if k in out:
                    reply[k] = out[k]
        reply.setdefault('msgid', mid)
        reply.setdefault('rqid', req.get('rqid'))
        reply['result'] = 'NOERR'
        entered = _zr_entered(conn)
        if eid not in entered:
            _pf_save(conn, 'efx_ziru_entered', entered + [eid])
        try:
            _zr_save_compe_team(conn, req.get('event_compe_id'), team)
        except Exception:
            _efx_dbg_exc('ziru:compe_team')
        _efx_dbg('ziru', action='enter', event_id=eid, team=team, base=out.get('result') if isinstance(out, dict) else None)
        return reply
    if mid == 'CMD_SET_FAVORITE_PLAYER':
        import club_store as store
        out = base()
        ids = req.get('gameplayer_id') if isinstance(req.get('gameplayer_id'), list) else []
        keep, players = [], []
        for g in ids[:3]:
            if not isinstance(g, dict) or type(g.get('id')) is not int:
                continue
            p = store.player_by_key(conn, g['id'], g.get('serial') if type(g.get('serial')) is int else None)
            if p:
                keep.append({'id': g['id'], 'serial': g.get('serial', 0)})
                players.append(store.wire_player(p, 'login'))
        _pf_save(conn, 'efx_favorite', keep)
        out = dict(out) if isinstance(out, dict) else {'msgid': mid, 'rqid': req.get('rqid')}
        out['result_favorite_player'] = players
        out.setdefault('achievement_notification', [])
        out['result'] = 'NOERR'
        _efx_dbg('ziru', action='favorite', players=len(players))
        return out
    tpl = {'CMD_GET_EVENT_COMPE_INFO': d['compe_info'], 'CMD_ENTER_EVENT_COMPE': d['compe_enter'],
           'CMD_GET_ASSET_SHOP_LIST': d['asset_shop'], 'CMD_GET_LEAGUE_INFO': d['league'],
           'CMD_GET_SEASON_RECORD': d['season_record']}.get(mid) or d['fill'].get(mid)
    out = base()
    out = _zr_fill(out, tpl) if tpl else out
    if mid in ('CMD_GET_EVENT_COMPE_INFO', 'CMD_ENTER_EVENT_COMPE'):
        try:
            _zr_compe_fix(conn, mid, req, out)
        except Exception:
            _efx_dbg_exc('ziru:compe')
    return out


def _zr_favorites(conn):
    import club_store as store
    out = []
    for g in _pf_meta(conn, 'efx_favorite', []):
        if isinstance(g, dict) and type(g.get('id')) is int:
            p = store.player_by_key(conn, g['id'], g.get('serial') if type(g.get('serial')) is int else None)
            if p:
                out.append(store.wire_player(p, 'login'))
    return out


def _zr_event_list(conn, request, out):
    """After the iOS bridge (which serves its own event template): add Ziru's events, or answer the Club Event
    rounds list (the client asks with event_id = [round ids], as Ziru's ziruPatchEventList)."""
    d = _zr_data()
    wanted = request.get('event_id') if isinstance(request, dict) else None
    if isinstance(wanted, list) and wanted and all(type(v) is int for v in wanted) and set(wanted) & _zr_event_ids():
        rows = [_zr_round_row(copy.deepcopy(e)) for e in d['compe_events']['event_list'] if e['event_id'] in wanted]
        out['event_list'] = rows
        out['event_log_list'] = [_zr_log(conn, e['event_id']) for e in rows]
        out['event_num'] = len(rows)
        for k in ('default_member', 'sp_rate_list', 'cpu_level_rate_list', 'result_rate_list'):
            if k not in out and k in d['compe_events']:
                out[k] = copy.deepcopy(d['compe_events'][k])
        return rows
    have = {e.get('event_id') for e in out.get('event_list') or [] if isinstance(e, dict)}
    rows = [copy.deepcopy(e) for e in d['events']['event_list'] if e['event_id'] not in have]
    if not rows:
        return []
    out.setdefault('event_list', []).extend(rows)
    logs = out.setdefault('event_log_list', [])
    logged = {l.get('event_id') for l in logs if isinstance(l, dict)}
    logs.extend(_zr_log(conn, e['event_id']) for e in rows if e['event_id'] not in logged)
    out['event_num'] = len(out['event_list'])
    return rows


def _wrap_ziru_adapter():
    import sys as _sys
    mod = next((m for m in list(_sys.modules.values())
                if getattr(m, '_adapt_ios_response', None) is not None and hasattr(m, '_gateway')), None)
    if mod is None or getattr(mod._adapt_ios_response, '_efx_ziru', False):
        return
    original = mod._adapt_ios_response

    def adapted(request, resp):
        out = original(request, resp)
        try:
            mid = (out.get('msgid') if isinstance(out, dict) else None) or \
                  (request.get('msgid') if isinstance(request, dict) else None)
            logic = getattr(mod._gateway, '_logic', None)
            conn = getattr(logic, 'conn', None)
            if conn is None or not isinstance(out, dict) or out.get('result', 'NOERR') != 'NOERR' or not _zr_on(conn):
                return out
            if mid in ZIRU_LIST_MIDS:
                rows = _zr_event_list(conn, request, out)
                import club_store as store
                if rows and store.get_meta(conn, 'efx_weather', '') != 'off':
                    _weather_apply(conn, rows, 'ziru|' + mid)
            elif mid == 'CMD_GET_MAINMENU_MATCH_CREATIVE_INFO' and isinstance(out.get('event_info_list'), list):
                have = {p.get('event_banner') for p in out['event_info_list'] if isinstance(p, dict)}
                out['event_info_list'].extend(copy.deepcopy(p) for p in _zr_data()['panels']
                                              if p.get('event_banner') not in have)
        except Exception:
            _efx_dbg_exc('ziru:adapter')
        return out
    adapted._efx_ziru = True
    adapted.__wrapped__ = original
    mod._adapt_ios_response = adapted


def _wrap_ziru(compat):
    import account_state as acc
    if not getattr(acc.user_detail, '_efx_ziru', False):
        detail0 = acc.user_detail

        def user_detail(conn, req, resp, _orig=detail0):
            out = _orig(conn, req, resp)
            try:
                if _zr_on(conn) and acc._own_target(conn, req) and isinstance(out.get('user_detail_info'), dict):
                    fav = _zr_favorites(conn)
                    if fav:
                        out['user_detail_info']['favorite_player'] = fav
            except Exception:
                _efx_dbg_exc('ziru:favorite')
            return out
        user_detail._efx_ziru = True
        user_detail.__wrapped__ = detail0
        acc.user_detail = user_detail
    for mid in ZIRU_MIDS:
        handler = compat.HANDLERS.get(mid)
        if handler is not None and getattr(handler, '_efx_ziru', False):
            continue

        def zirued(self, previous, mid, req, _handler=handler):
            def base():
                return _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
            try:
                if not _zr_on(self.conn):
                    return base()
            except Exception:
                return base()
            try:
                return _zr_handle(self, base, mid, req)
            except Exception:
                _efx_dbg_exc('ziru:' + mid)
                return base()
        zirued._efx_ziru = True
        zirued.__wrapped__ = handler
        compat.HANDLERS[mid] = zirued
    try:
        _wrap_ziru_adapter()
    except Exception:
        _efx_dbg_exc('ziru:adapter_install')


# x31: the division the player really is in (AI division, ai_division.state), not Ziru's template division 10:
# profile "Cao nhất (VS AI / PvP)" (user_detail_info.league_info) and the eFootball League page (CMD_GET_LEAGUE_INFO).
def _rk_state(conn):
    import ai_division
    return ai_division.state(conn)


def _rk_detail(conn, detail):
    s = _rk_state(conn)
    best = int(s.get('best') or s.get('division') or 10)
    info = detail.get('league_info') if isinstance(detail.get('league_info'), dict) else {}
    info.update(is_already_join_vscom_league='YES', best_division_vscom_league=best, best_rank_vscom_league=0,
                is_already_join_pvp_league='YES', best_division_pvp_league=best, best_rank_pvp_league=0)
    detail['league_info'] = info
    return best


def _wrap_rank(compat):
    import account_state as acc
    if not getattr(acc.user_detail, '_efx_rank', False):
        detail0 = acc.user_detail

        def user_detail(conn, req, resp, _orig=detail0):
            out = _orig(conn, req, resp)
            try:
                if acc._own_target(conn, req) and isinstance(out.get('user_detail_info'), dict):
                    _rk_detail(conn, out['user_detail_info'])
            except Exception:
                _efx_dbg_exc('rank:detail')
            return out
        user_detail._efx_rank = True
        user_detail.__wrapped__ = detail0
        acc.user_detail = user_detail
    mid = 'CMD_GET_LEAGUE_INFO'
    handler = compat.HANDLERS.get(mid)
    if handler is not None and getattr(handler, '_efx_rank', False):
        return

    def ranked(self, previous, mid, req, _handler=handler):
        out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
        try:
            if isinstance(out, dict) and isinstance(out.get('league_info'), dict):
                import ai_division
                s = _rk_state(self.conn)
                out['league_info'] = ai_division.view(out['league_info'], s)
                _efx_dbg('rank', division=s.get('division'), best=s.get('best'))
        except Exception:
            _efx_dbg_exc('rank:league')
        return out
    ranked._efx_rank = True
    ranked.__wrapped__ = handler
    compat.HANDLERS[mid] = ranked


# x32b: the 16-team cup is built from a native vs-AI "custom team" event (22047, emblem team 6057), whose flags make the
# client ask for a base team ("Chon lai Doi Co ban") before the first match. Use the main squad like C1 / World Cup.
CUP_TEAM_FLAGS = dict(is_vsai_custom_team='NO', is_vsai_gameplan_disp='NO', vsai_team_id_for_emblem=0,
                      is_limit_control_style='NO')


def _cup_team_flags(event):
    if isinstance(event, dict):
        event.update(CUP_TEAM_FLAGS)
    return event


def _wrap_cup_team(compat):
    import efx_cup16 as cup
    if getattr(cup._event, '_efx_cup_team', False):
        return
    event0 = cup._event

    def _event(source, _orig=event0):
        return _cup_team_flags(_orig(source))
    _event._efx_cup_team = True
    _event.__wrapped__ = event0
    cup._event = _event
    if isinstance(cup._cache.get('event'), dict):
        _cup_team_flags(cup._cache['event'])


# x32b: the ML team sent to the game lists every owned ML player (squad + reserves). v16's _native_team listed the
# squad only, so after a 22-23 man squad was saved the reserves vanished from the club after a restart.
def _wrap_ml_reserves(compat):
    import efx_ml_event_v16 as v16
    if getattr(v16._native_team, '_efx_reserves', False):
        return
    team0 = v16._native_team

    def _native_team(conn, s, *args, _orig=team0, **kwargs):
        team = _orig(conn, s, *args, **kwargs)
        try:
            rows = team.get('player_list') if isinstance(team, dict) else None
            if isinstance(rows, list) and isinstance(s, dict):
                have = set()
                for row in rows:
                    ident = compat._ident(row.get('gameplayer') if isinstance(row, dict) else None)
                    if ident:
                        have.add((ident['id'], ident['serial']))
                condition = rows[0].get('condition', 'CONDITION_NORMAL') if rows and isinstance(rows[0], dict) \
                    else 'CONDITION_NORMAL'
                added = 0
                for player in s.get('ml_players') or []:
                    ident = compat._ident(player)
                    if not ident or (ident['id'], ident['serial']) in have or not isinstance(player, dict):
                        continue
                    have.add((ident['id'], ident['serial']))
                    rows.append(dict(gameplayer={k: copy.deepcopy(v) for k, v in player.items() if not k.startswith('_')},
                                     stamina=100, condition=condition,
                                     sell_point=int(getattr(v16, 'PLAYER_SELL_POINT', 50)), episode_effect_info=[]))
                    added += 1
                if added:
                    _efx_dbg('ml_reserves', squad=len(rows) - added, reserves=added)
        except Exception:
            _efx_dbg_exc('ml:reserves')
        return team
    _native_team._efx_reserves = True
    _native_team.__wrapped__ = team0
    v16._native_team = _native_team


# x32b: the 16-team cup is built from a native vs-AI "custom team" event (22047, emblem team 6057), whose flags make the
# client ask for a base team ("Chon lai Doi Co ban") before the first match. x32c: also not a custom-team event (a
# CHALLENGE custom team needs a base / rental team, the cup has none) -> the cup plays with the main squad.
CUP_TEAM_FLAGS = dict(is_custom_team='NO', is_vsai_custom_team='NO', is_vsai_gameplan_disp='NO', vsai_team_id_for_emblem=0,
                      is_limit_control_style='NO')


def _cup_team_flags(event):
    if isinstance(event, dict):
        event.update(CUP_TEAM_FLAGS)
    return event


def _wrap_cup_team(compat):
    import efx_cup16 as cup
    if getattr(cup._event, '_efx_cup_team', False):
        return
    event0 = cup._event

    def _event(source, _orig=event0):
        return _cup_team_flags(_orig(source))
    _event._efx_cup_team = True
    _event.__wrapped__ = event0
    cup._event = _event
    if isinstance(cup._cache.get('event'), dict):
        _cup_team_flags(cup._cache['event'])


def _wrap_ml_sell(compat):
    """x27: x20 allows 40 ML players but the squad (line-up + bench) holds 23; v16 sells only squad members
    ("player is not in ML squad"). Sell the others the same way: drop the player, add v16's sell price."""
    mid0 = 'CMD_SELL_ML_EVENT_PLAYER'
    handler = compat.HANDLERS.get(mid0)
    if handler is not None and getattr(handler, '_efx_sell', False):
        return

    def sold(self, previous, mid, req, _handler=handler):
        out = _handler(self, previous, mid, req) if _handler is not None else previous(self, mid, req)
        if isinstance(out, dict) and out.get('result') == 'NOERR':
            return out
        try:
            import efx_ml_event_v16 as v16
            import club_store as store
            ids = req.get('gameplayer_id_list') if isinstance(req, dict) else None
            ident = compat._ident(ids if ids else req)
            if not ident:
                return out
            key = (ident['id'], ident['serial'])
            state = v16.state(self.conn)
            if key in v16.locked_player_ids(state):
                _efx_dbg('sell', step='locked', player=ident)
                return out
            if v16.squad_contains(state, ident):
                _efx_dbg('sell', step='v16_error', player=ident, reply=out)
                return out
            players = state.get('ml_players') or []
            keep = [p for p in players if (compat._ident(p) or {}) != ident]
            if len(keep) == len(players):
                _efx_dbg('sell', step='not_owned', player=ident)
                return out
            price = int(getattr(v16, 'PLAYER_SELL_POINT', 50))
            state['ml_players'] = keep
            state['point'] = int(state.get('point') or 0) + price
            state.setdefault('purchases', []).append(dict(kind='sell', id=key[0], serial=key[1], price=price, at=store.now()))
            v16.save(self.conn, state)
            _efx_dbg('sell', step='reserve_sold', player=ident, point=state['point'])
            reply = dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), ml_event_info=v16.wire_state(state),
                         point=state['point'], sell_point=price, gain_point=price)
            try:
                reply['ml_event_team'] = v16._native_team(self.conn, state)
            except Exception:
                _efx_dbg_exc('sell:team')
            return reply
        except Exception:
            _efx_dbg_exc('sell')
            return out
    sold._efx_sell = True
    sold.__wrapped__ = handler
    compat.HANDLERS[mid0] = sold


def wrap_ml_market():
    import efx_ml_event_v16 as v16
    import efx_ml_compat as compat
    if getattr(v16.MAX_SQUAD_PLAYERS, '__index__', None) and v16.MAX_SQUAD_PLAYERS < ML_SQUAD_MAX:
        v16.MAX_SQUAD_PLAYERS = ML_SQUAD_MAX
    for mid in ('CMD_GET_ML_EVENT_INFO', 'CMD_CREATE_ML_EVENT_SQUAD', 'CMD_SEND_ML_EVENT_RESTART',
                'CMD_BUY_ML_EVENT_MARKET_PLAYER'):
        handler = compat.HANDLERS.get(mid)
        if handler is None or getattr(handler, '_efx_points', False):
            continue

        def wrapped(self, previous, mid, req, _handler=handler):
            if mid == 'CMD_BUY_ML_EVENT_MARKET_PLAYER':
                try:
                    _ml_start_points(self.conn)
                except Exception:
                    pass
            out = _handler(self, previous, mid, req)
            if mid != 'CMD_BUY_ML_EVENT_MARKET_PLAYER' and isinstance(out, dict) and out.get('result') == 'NOERR':
                try:
                    point = _ml_start_points(self.conn)
                    info = out.get('ml_event_info')
                    if point is not None and isinstance(info, dict) and 'point' in info:
                        info['point'] = point
                except Exception:
                    pass
            return out
        wrapped._efx_points = True
        wrapped.__wrapped__ = handler
        compat.HANDLERS[mid] = wrapped
    for mid in ('CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST', 'CMD_GET_ML_EVENT_MARKET_FREE_PLAYERLIST'):
        handler = compat.HANDLERS.get(mid)
        if handler is None or getattr(handler, '_efx_market', False):
            continue

        def listed(self, previous, mid, req, _handler=handler):
            out = _handler(self, previous, mid, req)
            try:
                rows = out.get('gameplayer_list') if isinstance(out, dict) else None
                if out.get('result') == 'NOERR' and isinstance(rows, list):
                    state = v16.state(self.conn)
                    keep = []
                    for row in rows:
                        info = row.get('player_info') if isinstance(row, dict) else None
                        ident = info.get('gameplayer_id') if isinstance(info, dict) else None
                        if isinstance(ident, dict) and v16.squad_contains(state, ident):
                            continue
                        keep.append(row)
                    gone = len(rows) - len(keep)
                    if gone:
                        out['gameplayer_list'] = keep
                        if isinstance(out.get('gameplayer_list_total'), int):
                            out['gameplayer_list_total'] = max(0, out['gameplayer_list_total'] - gone)
            except Exception:
                pass
            return out
        listed._efx_market = True
        listed.__wrapped__ = handler
        compat.HANDLERS[mid] = listed
    handler = compat.HANDLERS.get('CMD_SET_EVENT_ENTER')
    if handler is not None and not getattr(handler, '_efx_entry_log', False):
        def entered(self, previous, mid, req, _handler=handler):
            out = _handler(self, previous, mid, req)
            try:
                if (isinstance(out, dict) and out.get('result') == 'NOERR' and req.get('event_id') == ML_EVENT_ID
                        and not isinstance(out.get('event_log'), dict)):
                    out['event_log'] = _ml_entry_log(self, req)
            except Exception:
                pass
            return out
        entered._efx_entry_log = True
        entered.__wrapped__ = handler
        compat.HANDLERS['CMD_SET_EVENT_ENTER'] = entered
    try:
        _wrap_ml_level(compat)
    except Exception:
        _efx_dbg_exc('install:ml_level')
    try:
        _wrap_cup16(compat)
    except Exception:
        _efx_dbg_exc('install:cup16')
    try:
        _wrap_weather(compat)
    except Exception:
        _efx_dbg_exc('install:weather')
    try:
        _wrap_ml_episodes(compat)
    except Exception:
        _efx_dbg_exc('install:episodes')
    for _wrap in (_wrap_ml_careerplan, _wrap_ml_market_search, _wrap_ml_result, _wrap_ml_sell, _wrap_profile, _wrap_ziru, _wrap_rank, _wrap_ml_reserves, _wrap_cup_team):
        try:
            _wrap(compat)
        except Exception:
            _efx_dbg_exc('install:' + _wrap.__name__)
    _efx_install_report(compat)

BUFF_META = 'efx_buff'


def buff_enabled(target, bundle=None):
    """x37 single build: Buff is a switch in the EFX tool (meta efx_buff = on/off), no longer a separate IPA.
    Unset -> keep what this save already has (a save from the old Buff IPA stays buffed), new save -> Gốc."""
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    if bundle is not None and not (Path(bundle) / 'legend_cards_buffed.json').is_file():
        return False
    try:
        with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as connection:
            row = connection.execute('SELECT value FROM meta WHERE key=?', (BUFF_META,)).fetchone()
            if row:
                return row[0] == 'on'
            if connection.execute('SELECT 1 FROM meta WHERE key=?', (POWER_RESTORED,)).fetchone():
                return False
            return bool(connection.execute('SELECT 1 FROM meta WHERE key=?', (POWER_REVISION,)).fetchone())
    except Exception:
        return False


def set_buff(target, bundle, on):
    """Switch Buff on/off now (definitions + owned copies, training and level kept) and remember it."""
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)')
        connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (BUFF_META, 'on' if on else 'off'))
        connection.commit()
    return install_legends(target, bundle)


def install_legends(target, bundle):
    """Add the custom legend cards (data in legend_cards.json) and their own pool.

    Incremental and idempotent: cards missing from the account are added on any
    later start too; existing pools, owned cards and receipts are untouched. The
    pool is a finite box: each card once, no repeats; the native reset refills it.
    """
    # Buff switch (24 Oct): legend_cards_buffed.json present in the bundle -> buffed stats for every card
    # (balance_power + the buffed legend definitions); file removed -> original stats (restore_power +
    # legend_cards.json). Both directions keep owned cards' level and training.
    try:
        _allow_reviewed_extras(bundle)
    except Exception:
        pass
    buffed = buff_enabled(target, bundle)
    cards = json.loads((Path(bundle) / ('legend_cards_buffed.json' if buffed else 'legend_cards.json'))
                       .read_text(encoding='utf-8'))
    _extend_legends(cards)
    database = Path(target) / 'outputs/efootball/local-club.sqlite3'
    with sqlite3.connect(database.as_uri() + '?mode=rw', uri=True) as connection:
        moved = _move_legend_ids(connection)
        try:
            extra = _install_extra_cards(connection, bundle)
        except Exception as error:
            extra = {'error': repr(error)}
        try:
            extra = {'v17': extra, 'v21': _install_extra_cards_v21(connection, bundle)}
        except Exception as error:
            extra = {'v17': extra, 'v21_error': repr(error)}
        try:
            extra['ziru'] = _install_extra_cards_ziru(connection, bundle)
        except Exception as error:
            extra['ziru_error'] = repr(error)
        power = balance_power(connection, cards) if buffed else restore_power(connection)
        updated = _refresh_legend_stats(connection, cards)
        repaired = _repair_panel_skills(connection)
        developed = develop_owned_legends(connection)
        finite = _finite_legend_box(connection)
        have = {r[0] for r in connection.execute('SELECT card_id FROM managed_members WHERE agent_id=?', (LEGENDS_AGENT,))}
        if set(cards) <= have and connection.execute('SELECT 1 FROM agents WHERE agent_id=?', (LEGENDS_AGENT,)).fetchone():
            return {'already_applied': True, 'cards': len(have), 'stats_updated': updated, 'developed': developed, 'moved': moved, 'power': power, 'finite': finite, 'extra': extra, 'panel_skill_repair': repaired}
        backup = database.with_name('before-efootxi-legends.sqlite3')
        if not backup.exists():
            with sqlite3.connect(backup) as destination:
                connection.backup(destination)
        def meta(key, default):
            row = connection.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default
        template = connection.execute('SELECT json FROM agents WHERE agent_id=?', (LEGENDS_AGENT,)).fetchone() or \
            connection.execute('SELECT json FROM agents WHERE agent_id=91000').fetchone() or \
            connection.execute('SELECT json FROM agents ORDER BY agent_id LIMIT 1').fetchone()
        if template is None:
            raise ValueError('no agent template')
        with connection:
            added = []
            for cid, card in cards.items():
                if connection.execute('SELECT 1 FROM managed_cards WHERE card_id=?', (cid,)).fetchone():
                    continue
                connection.execute('INSERT INTO managed_cards VALUES(?,?,?,?,?,?)',
                    (cid, LEGENDS_REVISION + ':' + cid, json.dumps(card['payload'], ensure_ascii=False),
                     card['kind'], None, json.dumps({'source': LEGENDS_REVISION, 'name': card['label']})))
                added.append(cid)
            members = sorted(have | set(cards), key=int)
            counts = [0] * 5
            for cid in members:
                payload = json.loads(connection.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()[0])
                counts[int(payload.get('default_rarity', 4)) - 1] += 1
            agent = json.loads(template[0])
            agent.update(agent_id=LEGENDS_AGENT, title=LABELS[LEGENDS_AGENT], player_list_total=len(members),
                         base_player_count=counts, remaining_player_count=list(counts),
                         pickup_list=[], banner_a_pickup_list=[], banner_c_pickup_list=[], pickup_cardtype_list=[],
                         can_reset='YES', expiration_date=2147483647, start_date=0)
            agent.setdefault('acquired_list', [])
            connection.execute('INSERT OR REPLACE INTO agents VALUES(?,?)', (LEGENDS_AGENT, json.dumps(agent, ensure_ascii=False)))
            connection.execute('INSERT OR REPLACE INTO managed_agents VALUES(?,?,1,0,?)',
                               (LEGENDS_AGENT, LABELS[LEGENDS_AGENT], 'LEAGUE_POSITION'))
            connection.executemany('INSERT OR IGNORE INTO managed_members VALUES(?,?,1)',
                                   [(LEGENDS_AGENT, cid) for cid in members])
            active = meta('league_position_agent_ids', [])
            if LEGENDS_AGENT not in active:
                active.insert(1 if active else 0, LEGENDS_AGENT)
            prices = meta('agent_price_list', [])
            if not any(p.get('agent_id') == LEGENDS_AGENT for p in prices):
                source = next((p for p in prices if p.get('price_list')), None)
                if source is None:
                    raise ValueError('no agent price template')
                price = copy.deepcopy(source)
                price.update(agent_id=LEGENDS_AGENT, discount_limit_count=0, discount_use_count=0)
                prices.append(price)
            result = {'cards': members, 'added': added, 'agent_id': LEGENDS_AGENT, 'power': power, 'extra': extra}
            for key, value in (('league_position_agent_ids', active), ('agent_price_list', prices),
                               (LEGENDS_REVISION, result)):
                connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps(value)))
        return result



def _extend_legends(cards):
    """Cards added to legend_cards.json later (DIY cards from tools/diy) are legends too: skipped by the power
    balance, developed when owned, shown with their class. Fixed lists stay authoritative for older cards."""
    global LEGEND_IDS
    ids = set(LEGEND_IDS)
    for cid, card in cards.items():
        x = int(cid)
        if x in ids:
            continue
        ids.add(x)
        cls = (x >> 40) & 0xff
        LEGEND_CLASSES.setdefault(x, ('LEGENDARY', cls) if card.get('kind') == 'Legendary' else ('EPIC', cls))
    LEGEND_IDS = tuple(sorted(ids))



def _repair_panel_skills(connection):
    """EFX panel edits from before 25 Oct 14:30 could give a card more than 10 skills; the game then shows none."""
    try:
        import efootxi_panel_ios as panel
    except Exception as error:
        return {'error': repr(error)}
    fixed = []
    with connection:
        for pid, serial, raw in connection.execute(
                "SELECT id,serial,json FROM gameplayers WHERE json LIKE '%_efootxi_extra_skills%'").fetchall():
            player = json.loads(raw)
            if panel.repair_skill_overflow(player):
                connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                                   (json.dumps(player, ensure_ascii=False), pid, serial))
                fixed.append([pid, serial])
    return fixed


LEGENDS_FINITE = 'efootxi-legends-finite-v1'


def _finite_legend_box(connection):
    """One-time switch of the legend pool to a finite box (no replacement). Cards the
    account already owns count as drawn, so the box only holds new cards. Idempotent."""
    if connection.execute('SELECT 1 FROM meta WHERE key=?', (LEGENDS_FINITE,)).fetchone():
        return None
    if not connection.execute('SELECT 1 FROM managed_agents WHERE agent_id=?', (LEGENDS_AGENT,)).fetchone():
        return None
    with connection:
        connection.execute('CREATE TABLE IF NOT EXISTS managed_consumed('
                           'agent_id INTEGER NOT NULL,card_id TEXT NOT NULL,PRIMARY KEY(agent_id,card_id))')
        connection.execute('UPDATE managed_agents SET replacement=0 WHERE agent_id=?', (LEGENDS_AGENT,))
        members = [r[0] for r in connection.execute('SELECT card_id FROM managed_members WHERE agent_id=?', (LEGENDS_AGENT,))]
        owned = [c for c in members if connection.execute('SELECT 1 FROM gameplayers WHERE id=? LIMIT 1', (int(c),)).fetchone()]
        connection.executemany('INSERT OR IGNORE INTO managed_consumed VALUES(?,?)', [(LEGENDS_AGENT, c) for c in owned])
        result = {'members': len(members), 'already_owned': len(owned)}
        connection.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (LEGENDS_FINITE, json.dumps(result)))
    return result


LEGEND_AFFILIATION = ('initial_base_team_id', 'initial_base_national_team_id')


def _refresh_legend_boosters(connection, cid, old, new):
    """Sync shipped innate boosters while retaining crafted additional slots."""
    initial = new.get('initial_booster_id_list')
    if (not isinstance(initial, list) or len(initial) != 3
            or type(initial[0]) is not int or initial[0] <= 0):
        return None

    def slots(values):
        result = list(values)
        result[144] = initial[0]
        for slot in (1, 2):
            if result[144 + slot] in (0, 136):
                result[144 + slot] = initial[slot]
        return result

    changed = 0
    with connection:
        managed = copy.deepcopy(old)
        managed['initial_booster_id_list'] = list(initial)
        if isinstance(managed.get('parameters'), list) and len(managed['parameters']) == 147:
            managed['parameters'][144:147] = new['parameters'][144:147]
        if managed != old:
            connection.execute('UPDATE managed_cards SET payload=? WHERE card_id=?',
                               (json.dumps(managed, ensure_ascii=False), cid))
            old.clear(); old.update(managed)
            changed += 1
        for serial, raw in connection.execute('SELECT serial,json FROM gameplayers WHERE id=?', (int(cid),)).fetchall():
            player = json.loads(raw)
            before = copy.deepcopy(player)
            player['initial_booster_id_list'] = list(initial)
            for key in ('parameters', '_careerplan_base_parameters'):
                values = player.get(key)
                if isinstance(values, list) and len(values) == 147:
                    player[key] = slots(values)
            if player == before:
                continue
            connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                               (json.dumps(player, ensure_ascii=False), int(cid), serial))
            changed += 1
    return changed


def _refresh_legend_stats(connection, cards):
    """Bring stored legend definitions and owned copies up to the shipped parameters.

    Owned copies receive the per-parameter difference between the old and the new
    definition, so trained points, level and boosters survive. Idempotent.
    """
    changed = {}
    for cid, card in cards.items():
        row = connection.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
        if not row:
            continue
        old = json.loads(row[0]); new = card['payload']
        boosters = _refresh_legend_boosters(connection, cid, old, new)
        if boosters:
            changed[cid + ':boosters'] = boosters
        # Club emblem (affiliation) follows the shipped definition, for the pool card and owned copies.
        affil = {k: new[k] for k in LEGEND_AFFILIATION if k in new}
        if any(old.get(k) != v for k, v in affil.items()):
            with connection:
                old.update(affil)
                connection.execute('UPDATE managed_cards SET payload=? WHERE card_id=?',
                                   (json.dumps(old, ensure_ascii=False), cid))
                for serial, raw in connection.execute('SELECT serial,json FROM gameplayers WHERE id=?', (int(cid),)).fetchall():
                    player = json.loads(raw)
                    if all(player.get(k) == v for k, v in affil.items()):
                        continue
                    player.update(affil)
                    connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                                       (json.dumps(player, ensure_ascii=False), int(cid), serial))
            changed.setdefault(cid + ':club', affil.get('initial_base_team_id'))
        a, b = old.get('parameters') or [], new.get('parameters') or []
        if len(a) != 147 or len(b) != 147 or a == b:
            continue
        delta = [y - x for x, y in zip(a, b)]
        with connection:
            connection.execute('UPDATE managed_cards SET payload=? WHERE card_id=?',
                               (json.dumps(new, ensure_ascii=False), cid))
            owned = 0
            for serial, raw in connection.execute('SELECT serial,json FROM gameplayers WHERE id=?', (int(cid),)).fetchall():
                player = json.loads(raw); params = list(player.get('parameters') or [])
                if len(params) != 147:
                    continue
                for i in list(range(14, 41)) + [46, 47, 48]:
                    if delta[i]:
                        params[i] = max(0, min(127, params[i] + delta[i]))
                player['parameters'] = params
                base = player.get('_careerplan_base_parameters')
                if isinstance(base, list) and len(base) == 147:
                    for i in list(range(14, 41)) + [46, 47, 48]:
                        if delta[i]:
                            base[i] = max(0, min(127, base[i] + delta[i]))
                for key in ('_overall', '_skills'):
                    if key in new:
                        player[key] = new[key]
                connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                                   (json.dumps(player, ensure_ascii=False), int(cid), serial))
                owned += 1
        changed[cid] = owned
    return changed


LEGEND_IDS = (89136409121480, 89136418985301, 88046292734664, 88046292753409, 89136409088426, 89136409128927,
              # 73efootball V16 legends-v10: Henry Epic, C. Ronaldo x2, Pogba, Robben, Lewandowski, Neymar, Ramos, Wu Lei
              89136409140225, 89136409140226, 89136409140227, 89136409140229, 89136409140230, 89136409123906,
              580542676376992, 89136409091233, 89136418985309,
              # v1.4.0 DIY Big Time legends
              89064468641700, 89138019701162, 89138019736642, 89138019956641, 89138019956642,
              89138019956741, 89138019956841, 89138019957041, 89327535389177, 89327803698671, 90133915245911,
              # 73efootball V17 legends-v10 Big Time: De Bruyne, Van Dijk, Modric, Di Maria, Maradona, Materazzi
              89136409128283, 89136409128744, 89136409118002, 89136409121010, 652277757119983, 650979871619204)


def _develop(player):
    """Full development the way the gateway's own gifts are built (player_migration.prepare_gift):
    level training to the cap, the native recommended allocation of 2 points per level,
    the untouched base kept in _careerplan_base_parameters. Returns (player, spent) or None."""
    import copy as _copy
    import player_training, recommended_allocation
    info = player.get('level_info') or {}
    cap = info.get('level_limit')
    params = player.get('parameters') or []
    if info.get('level') != 1 or type(cap) is not int or cap <= 1 or len(params) != 147:
        return None
    out = _copy.deepcopy(player)
    curve = player_training.level_curve(out)
    out, _, _, _ = player_training.train(out, sum(curve[2:]))
    base = list(out['parameters']); budget = 2 * (cap - 1)
    params, spent = recommended_allocation.apply_to_parameters(base, base[0], budget)
    if sum(spent.values()) > budget:
        return None
    out['parameters'] = params
    out['_careerplan_base_parameters'] = base
    out['_level_training_curve'] = curve
    out['_efootxi_allocation_policy'] = recommended_allocation.POLICY
    out['level_info']['customize_point'] = budget - sum(spent.values())
    return out, spent


def develop_owned_legends(connection, keys=None):
    """Develop owned level-1 legend copies (all, or the given (id, serial) keys). Idempotent:
    a copy above level 1 or with its own careerplan journal is never touched."""
    import club_store as store
    marks = ','.join('?' * len(LEGEND_IDS))
    rows = connection.execute('SELECT id,serial,json FROM gameplayers WHERE id IN (%s)' % marks, LEGEND_IDS).fetchall()
    done = []
    for pid, serial, raw in rows:
        if keys is not None and (pid, serial) not in keys:
            continue
        if connection.execute('SELECT 1 FROM careerplan WHERE id=? AND serial=? LIMIT 1', (pid, serial)).fetchone():
            continue
        result = _develop(json.loads(raw))
        if result is None:
            continue
        player, spent = result
        own = not connection.in_transaction
        if own:
            connection.execute('BEGIN IMMEDIATE')
        try:
            connection.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                               (json.dumps(player, ensure_ascii=False), pid, serial))
            for group, points in spent.items():
                if points:
                    store.record_careerplan(connection, pid, serial, group, points)
            if own:
                connection.commit()
        except BaseException:
            if own:
                connection.rollback()
            raise
        done.append([pid, serial, player['level_info']['level']])
    return done


def wrap_legend_draws():
    """New legend draws arrive fully developed (the drawn list is re-read after development)."""
    import managed_card_pool, club_store as store
    original = getattr(managed_card_pool.draw_and_grant, '__wrapped__', managed_card_pool.draw_and_grant)
    def draw_and_grant(conn, agent_id, count, **kwargs):
        drawn = original(conn, agent_id, count, **kwargs)
        keys = {(p['gameplayer_id']['id'], p['gameplayer_id']['serial']) for p in drawn
                if p.get('gameplayer_id', {}).get('id') in LEGEND_IDS}
        if not keys:
            return drawn
        develop_owned_legends(conn, keys)
        return [store.player_by_key(conn, p['gameplayer_id']['id'], p['gameplayer_id']['serial']) or p for p in drawn]
    draw_and_grant.__wrapped__ = original
    managed_card_pool.draw_and_grant = draw_and_grant
    try:
        wrap_hidden_covers()
    except Exception:
        pass
    try:
        wrap_ml_market()
    except Exception:
        pass
    try:
        wrap_ai_dribbling()
    except Exception:
        pass
    try:
        wrap_coach_teams()
    except Exception:
        pass


# AI opponents dribble with more variety: attacking cards served to the AI get the native dribbling
# skill flags (scissors, roulette, cut behind, sole control, double touch, edge turn, momentum
# dribbling), and the AI division plays its attack one level above its defence. Only the served
# opponent changes; the user's own cards and the division's defending level stay as they were.
AI_DRIBBLE_FLAGS = {70, 72, 74, 102, 107, 108, 116}       # player_skills.PARAMETER_BY_SKILL indices
AI_DRIBBLE_MID = {74, 102, 107}
AI_ATTACK_POSITIONS = range(6, 13)                       # LMF RMF AMF LWF RWF SS CF
AI_LEVELS = ('VERYEASY', 'EASY', 'NORMAL', 'HARD', 'VERYHARD', 'HARDEST', 'LEGEND')


def _ai_dribble(params):
    if not params or type(params[0]) is not int:
        return params
    flags = AI_DRIBBLE_FLAGS if params[0] in AI_ATTACK_POSITIONS else AI_DRIBBLE_MID if params[0] == 5 else ()
    out = list(params)
    for i in flags:
        if i < len(out) and out[i] == 0:
            out[i] = 1
    return out


def wrap_ai_dribbling():
    import opponent_squad, ai_division
    entry = getattr(opponent_squad.player_entry, '__wrapped__', opponent_squad.player_entry)
    def player_entry(*args, **kwargs):
        wire, substituted = entry(*args, **kwargs)
        wire['parameters'] = _ai_dribble(wire.get('parameters') or [])
        return wire, substituted
    player_entry.__wrapped__ = entry
    opponent_squad.player_entry = player_entry
    view = getattr(ai_division.view, '__wrapped__', ai_division.view)
    def division_view(*args, **kwargs):
        v = view(*args, **kwargs)
        info = v.get('com_level_info') if isinstance(v, dict) else None
        if isinstance(info, dict) and info.get('offense_com_level') in AI_LEVELS:
            i = AI_LEVELS.index(info['offense_com_level'])
            info['offense_com_level'] = AI_LEVELS[min(i + 1, len(AI_LEVELS) - 1)]
        return v
    division_view.__wrapped__ = view
    ai_division.view = division_view


LEGEND_CLASSES = {89136409121480: ('EPIC', 81), 89136418985301: ('EPIC', 81),
                  88046292734664: ('LEGENDARY', 80), 88046292753409: ('LEGENDARY', 80),
                  89136409088426: ('EPIC', 81), 89136409128927: ('EPIC', 81),
                  89136409140225: ('LEGENDARY', 80),
                  **{i: ('EPIC', 81) for i in (89136409140226, 89136409140227, 89136409140229, 89136409140230,
                                                89136409123906, 580542676376992, 89136409091233, 89136418985309,
                                                # v1.4.0 DIY Big Time
                                                89064468641700, 89138019701162, 89138019736642, 89138019956641,
                                                89138019956642, 89138019956741, 89138019956841, 89138019957041,
                                                89327535389177, 89327803698671, 90133915245911,
                                                # 73efootball V17
                                                89136409128283, 89136409128744, 89136409118002, 89136409121010,
                                                652277757119983)},
                  650979871619204: ('LEGENDARY', 80)}


# Coach emblem: the game draws a coach's club logo from initial_base_team_id, which the coach
# payloads carry as 0. Team.bin (dt870) names each team's current manager (row +0 = coach id,
# +12 = team id); coaches who manage a team get that team. Coaches without a current team in the
# game data (legend / manager-pack / free coaches) stay without a club logo, as in the game data.
COACH_TEAMS_PACKED = ('8:5675;26:122;79:168;127:6081;135:126;273:131;279:191;290:226;309:2391;352:158;436:234;503:139;1350:1264;1362:1979;100180:156;100197:1700;100249:155;100528:149;100656:1976;100693:5028;100803:151;100899:5844;100936:2380;100962:146;100969:5394;101207:132;101228:1219;101243:171;101251:147;101256:190;101299:130;101351:1985;101371:1881;101375:2365;101383:165;101428:153;101521:163;101550:166;101562:197;101566:2373;101592:5361;101616:144;101622:5829;101672:4175;101742:164;101779:5842;101813:6243;101838:5203;101860:152;101899:1221;101967:273;101975:5402;101999:1220;102027:1230;102070:1880;102080:108;102109:101;102134:154;102196:193;102297:1493;102314:121;102322:5401;102370:4101;102375:5820;102387:4948;102471:2625;102597:1945;102606:4082;102648:170;102664:5204;102761:100;102790:124;102805:5353;102809:150;102835:2383;102867:5354;102874:6087;102973:6041;103005:1995;103013:192;103040:162;103105:5821;103114:123;103134:2372;103135:160;103136:148;103165:5356;103325:128;103407:5962;103451:4219;103453:5403;103506:145;103575:1804;103581:5416;103602:333;103674:5404;103734:5202;103779:161;103810:5592;103817:119;103842:5395;103857:5317;103859:2387;103874:2388;103881:5600;103905:2621;103906:1974;104000:6200;104002:6207;104005:6203;104006:6204;104026:6092;104032:5723;104078:169;104079:4105;104080:167;104086:159;104096:4941;104121:1987;104129:1944;104141:6208;104171:6242;104210:1986;104224:5845;104225:1270;104231:157;104232:5633;104257:6201;104258:6205;104260:6112;104262:6113;104263:6295;104264:138;104280:5670;104282:1222;4194305:6;4194321:9;4194330:12;4194333:29;4194394:16;4194507:24;4194654:10;4194694:19;4294674:1031;4295031:51;4295122:5;4296111:50;4296437:5752;4296538:14;8388612:5912;8388620:1254;8388638:125;8388639:4237;8388658:107;8388660:172;8388666:1706;8388676:110;8388686:2459;8388693:5736;8388695:266;8388696:362;8388701:194;8388721:336;8388722:395;8388752:1244;8388768:2730;8388774:5454;8388778:1929;8388779:1927;8388780:1242;8388805:4147;8388848:211;8388854:217;8388863:4370;8388905:181;8388912:1936;8388914:2361;8388919:6271;8388923:6261;8388924:136;8388940:5046;8388941:4997;8388945:2657;8388969:1958;8388983:238;8388997:105;8389009:1248;8389015:2650;8389027:114;8389043:118;8389045:327;8389054:1957;8389106:2719;8389129:1255;8389477:5063;8389510:5064;8389511:5065;8389515:5067;8389824:5779;8389959:5741;8389967:4218;8389971:1207;8390810:5070;8390811:5071;8390812:5072;8390813:5073;8390814:5074;8390815:5075;8390816:5076;8390818:6260;8390819:5077;8390820:5078;8390821:5079;8390822:5080;8390823:5081;8390824:5082;8390826:204;8390827:5604;8390836:5605;8390837:5606;8390839:5607;8390841:5608;8390842:5609;8390843:5610;8390844:5611;8390848:5612;8390849:5613;8390850:5614;8390857:268;8390859:2188;8390890:6267;8390898:232;8390899:4140;8390906:6272;8390952:2643;8390954:5397;8390955:5965;8390960:1935;8390971:394;8390975:210;8390981:5319;8390991:2465;8390998:5983;8390999:5984;8391007:5229;8391011:4968;8391014:246;8391017:2616;8391025:5911;8391036:5086;8391041:319;8391042:253;8391052:5971;8391062:5235;8391072:4252;8391089:2450;8391091:1989;8391092:2460;8391105:129;8391106:184;8391146:5139;8391147:5142;8391152:4200;8391153:127;8391156:349;8391159:5768;8391185:1996;8391189:5145;8391215:185;8391219:328;8391252:5652;8391256:5433;8391262:225;8391277:2452;8391285:5048;8391288:227;8391291:5989;8391292:5990;8391293:5991;8391294:5992;8391295:5993;8391296:5994;8391297:5995;8391298:5996;8391299:5997;8391300:5998;8391301:5999;8391302:6000;8391303:6001;8391304:6002;8391305:6003;8391306:6004;8391307:6005;8391308:6006;8391309:6007;8391310:6008;8391311:6009;8391312:6010;8391314:6011;8391315:6012;8391316:6013;8391317:6014;8391318:6015;8391319:6016;8391320:6017;8391321:6018;8391322:6019;8391323:6020;8391324:6021;8391325:6022;8391326:6023;8391327:6024;8391328:6025;8391329:6026;8391330:5985;8391331:6027;8391332:6028;8391333:6029;8391334:6030;8391335:6031;8391336:6032;8391337:6033;8391338:6034;8392608:6035;8392610:6120;8392613:2614;8392636:231;8392638:1600;8392639:5954;8392651:2468;8392655:5973;8392715:6119;8488609:6057;8488610:6058;8488611:6059;8488612:6060;8488613:6089;8488614:6090;8488694:436;8488733:5878;8488738:2506;8488740:1933;8488742:5010;8488746:2451;8488748:4225;8488752:4145;8488766:414;8488776:250;8488777:255;8488784:177;8488802:117;8488810:5422;8488824:179;8488825:4914;8488843:176;8488845:109;8488903:415;8488909:2538;8488920:5832;8488923:2709;8488954:4229;8488963:2536;8488983:6069;8489038:5659;8489106:5370;8489118:4377;8489126:364;8489129:4234;8489132:1250;8489133:137;8489144:4272;8489157:2699;8489184:5980;8489185:259;8489202:387;8489206:1330;8489304:6266;8489317:1258;8489325:5061;8489328:1245;8489352:113;8489372:370;8489373:263;8489379:120;8489443:407;8489444:4192;8489447:5143;8489461:1241;8489462:5137;8489493:4220;8489509:1937;8489524:2454;8489527:218;8489548:2453;8489561:116;8489605:4162;8489620:4194;8489625:4372;8489649:4152;8489653:337;8489680:363;8489682:104;8489686:269;8489689:4164;8489707:2726;8489710:2546;8489715:219;8489722:4988;8489740:1930;8489757:1247;8489759:1926;8489822:5207;8489837:5915;8489899:2070;8489901:1195;8489919:1832;8489938:388;8489975:1956;8490072:281;8490110:1955;8490131:1950;8490154:2071;8490159:265;8490160:2195;8490178:244;8490185:357;8490206:4141;8490207:4183;8490218:5685;8490225:221;8490241:345;8490278:2210;8490279:2653;8490337:6209;8490338:6210;8490339:6211;8490340:6212;8490341:6213;8490342:6214;8490343:6216;8490344:6217;8490357:5210;8490376:1327;8490391:203;8490396:5767;8490402:1765;8490409:264;8490429:4148;8490497:383;8490502:2192;8490506:2553;8490560:398;8490571:359;8490588:1238;8490604:103;8490614:2707;8490618:4964;8490638:4308;8490668:2545;8490702:378;8490708:346;8490793:1197;8490799:379;8490835:208;8490843:1922;8490848:2717;8490857:5738;8490868:5366;8490872:111;8490880:274;8490969:4211;8491014:2209;8491018:180;8491019:4160;8491029:196;8491030:4071;8491033:389;8491034:258;8491039:1196;8491095:4163;8491105:4155;8491106:4165;8491132:282;8491149:420;8491151:5807;8491200:5737;8491204:2009;8491212:351;8491218:4260;8491221:102;8491229:6067;8491235:173;8491245:106;8491247:4379;8491259:2727;8491262:4965;8491270:1249;8491276:4161;8491307:5794;8491309:5776;8491310:5801;8491313:1252;8491316:5804;8491324:5778;8491325:5788;8491347:2548;8491349:2541;8491355:5798;8491375:247;8491394:5217;8491410:361;8491463:2722;8491468:202;8491513:1256;8491554:4302;8491573:1243;8491576:2019;8491596:396;8491597:1257;8491609:5972;8491617:2654;8491641:386;8491650:186;8491672:323;8491693:5373;8491696:2010;8491699:245;8491725:4166;8491728:320;8491734:2193;8491738:413;8491748:1237;8491754:4228;8491760:1760;8491765:4154;8491793:5800;8491796:261;8491825:216;8491826:195;8491852:4247;8491885:235;8491935:4153;8491941:403;8491950:4241;8491954:1919;8491978:1931;8491998:366;8492014:5787;8492019:5208;8492025:1200;8492035:279;8492036:5918;8492051:200;8492052:199;8492053:5967;8492058:2067;8492063:4108;8492070:382;8492099:2191;8492103:2208;8492124:267;8492125:4151;8492127:5742;8492137:5795;8492144:5835;8492152:2523;8492159:4995;8492170:4365;8492184:5802;8492190:174;8492205:377;8492209:344;8492211:4937;8492225:5739;8492236:1208;8492270:5833;8492271:201;8492274:418;8492283:1775;8492284:2320;8492290:5220;8492309:112;8492316:5740;8492330:5923;8492336:4174;8492347:5803;8492373:5786;8492374:4213;8492383:5099;8492386:5913;8492389:1236;8492401:6091;8492403:338;8492410:5780;8492411:1589;8492426:352;8492437:1782;8492445:6084;8492446:215;8492447:5194;8492462:5895;8492464:212;8492472:399;8492481:4201;8492512:251;8492524:5221;8492530:5657;8492532:256;8492548:4180;8492550:4123;8492552:213;8492554:5783;8492555:5237;8492560:4276;8492562:4230;8492565:4206;8492575:6257;8492581:6215;8492583:2069;8492584:4395;8492590:5371;8492611:6206;8492620:207;8492625:4233;8492630:260;8492632:5793;8492642:2551;8492643:1909;8492644:205;8492645:5644;8492659:5903;8492664:4150;8492670:6259;8492673:4158;8492674:178;8492678:5135;8492680:5924;8492681:242;8492682:5914;8492689:2544;8492707:5782;8492709:5785;8492710:4157;8492724:5062;8492746:6269;8492748:1246;8492752:1239;8492757:4156;8492764:6202;8492767:4232;8492772:1328;8492774:243;8492781:5224;8492783:4159;8492785:4249;8492786:317;8492789:2066;8492798:412;8492801:237;8492804:6263;8492807:6264;8492809:6268;8492810:4146;8492811:5226;8492813:5225;8492815:4212;8492819:4962;8492821:2187;8492822:4938;8492823:240;8492824:1362;8492825:2517;8492829:1329;8492835:5195;8492836:5624;8492860:5191;8492864:2194;8492869:1240;8492874:2651;8492876:2285;8492882:6270;8492883:182;8492884:6258;8492885:6265;8492887:6262;8492891:2013;8492907:6274;8492908:6275;8492909:6276;8492910:1228;8492911:2284;12582950:55;12582955:57;12582959:34;12582963:45;12582980:40;12582993:1013;12583004:39;12583008:1059;12583031:26;12583037:56;12583052:8;12583053:1040;12583119:1032;12583184:2;12583196:1174;12583211:1026;12583235:1058;12583256:53;12583308:49;12583382:42;12583401:31;12583407:52;12584132:54;12682923:59;12682924:1002;12682925:1029;12682926:1041;12682928:1055;12682929:1081;12682930:1087;12682931:1166;12682932:1167;12682933:1169;12682935:1172;12682936:1173;12682937:1177;12682938:1178;12682939:1179;12682940:1182;12682941:1183;12682942:5439;12682944:5743;12682945:5746;12682946:5747;12682947:5751;12682948:5753;12682949:5754;12682950:5757;12682951:5760;12682952:5761;12682953:5762;12682954:5764;12682955:5976;12682956:6121;12682957:6122;12682958:6123;12682959:6124;12682960:6125;12682961:6126;12682962:6127;12682963:6128;12682964:6129;12682965:6130;12682966:6131;12682967:6132;12682968:6133;12682969:6134;12682970:6135;12682971:6136;12682972:6137;12682973:6138;12682974:6139;12682975:6140;12682976:6141;12682977:6142;12682978:6143;12682979:6144;12682980:6145;12682981:6146;12682982:6147;12682983:6148;12682984:6149;12682985:6150;12682986:6151;12682987:6152;12682988:6153;12682989:6154;12682990:6155;12682991:6156;12682992:6157;12682993:6158;12682994:6159;12682996:6161;12682997:6162;12682999:6163;12683000:6164;12683001:6165;12683003:6167;12683004:6168;12683005:6169;12683006:6170;12683007:6171;12683008:6172;12683010:6174;12683011:6175;12683012:6176;12683013:6177;12683014:6178;12683015:6179;12683016:6180;12683017:6181;12683019:6183;12683020:6184;12683021:6185;12683022:6186;12683023:6187;12683024:6188;12683107:1184;12683110:6160;12683146:1083;12683153:41;12683157:33;12683190:1168;12683201:48;12683317:43;12683350:5748;12683372:3;12683569:30;12683648:47;12683718:1010;12683767:37;12683773:1015;12683898:1;12683988:1113;12684065:46;12684100:11;12684143:17;12684367:6065;12684369:1550;12684403:5440;12684687:18;12684734:22;12684747:1164;12684796:23;12684881:1165;12685091:28;12685205:6062;12685406:1099;12685438:5763;12685588:1180;12685688:21;12685832:5750;12685937:38;12685939:5758;12686020:15;12686103:7;12686105:20;12686110:44;12686114:1141;12686115:35;12686402:1012;12686496:5744;12686497:5759;12686520:1051;12686522:1044;12686571:1067;12686572:6052;12686592:1011;12686660:6063;12686662:6061;12686663:1022;12686664:4;12686666:5988;12686667:5745;12686668:1128;12686797:1175;12686799:1181;12686800:5986;12686801:5756;12686802:6051;12686803:1171;12686804:5755;12686805:5987;12686806:1176;12686953:6064;12686956:36;12686971:6173;12686972:6182;12686973:6166;12686974:1046;12686975:1170;12687022:27;12687023:1551;12687024:5749;12687026:1129;12687079:13;12687082:32;16777220:22296;16777261:20478;16777331:22708;16777423:18288;16777518:18961;16777528:21772;16777529:17872;16777568:16542;16877361:21771;16877396:16540;16877442:17730;16877656:20562;16877744:16533;16878033:17873;16878099:20560;16878178:16530;16878259:17719;16878319:20557;16878337:17733;16878680:16665;16878840:22498;16879513:17877;16879538:21785;16879603:21332;16879706:20551;16879730:18986;16879740:16666;16879755:21557;16880115:21337;16880350:18756;16880533:18964;16880576:22703;16880595:16679;16880643:16663;16880669:21787;16880857:21982;16880863:22155;16880994:22297;16881102:20554;16881145:22575;16881299:17734;16881312:21325;16881314:22579;16881447:16541;16881449:17960;16881450:21516;16881452:22702;16881454:21330;16881456:22707;16881459:17743;16881460:22709;16881461:21969;16881463:22493;16881470:22423;16881471:22424;16881500:22318;16881501:20499;16881502:22574;16881503:22420;16881504:20555;16881505:21329;16881506:21339;16881507:22320;16881508:22587;25169824:16543;25169827:17725;25169828:18951;25169830:20558;25169831:21338;25169833:21517;25169838:21778;25169839:21975;25169841:21983;25169842:22049;25169843:22060;25169845:22153;25169847:22157;25169848:22159;25169849:22259;25169850:22422;25169851:22425;25169859:22428;25169862:22573;25169863:22577;25169864:22580;54525990:49207;54526033:50165;54526075:49208;54526086:50184;54526292:50336;54526296:49205;54526447:49204;54626151:49206;54626758:49209;54626994:50174;54627137:50178;54627448:54902;54627497:50154;54629147:50162;54629337:54909;54629442:50164;54629632:50163;54629633:54903;88080431:81954;88080479:88069;88080525:82960;88080714:82961;88080730:88067;88180783:88041;88181239:81957;88182526:81952;88182677:87982;88183409:81958;88183587:81955;88183992:82971;88183994:82964;88184043:82987;88184132:87983;88184134:87981;88184270:81953;88184344:88047;88184349:88045;88184353:88059;88184424:83003;88184425:87984;88184426:88068;88184428:81956')
_COACH_TEAMS = None


def coach_team(coach_id):
    global _COACH_TEAMS
    if _COACH_TEAMS is None:
        _COACH_TEAMS = {int(k): int(v) for k, v in (x.split(':') for x in COACH_TEAMS_PACKED.split(';'))}
    if type(coach_id) is not int:
        return 0
    return _COACH_TEAMS.get(coach_id) or _COACH_TEAMS.get(coach_id & 0xFFFFFFF) or 0


def _with_team(coach):
    if isinstance(coach, dict) and not coach.get('initial_base_team_id'):
        team = coach_team((coach.get('coach_id') or {}).get('id') if isinstance(coach.get('coach_id'), dict)
                          else coach.get('coach_id'))
        if team:
            coach = dict(coach); coach['initial_base_team_id'] = team
    return coach


def wrap_coach_teams():
    import club_store
    original = getattr(club_store.coaches, '__wrapped__', club_store.coaches)
    def coaches(conn):
        return [_with_team(c) for c in original(conn)]
    coaches.__wrapped__ = original
    club_store.coaches = coaches
