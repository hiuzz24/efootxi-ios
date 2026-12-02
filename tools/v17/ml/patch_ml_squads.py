"""My League CPU squads (25 Oct). opponent_squad.py: build_team() serves a club's native roster as cards (buffed like
every card in the Buff build, up to 10 skills) - the client otherwise loads the unbuffed built-in team.
my_league.py: prepare() puts that squad in CMD_GET_VSCOM_OPPONENT (the same fields the VS COM opponent uses) when
My League+ setting cpu_cards is on.  Usage: python patch_ml_squads.py <opponent_squad.py> <my_league.py>"""
import sys
op_path, ml_path = sys.argv[1:3]

s = open(op_path, encoding='utf-8').read()
if 'def build_team' not in s:
    old = '''def _build(conn: sqlite3.Connection, index: int, division: int | None) -> dict | None:
    entry = preset(conn, index)
    template = ziru_data.vscom_opponent()
    key = (_library_signature(conn), entry["index"],'''
    new = '''def _build(conn: sqlite3.Connection, index: int, division: int | None, entry: dict | None = None) -> dict | None:
    entry = entry if entry is not None else preset(conn, index)
    template = ziru_data.vscom_opponent()
    key = (_library_signature(conn), entry.get("cache_key", entry["index"]),'''
    assert s.count(old) == 1; s = s.replace(old, new)
    old = '''    for table in ("player_pool", "gameplayers"):
        row = conn.execute(f"select json from {table} where id=?", (card_id,)).fetchone()
        if row is not None:
            return json.loads(row[0])
    return None'''
    new = '''    for table in ("player_pool", "gameplayers"):
        row = conn.execute(f"select json from {table} where id=?", (card_id,)).fetchone()
        if row is not None:
            return json.loads(row[0])
    return ml_card(card_id)'''
    assert s.count(old) == 1; s = s.replace(old, new)
    s += '''

# ---------------------------------------------------------------- My League CPU squads (25 Oct)
ML_SQUAD = 23
ML_LEVEL_LIMIT = 35       # typical Standard-card cap; the opponent is served developed to it, like VS COM
ML_INDEX_BASE = 100000    # serial block per club, clear of the preset profiles
_ML = None
_ML_CARDS: dict = {}


def _ml_data() -> dict:
    """efootxi/ml_players.json.gz (tools/v17/ml/build_ml_players.py): native rosters + decoded player rows."""
    global _ML
    if _ML is None:
        import gzip
        _ML = {}
        here = Path(__file__).resolve()
        for base in (here.parents[3], here.parents[3] / 'bridge'):
            f = base / 'ml_players.json.gz'
            if f.is_file():
                _ML = json.loads(gzip.decompress(f.read_bytes()))
                break
    return _ML


def ml_roster(team_id) -> list:
    return [int(p) for p in (_ml_data().get('rosters') or {}).get(str(int(team_id))) or []]


def _power_card():
    """The bundle's efootxi_catalogue.power_card (one formula for every card)."""
    try:
        import efootxi_catalogue as cat
        if hasattr(cat, 'power_card'):
            return cat.power_card
    except ImportError:
        pass
    import importlib.util
    here = Path(__file__).resolve()
    for base in (here.parents[3], here.parents[3] / 'bridge'):
        f = base / 'efootxi_catalogue.py'
        if f.is_file():
            spec = importlib.util.spec_from_file_location('efootxi_bundle_catalogue', f)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            if hasattr(mod, 'power_card'):
                return mod.power_card
    raise ImportError('efootxi_catalogue.power_card')


def ml_card(card_id) -> dict | None:
    """A native player without a library card, as a Standard card (buffed by the common formula in the Buff build)."""
    key = int(card_id)
    if key in _ML_CARDS:
        return copy.deepcopy(_ML_CARDS[key])
    params = (_ml_data().get('players') or {}).get(str(key))
    if not params or len(params) != 147:
        return None
    import native_overall
    params = list(params)
    card = {'_overall': native_overall.rating(params), 'acquisition_date': 0, 'additional_position': [],
            'additional_skill_id': [], 'assist': 0, 'default_rarity': 2, 'gameplayer_id': {'id': key, 'serial': 0},
            'games': 0, 'goal': 0, 'initial_base_national_team_id': 0, 'initial_base_team_id': 0,
            'initial_booster_id_list': [0, 0, 0], 'is_lock': 'NO',
            'level_info': {'customize_point': 0, 'exp_current_level': 0, 'exp_to_next_level': 188, 'exp_total': 0,
                           'level': 1, 'level_limit': ML_LEVEL_LIMIT},
            'parameters': params, 'play_style': [params[61], params[62]], 'red_card': 0, 'sell_gp': 0,
            'sell_item_list': [], 'type': 'NORMAL', 'uniform_number': 0}
    if _ai_buffed():
        try:
            buffed = _power_card()(card, native_overall.rating)
        except Exception:                        # noqa: BLE001 - unbuffed is still a valid opponent
            buffed = None
        if buffed:
            card = buffed
    _ML_CARDS[key] = card
    return copy.deepcopy(card)


def build_team(conn: sqlite3.Connection, team_id: int, roster: list | None = None,
               division: int | None = None) -> dict | None:
    """The club's roster as an opponent squad (best 23, at least 2 goalkeepers), or None (native team stays)."""
    global _LAST_ERROR
    try:
        import native_overall
        team_id = int(team_id)
        roster = [int(p) for p in (roster if roster is not None else ml_roster(team_id))]
        rated = []
        for pid in dict.fromkeys(roster):
            card = _library_card(conn, pid)
            params = (card or {}).get('parameters') or []
            if len(params) < 1 or type(params[0]) is not int:
                continue
            rated.append((native_overall.rating(params) or 0, pid, params[0] == 0))
        gks = sorted((r for r in rated if r[2]), reverse=True)[:3]
        field = sorted((r for r in rated if not r[2]), reverse=True)
        if len(gks) < 1 or len(field) < 10:
            _LAST_ERROR = f"team {team_id}: roster too small ({len(rated)})"
            return None
        ids = [gks[0][1]] + [r[1] for r in field[:ML_SQUAD - min(2, len(gks))]] + [r[1] for r in gks[1:2]]
        entry = {'index': ML_INDEX_BASE + team_id, 'cache_key': ('ml', team_id, tuple(ids)), 'profile': None,
                 'player_ids': ids, 'slots': None, 'user_name': None, 'team_name': ziru_data.team_label(team_id),
                 'formation': None, 'formation_roles': None, 'team_id': team_id, 'squad_id': None}
        out = _build(conn, 0, division, entry)
        _LAST_ERROR = "" if out is not None else f"team {team_id}: build failed"
        return out
    except Exception as exc:                     # noqa: BLE001 - reported, the native team stays
        _LAST_ERROR = f"{type(exc).__name__}: {exc}"
        return None
'''
    open(op_path, 'w', encoding='utf-8').write(s); print('patched', op_path)
