"""My League+ v2 hooks in my_league.py (25 Oct), on top of patch_my_league.py (v1).
fixtures(s) = league rounds (league_fixtures, cached in schedule_v2 as before) + cup rounds of my_league_plus;
cup rounds never count in the table or the season scorer lists; finances on every result; CPU squads as cards.
Usage: python patch_my_league_v2.py <my_league.py>..."""
import sys

EDITS = [
    # league schedule keeps its name in the state; the merged view adds the cup rounds
    ("def state(conn):\n s=json.loads(store.get_meta(conn,KEY,'null'))\n if s and 'schedule_v2' not in s:s['schedule_v2']=fixtures(s)",
     "def state(conn):\n s=json.loads(store.get_meta(conn,KEY,'null'))\n import my_league_plus as plus\n plus.bind(conn)\n"
     " if s and 'schedule_v2' not in s:s['schedule_v2']=league_fixtures(s)"),
    ("def fixtures(s):\n if 'schedule_v2' in s:return copy.deepcopy(s['schedule_v2'])",
     "def fixtures(s):\n \"\"\"League rounds plus this season's cup rounds (my_league_plus.merge_cups), in play order.\"\"\"\n"
     " import my_league_plus as plus\n return plus.merge_cups(s,league_fixtures(s))\n"
     "def league_fixtures(s):\n if 'schedule_v2' in s:return copy.deepcopy(s['schedule_v2'])"),
    ("   if s.get('plus_realistic',True):", "   if s.get('plus_realistic',True) or fx.get('_cup'):"),
    # byes: a cup round's pairs only exist once the previous round is played
    ("  fx=rows[s['fixture']-1]\n  if any(", "  rows=fixtures(s);fx=rows[s['fixture']-1]\n  if any("),
    ("  season_rankings.record_fixture(conn,s,fx['fixture'],matches)\n  s['played'][str(fx['fixture'])]=dict(bye=True",
     "  if not fx.get('_cup'):season_rankings.record_fixture(conn,s,fx['fixture'],matches)\n  s['played'][str(fx['fixture'])]=dict(bye=True"),
    # league table: league rounds only
    ("def ranking(s):\n teams={v for fx in fixtures(s) for m",
     "def ranking(s):\n import my_league_plus as plus\n cups=plus.cup_fixtures(fixtures(s))\n teams={v for fx in league_fixtures(s) for m"),
    (" for r in s['played'].values():\n  for m in r['matches']:",
     " for k,r in s['played'].items():\n  if int(k) in cups:continue\n  for m in r['matches']:"),
    # native schedule list: no private keys
    ("def get_schedule(conn,resp,req):\n s=state(conn);out=copy.deepcopy(resp);out['schedule_list']=fixtures(s)",
     "def get_schedule(conn,resp,req):\n s=state(conn);out=copy.deepcopy(resp);out['schedule_list']=fixtures(s)\n"
     " for fx in out['schedule_list']:fx.pop('_cup',None);fx.pop('_round',None)"),
    ("    existing['schedule_v2'] = fixtures(existing)", "    existing['schedule_v2'] = league_fixtures(existing)"),
    ("   s['schedule_v2'] = fixtures(s)", "   s['schedule_v2'] = league_fixtures(s)"),
    ("  s['schedule_v2']=fixtures(s)\n  advance_byes(conn,s)",
     "  s['schedule_v2']=league_fixtures(s)\n  import my_league_plus as plus\n  plus.new_season(conn,s)\n  advance_byes(conn,s)"),
    # served CPU squad: its players are the opponent roster of this match for the scorer lists
    ("  season_rankings.freeze_context(s['active'],s)\n",
     "  season_rankings.freeze_context(s['active'],s)\n"
     "  if (s['active'].get('opponent') or {}).get('player_list'):\n"
     "   import my_league_plus as plus\n"
     "   plus.fix_context(s['active'],[p['gameplayer_id']['id'] for p in s['active']['opponent']['player_list']])\n"),
    ("  season_rankings.record_fixture(conn,s,a['fixture'],matches)\n  s['played'][str(a['fixture'])]=dict(result=result",
     "  if not fx.get('_cup'):season_rankings.record_fixture(conn,s,a['fixture'],matches)\n  s['played'][str(a['fixture'])]=dict(result=result"),
    ("  plus.add_points(conn,reward);save(conn,s)", "  plus.match_played(conn,s,fx,result,h,w);save(conn,s)"),
]

for path in sys.argv[1:]:
    s = open(path, encoding='utf-8').read()
    if 'def league_fixtures' in s:
        print('da va roi', path); continue
    assert 'my_league_plus' in s, 'chua va patch_my_league.py (v1): ' + path
    for old, new in EDITS:
        assert s.count(old) == 1, (path, old[:70], s.count(old))
        s = s.replace(old, new)
    compile(s, path, 'exec')
    open(path, 'w', encoding='utf-8').write(s); print('patched', path)
