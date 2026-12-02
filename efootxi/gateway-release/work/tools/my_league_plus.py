"""My League+ v2 (25 Oct): a Master League on top of the native My League screens.

* CPU squads: the client loads the unbuffed built-in team for a My League opponent. With `cpu_cards` the gateway
  serves the club's roster as cards instead (opponent_squad.build_team: buffed by the common formula in the Buff
  build, up to 10 skills), the same fields the VS COM opponent uses.
* CPU results from roster strength (best goalkeeper + best 10 outfield, native ratings), deterministic per
  season/fixture/pair so menu reads and the final commit agree.
* Season end: final table kept in a history, prize money by final position, promotion/relegation between the paired
  leagues of the game data (Ligue 1/2, J1/J2, MLS/USL), optional Super League of the 20 strongest clubs of the big
  European leagues for a domestic champion, optional automatic difficulty step after a title.
* Finance: money (EUR) instead of points. Match income, sponsor, prize money, cup prizes; wages of the registered
  squad (the My League game plan) paid per league match; contracts with an end season, renewals, sales, transfer
  offers from CPU clubs, purchases.
* World: CPU clubs buy and sell among themselves in two windows per season (mid-season, summer); their rosters,
  strengths and served squads follow the moves.
* Development by age at season end (young players grow, veterans decline), youth academy prospects every season.
* Cups: a domestic cup and, when qualified, a Champions League, single-leg knockout rounds inserted in the season
  schedule (playable in the native screens; a draw is decided by a penalty shoot-out). Cup rounds never count in
  the league table.
Everything lives in the my_league_state_v1 record (fields added, none renamed) and this module's own meta keys, so an
older save keeps working and the module can be removed without loss.
"""
from __future__ import annotations
import copy, hashlib, json, math
from collections import defaultdict
from pathlib import Path

import club_store as store
import ziru_data

SETTINGS_KEY = 'my_league_plus_settings_v1'
POINTS_KEY = 'my_league_plus_points_v1'          # v1 career points: converted once into money
CAREER_KEY = 'my_league_plus_career_v1'
PAIRS = {343: 122, 269: 266, 635: 603}          # lower division -> upper division (same country)
UPPER = {v: k for k, v in PAIRS.items()}
MOVE = 3                                          # clubs promoted / relegated
SUPER_SOURCES = (113, 116, 119, 122, 125, 128)    # England, Italy, Spain, France, Netherlands, Portugal
SUPER_SIZE = 20
LEVEL_STEPS = ('BEGINNER', 'AMATEUR', 'REGULAR', 'NORMAL', 'PROFESSIONAL', 'TOP_PLAYER', 'HARDEST')
DEFAULTS = dict(super_league=True, auto_level=False, realistic_results=True, cpu_cards=True, cups=True,
                finance=True, growth=True, ai_transfers=True, auto_renew=True)
START_MONEY = 60_000_000
POINT_VALUE = 10_000                              # one v1 career point
PRIZE = ((1, 30_000_000), (3, 18_000_000), (6, 10_000_000), (99, 5_000_000))
SPONSOR = 20_000_000
GATE = dict(WIN=600_000, DRAW=300_000, LOSE=150_000)
CUP = dict(cup=dict(name='Cúp quốc gia', round_prize=2_000_000, trophy=10_000_000),
           cl=dict(name='Champions League', round_prize=6_000_000, trophy=40_000_000))
ROUND_NAMES = {4: ('Vòng 1/8', 'Tứ kết', 'Bán kết', 'Chung kết'), 3: ('Tứ kết', 'Bán kết', 'Chung kết')}
CUP_AFTER = dict(cup={4: (.18, .42, .66, .9), 3: (.3, .6, .9)}, cl={4: (.28, .52, .76, 1.0), 3: (.4, .7, 1.0)})
AI_MOVES = 14                                     # CPU-to-CPU transfers per window
OFFERS_MAX = 3
ACADEMY_SIZE = 3
OUTFIELD = (14, 15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 34, 35, 36, 37, 38, 39, 40)
GOALKEEPER = (16, 29, 30, 31, 32, 38, 39, 40)
PHYSICAL = frozenset((34, 35, 36, 38, 39, 40))
STAT_MIN, STAT_MAX = 40, 120


def _u(*parts):
    """Deterministic uniform [0, 1) from the parts."""
    h = hashlib.sha256('|'.join(map(str, parts)).encode()).digest()
    return int.from_bytes(h[:6], 'big') / 2 ** 48


def _bundle(name):
    here = Path(__file__).resolve()
    for base in (here.parents[3], here.parents[3] / 'bridge', here.parent):
        f = base / name
        if f.is_file():
            return f
    return None


def buffed():
    return _bundle('legend_cards_buffed.json') is not None


# ---------------------------------------------------------------- settings
def settings(conn):
    try:
        saved = json.loads(store.get_meta(conn, SETTINGS_KEY, '{}') or '{}')
    except ValueError:
        saved = {}
    out = dict(DEFAULTS)
    out.update({k: bool(v) for k, v in saved.items() if k in DEFAULTS})
    return out


def set_settings(conn, values):
    cur = settings(conn)
    cur.update({k: bool(v) for k, v in (values or {}).items() if k in DEFAULTS})
    store.set_meta(conn, SETTINGS_KEY, json.dumps(cur))
    return cur


def cpu_cards(conn):
    return buffed() and settings(conn)['cpu_cards']