else:
    print('da va roi', op_path)

m = open(ml_path, encoding='utf-8').read()
if 'build_team' not in m:
    old = """   # The native season opponent uses built-in team rosters (null player/squad data).
   s['active']=dict("""
    new = """   # The native season opponent uses built-in team rosters (null player/squad data).
   # My League+ (25 Oct): serve the club's roster as cards instead (buffed + skills in the Buff build).
   import my_league_plus as plus
   if plus.cpu_cards(conn):
    import opponent_squad
    try:squad=opponent_squad.build_team(conn,opponent,plus.roster(conn,opponent))
    except Exception:squad=None
    if squad:
     ref=ziru_data.vscom_opponent()
     out['player_list']=squad['player_list'];out['squad_data']=squad['squad_data']
     out['coach_data']=copy.deepcopy(ref.get('coach_data'))
     owned_coaches.sync_opponent(conn,out)
     store.log_event(conn,'my_league_cpu_squad',dict(team=opponent,players=len(squad['player_list'])))
    else:
     store.log_event(conn,'my_league_cpu_squad_native',dict(team=opponent,reason=opponent_squad.last_error()))
   s['active']=dict("""
    assert m.count(old) == 1; m = m.replace(old, new)
    open(ml_path, 'w', encoding='utf-8').write(m); print('patched', ml_path)
else:
    print('da va roi', ml_path)