# ---------------------------------------------------------------- players, rosters, strength
_ML_DATA = None


def _ml():
    """efootxi/ml_players.json.gz: native rosters, decoded player rows and ages of the My League clubs."""
    global _ML_DATA
    try:
        import opponent_squad
        return opponent_squad._ml_data()
    except AttributeError:                 # an older opponent_squad.py: read the file here
        if _ML_DATA is None:
            import gzip
            f = _bundle('ml_players.json.gz')
            _ML_DATA = json.loads(gzip.decompress(f.read_bytes())) if f else {}
        return _ML_DATA


_RATING: dict = {}


def player_rating(pid):
    """Native rating of a roster player (unbuffed row; only compared with other roster players)."""
    pid = int(pid)
    r = _RATING.get(pid)
    if r is None:
        params = (_ml().get('players') or {}).get(str(pid))
        r = 60
        if params:
            import native_overall
            try: r = int(native_overall.rating(params) or 60)
            except Exception: r = 60
        _RATING[pid] = r
    return r


def player_age(pid, default=26):
    return int((_ml().get('ages') or {}).get(str(int(pid) & 0xFFFFFFF), default))


def player_position(pid):
    params = (_ml().get('players') or {}).get(str(int(pid))) or [None]
    return params[0]


def base_roster(team):
    return [int(p) for p in (_ml().get('rosters') or {}).get(str(int(team))) or []]


_OVERRIDE: dict = {}       # world rosters of the bound save: {team: [pids]}


def bind(conn):
    """Load this save's CPU rosters (called by my_league.state on every request)."""
    global _OVERRIDE
    try:
        raw = store.get_meta(conn, CAREER_KEY, '')
        _OVERRIDE = ((json.loads(raw).get('world') or {}).get('rosters') or {}) if raw else {}
    except Exception:
        _OVERRIDE = {}


def roster(conn, team):
    if conn is not None:
        bind(conn)
    r = _OVERRIDE.get(str(int(team)))
    return [int(p) for p in r] if r is not None else base_roster(team)


_STRENGTH_JSON = None
_STRENGTH_CACHE: dict = {}


def roster_strength(pids):
    key = tuple(sorted(pids))
    if key in _STRENGTH_CACHE:
        return _STRENGTH_CACHE[key]
    gk = sorted((player_rating(p) for p in pids if player_position(p) == 0), reverse=True)[:1]
    field = sorted((player_rating(p) for p in pids if player_position(p) not in (0, None)), reverse=True)[:10]
    value = round(sum(gk + field) / len(gk + field), 1) if len(gk + field) >= 6 else None
    if len(_STRENGTH_CACHE) > 4000:
        _STRENGTH_CACHE.clear()
    _STRENGTH_CACHE[key] = value
    return value


def strength(team):
    global _STRENGTH_JSON
    team = int(team)
    r = _OVERRIDE.get(str(team))
    pids = [int(p) for p in r] if r is not None else base_roster(team)
    value = roster_strength(pids) if pids else None
    if value is not None:
        return value
    if _STRENGTH_JSON is None:
        f = _bundle('ml_team_strength.json')
        _STRENGTH_JSON = {int(k): float(v) for k, v in json.loads(f.read_text(encoding='utf-8'))['strength'].items()} if f else {}
    return _STRENGTH_JSON.get(team, 72.0)


def competition_teams(comp):
    comps = ziru_data.competition_registry().get('competitions') or {}
    row = comps.get(str(comp)) or {}
    return [int(t) for t in row.get('team_ids') or []]


def all_teams():
    comps = ziru_data.competition_registry().get('competitions') or {}
    return sorted({int(t) for c in comps.values() for t in c.get('team_ids') or []})


def competition_name(comp):
    return ((ziru_data.competition_registry().get('competitions') or {}).get(str(comp)) or {}).get('name') or str(comp)


# ---------------------------------------------------------------- money
def value(rating, age):
    r = int(rating or 60)
    v = 250_000 * 1.09 ** (r - 60)
    age = int(age or 26)
    f = 1.5 if age <= 21 else 1.25 if age <= 24 else 1.0 if age <= 28 else .8 if age <= 30 else .6 if age <= 32 else .4
    return int(round(max(100_000, v * f), -4))


def wage(v):
    return int(round(max(50_000, v * .12), -4))


def shown_rating(native):
    """A roster player's rating on the card scale of this build (the buff stretches it like every card)."""
    r = int(native or 60) + 8                     # developed to a Standard cap, as served
    if buffed() and r > 60:
        r = min(122, int(round(r + (r - 60) * (122 - 101) / (101 - 60))))
    return r


def tier(s):
    if not s:
        return 1.0
    if s.get('super_league'):
        return 1.5
    return 1.0 if s.get('competition_id') in SUPER_SOURCES else .6


def money_text(n):
    n = int(n); sign = '-' if n < 0 else ''; n = abs(n)
    return sign + ('€%.1fM' % (n / 1e6) if n >= 1_000_000 else '€%dK' % (n // 1000))


def career(conn):
    raw = store.get_meta(conn, CAREER_KEY, '')
    c = json.loads(raw) if raw else None
    if not isinstance(c, dict):
        try: old = int(store.get_meta(conn, POINTS_KEY, '0') or 0)
        except ValueError: old = 0
        c = dict(money=START_MONEY + old * POINT_VALUE, ledger=[], contracts={}, offers=[], academy={},
                 world=dict(moves=[], rosters={}), done=[], growth=[])
        if old:
            c['ledger'].append(dict(season=0, text='Đổi %d điểm sự nghiệp cũ' % old, amount=old * POINT_VALUE))
    for k, v in (('ledger', []), ('contracts', {}), ('offers', []), ('academy', {}), ('done', []), ('growth', [])):
        c.setdefault(k, copy.deepcopy(v))
    c.setdefault('world', {}).setdefault('moves', []); c['world'].setdefault('rosters', {})
    return c


def save_career(conn, c):
    del c['ledger'][:-80]; del c['done'][:-40]; del c['growth'][:-60]; del c['world']['moves'][:-200]
    store.set_meta(conn, CAREER_KEY, json.dumps(c, ensure_ascii=False))
    global _OVERRIDE
    _OVERRIDE = c['world']['rosters']


def book(c, season, text, amount):
    c['money'] = int(c['money'] + amount)
    c['ledger'].append(dict(season=season, text=text, amount=int(amount)))


# compat with v1 callers
def points(conn):
    return career(conn)['money']


def add_points(conn, n):
    c = career(conn); book(c, 0, 'Điều chỉnh', int(n) * POINT_VALUE); save_career(conn, c)
    return c['money']


def price(rating):
    return value(rating, 26)


# ---------------------------------------------------------------- registered squad and contracts
def _key(pid, serial):
    return '%d:%d' % (int(pid), int(serial))


def squad_keys(conn):
    """(id, serial) of the owned players in the My League game plan (else the main squad)."""
    import my_league as ML
    try:
        chosen = ML.selected_squad(conn, {})
    except Exception:
        return []
    out = []
    for slot in (chosen.get('squad_data') or {}).get('player_list') or []:
        g = slot.get('gameplayer_id') if isinstance(slot, dict) else None
        if isinstance(g, dict) and g.get('id') and store.player_by_key(conn, g['id'], g.get('serial')):
            k = (int(g['id']), int(g['serial']))
            if k not in out:
                out.append(k)
    return out


def card_age(card_id):
    try:
        import player_parameters
        d = player_parameters.card_details(int(card_id)) or {}
        if d.get('age'):
            return int(d['age'])
    except Exception:
        pass
    return player_age(card_id)


def rating_of(player):
    import native_overall
    try: return int(native_overall.rating((player or {}).get('parameters') or []) or 60)
    except Exception: return 60


def age_now(k, season):
    return int(k['age0']) + max(0, int(season) - int(k['season0']))


def ensure_contracts(conn, c, season):
    """Contract for every registered player; drop contracts of players no longer owned."""
    keys = squad_keys(conn)
    for pid, serial in keys:
        key = _key(pid, serial)
        if key in c['contracts']:
            continue
        player = store.player_by_key(conn, pid, serial)
        age = card_age(pid); v = value(rating_of(player), age)
        c['contracts'][key] = dict(wage=wage(v), until=season + 1 + int(_u('contract', key) * 3), age0=age,
                                   season0=season, joined=season)
    for key in list(c['contracts']):
        pid, serial = map(int, key.split(':'))
        if not store.player_by_key(conn, pid, serial):
            c['contracts'].pop(key)
    return keys


def wage_bill(c, keys):
    return sum(c['contracts'].get(_key(*k), {}).get('wage', 0) for k in keys)


def sign(c, pid, serial, season, rating, age, years, **extra):
    v = value(rating, age)
    c['contracts'][_key(pid, serial)] = dict(wage=wage(v), until=season + max(1, int(years)) - 1, age0=age,
                                             season0=season, joined=season, **extra)


def renew(c, key, season, years):
    k = c['contracts'][key]
    age = age_now(k, season)
    k['wage'] = int(round(k['wage'] * (1.1 if age < 30 else .95), -4))
    fee = int(round(k['wage'] * .5, -4))
    k['until'] = max(int(k['until']), season - 1) + max(1, int(years))
    return fee


def release_in_tx(conn, keys):
    """Remove owned cards inside the caller's transaction (player_release.release semantics, no gp reward)."""
    import time
    import player_release, player_identity
    keys = [(int(a), int(b)) for a, b in keys]
    if not keys:
        return
    conn.execute('create table if not exists efootxi_released_players(id integer,serial integer,released_at '
                 'integer,primary key(id,serial))')
    now = int(time.time())
    serials = [s for _, s in keys if s < 2147483647]
    if serials:
        player_identity.retain_high_water(conn, max(serials))
    for table in ('warehouse', 'careerplan', 'rentals'):
        if player_release._table(conn, table):
            conn.executemany('delete from ' + table + ' where id=? and serial=?', keys)
    conn.executemany('delete from gameplayers where id=? and serial=?', keys)
    conn.executemany('insert or ignore into efootxi_released_players values(?,?,?)', [(a, b, now) for a, b in keys])
    if player_release._table(conn, 'squads'):
        gone = set(keys)
        for squad_id, raw in conn.execute('select squad_id,json from squads').fetchall():
            old = json.loads(raw); new = player_release._scrub_squad(old, gone)
            if new != old:
                conn.execute('update squads set json=? where squad_id=?', (json.dumps(new, ensure_ascii=False), squad_id))
    store.log_event(conn, 'my_league_plus_release', dict(players=keys))


# ---------------------------------------------------------------- schedules and results
def round_robin(teams, season):
    """Double round robin in the native schedule shape: [{fixture, match_list:[{home_team_id, away_team_id}]}]."""
    teams = list(teams)
    seed = int(hashlib.sha256(('%s-%s' % (season, sorted(teams))).encode()).hexdigest()[:8], 16)
    teams.sort(key=lambda t: (hash((t, seed)) & 0xffffffff, t))
    if len(teams) % 2:
        teams.append(0)                                # 0 = bye
    n = len(teams); half = n // 2; rounds = []
    order = teams[:]
    for r in range(n - 1):
        pairs = []
        for i in range(half):
            a, b = order[i], order[n - 1 - i]
            if a and b:
                pairs.append((a, b) if (r + i) % 2 == 0 else (b, a))
        rounds.append(pairs)
        order = [order[0]] + [order[-1]] + order[1:-1]
    rows = []
    for k, pairs in enumerate(rounds + [[(b, a) for a, b in p] for p in rounds], 1):
        rows.append(dict(fixture=k, match_list=[dict(home_team_id=h, away_team_id=a, home_goals=0, away_goals=0)
                                                 for h, a in pairs]))
    return rows


def _poisson(lam, u):
    k, p = 0, math.exp(-lam); c = p
    while u > c and k < 9:
        k += 1; p *= lam / k; c += p
    return k


def simulate(season, fixture, home, away):
    """Deterministic score from club strength (home advantage ~0.25 goals)."""
    d = (strength(home) - strength(away)) / 9.0
    lh = max(0.2, min(4.0, 1.35 * math.exp(d * 0.55) + 0.12))
    la = max(0.2, min(4.0, 1.10 * math.exp(-d * 0.55)))
    h = hashlib.sha256(('%d|%d|%d|%d' % (season, fixture, home, away)).encode()).digest()
    u1 = int.from_bytes(h[:4], 'big') / 2 ** 32; u2 = int.from_bytes(h[4:8], 'big') / 2 ** 32
    return _poisson(lh, u1), _poisson(la, u2)


# ---------------------------------------------------------------- cups
def setup_cups(conn, s):
    """Brackets of this season: domestic cup always (with `cups`), Champions League when qualified."""
    s.pop('cups', None)
    if not settings(conn)['cups']:
        return
    cups = {}
    home_comp = s.get('home_competition', s['competition_id']) if s.get('super_league') else s['competition_id']
    league = competition_teams(home_comp) if s.get('super_league') or not s.get('custom_teams') else list(s['custom_teams'])
    if s['team_id'] not in league:
        league.append(s['team_id'])
    for kind, pool in (('cup', league), ('cl', _cl_pool(s) if _cl_qualified(s) else [])):
        teams = sorted(set(pool), key=lambda t: (-strength(t), t))
        size = 16 if len(teams) >= 16 else 8 if len(teams) >= 8 else 0
        if not size:
            continue
        pick = teams[:size]
        if s['team_id'] not in pick:
            pick = pick[:size - 1] + [s['team_id']]
        pick.sort(key=lambda t: (_u('draw', kind, s['season'], t), t))
        cups[kind] = dict(teams=pick, size=size)
    if cups:
        s['cups'] = cups


def _cl_pool(s):
    pool = set()
    for comp in SUPER_SOURCES:
        pool.update(competition_teams(comp))
    pool.discard(s['team_id'])
    return sorted(pool, key=lambda t: (-strength(t), t))[:15] + [s['team_id']]


def _cl_qualified(s):
    if 'cl_next' in s:
        return bool(s['cl_next'])
    comp = s['competition_id']                   # first season: a top-4 club of a big league
    if comp not in SUPER_SOURCES:
        return False
    ranked = sorted(competition_teams(comp), key=lambda t: (-strength(t), t))
    return s['team_id'] in ranked[:4]


def _cup_slots(league_rounds, rounds, fracs):
    out, last = [], 0
    for f in fracs[:rounds]:
        n = max(last + 1, min(league_rounds, int(round(league_rounds * f))))
        out.append(n); last = n
    return out


def winner(s, fixture, m):
    """Knockout winner; a draw goes to a penalty shoot-out (50/50, fixed per season/fixture/pair)."""
    h, a = m['home_team_id'], m['away_team_id']
    if m['home_goals'] != m['away_goals']:
        return h if m['home_goals'] > m['away_goals'] else a
    return h if _u('pens', s['season'], fixture, h, a) < .5 else a


def merge_cups(s, league):
    """League rows (numbered 1..L) plus this season's cup rounds, renumbered in play order."""
    cups = s.get('cups') or {}
    if not cups:
        return league
    L = len(league); inserts = defaultdict(list)
    for kind in ('cup', 'cl'):
        cup = cups.get(kind)
        if not cup:
            continue
        rounds = int(math.log2(cup['size']))
        for r, after in enumerate(_cup_slots(L, rounds, CUP_AFTER[kind][rounds])):
            inserts[after].append((kind, r))
    rows = []
    for i, fx in enumerate(league, 1):
        rows.append(fx)
        for kind, r in inserts.get(i, []):
            rows.append(dict(fixture=0, match_list=[], _cup=kind, _round=r))
    for n, fx in enumerate(rows, 1):
        fx['fixture'] = n
    for kind, cup in cups.items():
        alive = list(cup['teams'])
        for fx in rows:
            if fx.get('_cup') != kind:
                continue
            if alive is None or len(alive) < 2:
                break
            pairs = [(alive[i], alive[i + 1]) for i in range(0, len(alive) - 1, 2)]
            pairs = [(a, b) if _u('venue', s['season'], fx['fixture'], a, b) < .5 else (b, a) for a, b in pairs]
            fx['match_list'] = [dict(home_team_id=h, away_team_id=a, home_goals=0, away_goals=0) for h, a in pairs]
            played = (s.get('played') or {}).get(str(fx['fixture']))
            if played:
                by_pair = {frozenset((m['home_team_id'], m['away_team_id'])): m for m in played['matches']}
                alive = [winner(s, fx['fixture'], by_pair[frozenset(p)]) if frozenset(p) in by_pair else p[0]
                         for p in pairs]
            else:
                alive = None
    return rows


def cup_fixtures(rows):
    return {fx['fixture'] for fx in rows if fx.get('_cup')}


def cup_view(s, rows):
    out = {}
    for kind, cup in (s.get('cups') or {}).items():
        rounds = int(math.log2(cup['size'])); names = ROUND_NAMES.get(rounds, ())
        view_rounds, status = [], 'alive'
        for fx in rows:
            if fx.get('_cup') != kind:
                continue
            played = (s.get('played') or {}).get(str(fx['fixture']))
            matches = []
            for m in (played['matches'] if played else fx['match_list']):
                w = winner(s, fx['fixture'], m) if played else None
                matches.append(dict(home=m['home_team_id'], away=m['away_team_id'],
                                    home_name=ziru_data.team_label(m['home_team_id']),
                                    away_name=ziru_data.team_label(m['away_team_id']),
                                    score=[m['home_goals'], m['away_goals']] if played else None, winner=w,
                                    pens=bool(played) and m['home_goals'] == m['away_goals']))
                if played and s['team_id'] in (m['home_team_id'], m['away_team_id']) and status != 'out':
                    status = ('champion' if w == s['team_id'] and fx['_round'] == rounds - 1 else
                              'alive' if w == s['team_id'] else 'out')
            view_rounds.append(dict(name=names[fx['_round']] if fx['_round'] < len(names) else 'Vòng %d' % (fx['_round'] + 1),
                                    fixture=fx['fixture'], played=bool(played), matches=matches))
        out[kind] = dict(name=CUP[kind]['name'], rounds=view_rounds, status=status, teams=len(cup['teams']))
    return out


# ---------------------------------------------------------------- match day
def match_played(conn, s, fx, result, home_goals, away_goals):
    """Called by my_league.finish inside its transaction after the selected club's match is recorded."""
    cfg = settings(conn); c = career(conn); season = s['season']
    t = tier(s)
    kind = fx.get('_cup')
    if cfg['finance']:
        gate = GATE.get(result, 0) * t * (2 if kind == 'cl' else 1)
        book(c, season, '%s vòng %d: %s' % (CUP[kind]['name'] if kind else 'Giải', fx['fixture'],
                                          {'WIN': 'thắng', 'DRAW': 'hòa', 'LOSE': 'thua'}.get(result, result)), gate)
        if not kind:
            keys = ensure_contracts(conn, c, season)
            games = sum(1 for row in _league_rows(s) if any(s['team_id'] in (m['home_team_id'], m['away_team_id'])
                                                            for m in row['match_list']))
            bill = int(round(wage_bill(c, keys) / max(1, games), -3))
            if bill:
                book(c, season, 'Lương cầu thủ (%d người)' % len(keys), -bill)
        else:
            m = next((m for m in fx['match_list'] if s['team_id'] in (m['home_team_id'], m['away_team_id'])), None)
            if m:
                m = dict(m, home_goals=home_goals, away_goals=away_goals)
                if winner(s, fx['fixture'], m) == s['team_id']:
                    rounds = int(math.log2(s['cups'][kind]['size']))
                    book(c, season, '%s: thắng %s' % (CUP[kind]['name'], ROUND_NAMES.get(rounds, ('',) * 9)[fx['_round']]),
                         CUP[kind]['round_prize'] * t)
                    if fx['_round'] == rounds - 1:
                        book(c, season, 'VÔ ĐỊCH %s' % CUP[kind]['name'], CUP[kind]['trophy'])
    import my_league as ML
    if s['fixture'] > len(ML.fixtures(s)) // 2:
        window(conn, c, s, 'mid')
    save_career(conn, c)


def _league_rows(s):
    import my_league as ML
    return ML.league_fixtures(s)


# ---------------------------------------------------------------- transfer windows
def window(conn, c, s, tag):
    key = '%s:%s' % (s['season'], tag)
    if key in c['done']:
        return
    c['done'].append(key)
    cfg = settings(conn)
    if cfg['ai_transfers']:
        _ai_market(c, s, tag)
    if cfg['finance']:
        _make_offers(conn, c, s, tag)


def _ai_market(c, s, tag):
    rosters = c['world']['rosters']
    def get(team):
        r = rosters.get(str(team))
        return [int(p) for p in r] if r is not None else base_roster(team)
    teams = [t for t in all_teams() if t != s['team_id'] and base_roster(t)]
    if len(teams) < 4:
        return
    ranked = sorted(teams, key=lambda t: (-strength(t), t))
    buyers = ranked[:max(4, len(ranked) * 2 // 5)]
    moved = set()
    for k in range(AI_MOVES):
        buyer = buyers[int(_u('buyer', s['season'], tag, k) * len(buyers))]
        sb = strength(buyer)
        sellers = [t for t in teams if t != buyer and strength(t) < sb]
        if not sellers:
            continue
        seller = sellers[int(_u('seller', s['season'], tag, k) * len(sellers))]
        cands = sorted((p for p in get(seller) if p not in moved and player_age(p) <= 31),
                       key=lambda p: (-player_rating(p), p))[:3]
        if not cands:
            continue
        pid = cands[int(_u('pick', s['season'], tag, k) * len(cands))]
        sr, br = get(seller), get(buyer)
        sr.remove(pid); br.append(pid)
        back = None
        if len(br) > 30:                       # the buyer sends his weakest outfield player the other way
            pool = [p for p in br if p != pid and player_position(p) not in (0, None)]
            if pool:
                back = min(pool, key=lambda p: (player_rating(p), p)); br.remove(back); sr.append(back)
        rosters[str(seller)] = sr; rosters[str(buyer)] = br
        moved.add(pid)
        fee = value(shown_rating(player_rating(pid)), player_age(pid)) * (1.0 + .5 * _u('fee', s['season'], tag, k))
        c['world']['moves'].append(dict(pid=pid, frm=seller, to=buyer, fee=int(round(fee, -4)), back=back,
                                        season=s['season'], tag=tag))
        _STRENGTH_CACHE.clear()


def _make_offers(conn, c, s, tag):
    c['offers'] = []
    keys = ensure_contracts(conn, c, s['season'])
    scored = []
    for pid, serial in keys:
        p = store.player_by_key(conn, pid, serial)
        if not p or p.get('is_lock') == 'YES':
            continue
        k = c['contracts'].get(_key(pid, serial)) or {}
        scored.append((value(rating_of(p), age_now(k, s['season']) if k else card_age(pid)), pid, serial))
    scored.sort(reverse=True)
    clubs = [t for t in sorted(all_teams(), key=lambda t: (-strength(t), t))[:60] if t != s['team_id']]
    for v, pid, serial in scored[:10]:
        if len(c['offers']) >= OFFERS_MAX or not clubs:
            break
        if _u('offer', s['season'], tag, pid, serial) > .35:
            continue
        club = clubs[int(_u('club', s['season'], tag, pid) * len(clubs))]
        fee = int(round(v * (1.05 + .45 * _u('ofee', s['season'], tag, pid)), -4))
        c['offers'].append(dict(id='%d-%s-%d-%d' % (s['season'], tag, pid, serial), pid=pid, serial=serial,
                                team=club, fee=fee, season=s['season'], tag=tag))


# ---------------------------------------------------------------- development and academy
def _age_delta(age):
    if age <= 19: return 3, 3
    if age <= 21: return 2, 2
    if age <= 23: return 1, 1
    if age <= 28: return 0, 0
    if age <= 30: return 0, -1
    if age <= 32: return -1, -2
    if age <= 34: return -2, -3
    return -3, -4


def grow(conn, c, season):
    """Season-end development of the contracted players by age (abilities only; trained points kept)."""
    import native_overall
    log = []
    for key, k in list(c['contracts'].items()):
        pid, serial = map(int, key.split(':'))
        player = store.player_by_key(conn, pid, serial)
        params = list((player or {}).get('parameters') or [])
        if len(params) != 147 or type(params[0]) is not int:
            continue
        kind = conn.execute('SELECT card_type FROM managed_cards WHERE card_id=?', (str(pid),)).fetchone()
        if kind and kind[0] != 'Standard':
            continue                               # legend / special cards keep their era abilities
        age = age_now(k, season)
        d_all, d_phys = _age_delta(age)
        before = rating_of(player)
        if k.get('potential') and before >= int(k['potential']):
            d_all, d_phys = min(0, d_all), min(0, d_phys)
        if not d_all and not d_phys:
            continue
        base = player.get('_careerplan_base_parameters')
        for i in (GOALKEEPER if params[0] == 0 else OUTFIELD):
            if type(params[i]) is not int:
                continue
            d = d_phys if i in PHYSICAL else d_all
            new = max(STAT_MIN, min(STAT_MAX, params[i] + d))
            if new != params[i]:
                if isinstance(base, list) and len(base) == 147 and type(base[i]) is int:
                    base[i] = max(0, min(127, base[i] + new - params[i]))
                params[i] = new
        player['parameters'] = params
        after = int(native_overall.rating(params) or before)
        if '_overall' in player:
            player['_overall'] = after
        player['_ml_growth'] = int(player.get('_ml_growth') or 0) + after - before
        conn.execute('UPDATE gameplayers SET json=? WHERE id=? AND serial=?',
                     (json.dumps(player, ensure_ascii=False), pid, serial))
        log.append(dict(id=pid, serial=serial, age=age, before=before, after=after))
    c['growth'].append(dict(season=season, players=log))
    return log


def make_academy(conn, c, s):
    if (c.get('academy') or {}).get('season') == s['season']:
        return
    import opponent_squad
    young = sorted((int(p) for p, a in (_ml().get('ages') or {}).items() if int(a) <= 19 and player_rating(p) >= 62),
                   key=lambda p: (_u('academy', s['season'], p), p))
    own = set(roster(None, s['team_id']))
    picks = []
    for pid in young:
        if len(picks) >= ACADEMY_SIZE:
            break
        if pid in own:
            continue
        card = opponent_squad._library_card(conn, pid)
        if not card:
            continue
        r = rating_of(card); age = player_age(pid)
        picks.append(dict(pid=pid, age=age, rating=r, position=(card.get('parameters') or [0])[0],
                          potential=min(122 if buffed() else 103, r + 10 + int(_u('pot', pid) * 16)),
                          fee=int(round(value(r, age) * .5, -4))))
    c['academy'] = dict(season=s['season'], prospects=picks)


# ---------------------------------------------------------------- season end
def bonus_for(rank):
    return next(points for best, points in PRIZE if rank <= best)


def end_plan(s, table):
    """What happens after this season: (next competition, team list or None, promote, relegate, super)."""
    rank = next((r['rank'] for r in table if r['team_id'] == s['team_id']), len(table))
    comp = s['competition_id']; size = len(table)
    if s.get('super_league'):
        return dict(rank=rank, competition=s.get('home_competition', comp), teams=None, promote=False,
                    relegate=False, super_league=False)
    if comp in PAIRS and rank <= MOVE:              # promoted: the 3 weakest clubs of the upper division go down
        upper = PAIRS[comp]; base = competition_teams(upper)
        kept = sorted(base, key=lambda t: (strength(t), t))[MOVE:]
        movers = [r['team_id'] for r in table[:MOVE]]
        return dict(rank=rank, competition=upper, teams=sorted(set(kept + movers)),
                    promote=True, relegate=False, super_league=False)
    if comp in UPPER and rank > size - MOVE:        # relegated: the 3 strongest clubs of the lower division go up
        lower = UPPER[comp]; base = competition_teams(lower)
        keep = sorted(base, key=lambda t: (strength(t), t))[:max(0, len(base) - MOVE)]
        movers = [r['team_id'] for r in table[-MOVE:]]
        return dict(rank=rank, competition=lower, teams=sorted(set(keep + movers)),
                    promote=False, relegate=True, super_league=False)
    return dict(rank=rank, competition=comp, teams=s.get('custom_teams'), promote=False, relegate=False,
                super_league=False)


def super_teams(own):
    pool = set()
    for comp in SUPER_SOURCES:
        pool.update(competition_teams(comp))
    best = sorted(pool, key=lambda t: (-strength(t), t))[:SUPER_SIZE]
    if own not in best:
        best = best[:SUPER_SIZE - 1] + [own]
    return sorted(best)


def _cup_summary(s, view):
    out = {}
    for kind, v in view.items():
        own = [r for r in v['rounds'] if any(s['team_id'] in (m['home'], m['away']) for m in r['matches'])]
        if v['status'] == 'champion':
            out[kind] = 'Vô địch'
        elif not own:
            out[kind] = 'Không vào'
        else:
            out[kind] = ('Dừng ở ' if v['status'] == 'out' else '') + own[-1]['name']
    return out


def next_season(conn, s, table):
    """Close the season in s (completed) and prepare the next one in place. Caller saves/commits."""
    import my_league as ML
    cfg = settings(conn); c = career(conn)
    plan = end_plan(s, table)
    rank = plan['rank']
    champion = rank == 1
    prize = int(bonus_for(rank) * tier(s)) if cfg['finance'] else 0
    if prize:
        book(c, s['season'], 'Thưởng hạng %d %s' % (rank, competition_name(s['competition_id'])), prize)
    cups = cup_view(s, ML.fixtures(s)) if s.get('cups') else {}
    cl_won = (cups.get('cl') or {}).get('status') == 'champion'
    history = s.setdefault('history', [])
    history.append(dict(season=s['season'], competition=s['competition_id'], super_league=bool(s.get('super_league')),
                        rank=rank, teams=len(table), points=next((r['winning_points'] for r in table
                                                                  if r['team_id'] == s['team_id']), 0),
                        champion_team=table[0]['team_id'] if table else 0, bonus=prize,
                        promoted=plan['promote'], relegated=plan['relegate'], cups=_cup_summary(s, cups),
                        money=c['money']))
    del history[:-30]
    comp = s['competition_id']
    s['cl_next'] = bool(cl_won or (s.get('super_league') and rank <= 8) or (comp in SUPER_SOURCES and rank <= 4)
                        or (champion and comp not in PAIRS))
    if champion and cfg['super_league'] and not s.get('super_league') and s['competition_id'] in SUPER_SOURCES:
        s['home_competition'] = s['competition_id']
        s['super_league'] = True
        s['custom_teams'] = super_teams(s['team_id'])
    else:
        if s.get('super_league'):
            s['competition_id'] = s.get('home_competition', s['competition_id'])
        s['super_league'] = False
        s['competition_id'] = plan['competition']
        s['custom_teams'] = plan['teams']
    if champion and cfg['auto_level']:
        cur = s.get('cpu_level', 'NORMAL')
        if cur in LEVEL_STEPS and LEVEL_STEPS.index(cur) + 1 < len(LEVEL_STEPS):
            s['cpu_level'] = LEVEL_STEPS[LEVEL_STEPS.index(cur) + 1]
    old_season = s['season']
    ensure_contracts(conn, c, old_season)
    leaving = []
    for key, k in list(c['contracts'].items()):        # expired contracts renew automatically, or the player leaves
        if int(k['until']) > old_season:
            continue
        if cfg['auto_renew'] or not cfg['finance']:
            fee = renew(c, key, old_season + 1, 1 + int(_u('renew', key, old_season) * 2))
            if cfg['finance']:
                book(c, old_season, 'Gia hạn hợp đồng tự động', -fee)
        else:
            leaving.append(tuple(map(int, key.split(':')))); c['contracts'].pop(key)
    if leaving:
        release_in_tx(conn, leaving)
        c['ledger'].append(dict(season=old_season, text='%d cầu thủ hết hợp đồng rời CLB' % len(leaving), amount=0))
    if cfg['growth']:
        grow(conn, c, old_season + 1)
    s['season'] = 1 + s.get('season', 0)
    s['fixture'] = 1; s['played'] = {}; s['completed'] = False; s['active'] = None
    s.pop('schedule_v2', None)
    if cfg['finance']:
        book(c, s['season'], 'Tài trợ mùa %d' % s['season'], int(SPONSOR * tier(s)))
    window(conn, c, s, 'summer')
    make_academy(conn, c, s)
    save_career(conn, c)
    setup_cups(conn, s)
    store.log_event(conn, 'my_league_plus_season_end', history[-1])
    return plan, prize


def new_season(conn, s):
    """A season started by a (new) team selection: sponsor, academy, cups."""
    c = career(conn)
    tag = 'Tài trợ mùa %d' % s['season']
    if settings(conn)['finance'] and not any(e.get('text') == tag for e in c['ledger'][-10:]):
        book(c, s['season'], tag, int(SPONSOR * tier(s)))
    make_academy(conn, c, s)
    save_career(conn, c)
    setup_cups(conn, s)


def season_end_fields(s, table):
    """Promotion fields of the final result screen (the client shows the matching banner)."""
    plan = end_plan(s, table)
    return dict(is_promote='YES' if plan['promote'] else 'NO', is_relegate='YES' if plan['relegate'] else 'NO',
                next_compe_unit_id=plan['competition'])


def fix_context(active, served_ids):
    """Season scorer validation: the served opponent players belong to this match's opponent roster."""
    import season_rankings
    ctx = active.get(season_rankings.CONTEXT)
    canonical = season_rankings._canonical_data()
    if isinstance(ctx, dict) and served_ids:
        ctx['opponent_roster'] = sorted({int(p) for p in served_ids} | set(ctx.get('opponent_roster') or []))
        if canonical:
            ctx['roster_source'] = canonical['source']['cpk_sha256']


# ---------------------------------------------------------------- panel view
def view(conn, s, ranking, names=lambda pid: str(pid)):
    import my_league as ML
    c = career(conn)
    season = s['season'] if s else 0
    rows = ML.fixtures(s) if s else []
    table = ranking(s) if s else []
    contracts = []
    if s:
        keys = ensure_contracts(conn, c, season)
        for pid, serial in keys:
            p = store.player_by_key(conn, pid, serial); k = c['contracts'].get(_key(pid, serial)) or {}
            r = rating_of(p); age = age_now(k, season) if k else card_age(pid)
            contracts.append(dict(id=pid, serial=serial, name=names(pid), position=(p.get('parameters') or [0])[0],
                                  rating=r, age=age, value=value(r, age), wage=k.get('wage', 0),
                                  until=k.get('until', season), growth=int(p.get('_ml_growth') or 0),
                                  potential=k.get('potential'), locked=p.get('is_lock') == 'YES'))
        contracts.sort(key=lambda x: -x['rating'])
    bill = sum(x['wage'] for x in contracts)
    news = [dict(m, name=names(m['pid']), frm_name=ziru_data.team_label(m['frm']), to_name=ziru_data.team_label(m['to']),
                 back_name=names(m['back']) if m.get('back') else None)
            for m in reversed(c['world']['moves'][-40:])]
    offers = [dict(o, name=names(o['pid']), team_name=ziru_data.team_label(o['team'])) for o in c['offers']]
    academy = [dict(p, name=names(p['pid'])) for p in (c.get('academy') or {}).get('prospects') or []]
    growth = []
    for g in c['growth'][-1:]:
        growth = [dict(x, name=names(x['id'])) for x in g['players']]
    return dict(settings=settings(conn), buffed=buffed(), money=c['money'], wage_bill=bill,
                ledger=list(reversed(c['ledger'][-30:])), contracts=contracts, offers=offers, academy=academy,
                news=news, growth=growth,
                season=s and dict(season=s['season'], team=s['team_id'], competition=s['competition_id'],
                                  competition_name=competition_name(s['competition_id']),
                                  super_league=bool(s.get('super_league')), fixture=s['fixture'], fixtures=len(rows),
                                  completed=s['completed'], cpu_level=s.get('cpu_level'), cl_next=s.get('cl_next'),
                                  cups=cup_view(s, rows),
                                  table=[dict(rank=r['rank'], team=r['team_id'], name=ziru_data.team_label(r['team_id']),
                                              pts=r['winning_points'], w=r['wins'], d=r['draws'], l=r['losses'],
                                              gd=r['diff'], strength=strength(r['team_id'])) for r in table],
                                  history=[dict(h, competition_name=competition_name(h['competition']),
                                                champion_name=ziru_data.team_label(h['champion_team']))
                                           for h in s.get('history', [])][-10:]),
                pairs={str(k): v for k, v in PAIRS.items()})
