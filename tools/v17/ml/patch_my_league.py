"""Hook my_league_plus into my_league.py (idempotent). Usage: python patch_my_league.py <my_league.py> [...]"""
import sys
REPL = [
("""  store.set_season_points(conn,store.season_points(conn)+reward);save(conn,s)""",
"""  store.set_season_points(conn,store.season_points(conn)+reward)
  import my_league_plus as plus
  plus.add_points(conn,reward);save(conn,s)"""),
("""def fixtures(s):
 if 'schedule_v2' in s:return copy.deepcopy(s['schedule_v2'])
 rows=copy.deepcopy(ziru_data.payload(f"schedules/ml_schedule_{s['competition_id']}.json")['schedule_list'])""",
"""def fixtures(s):
 if 'schedule_v2' in s:return copy.deepcopy(s['schedule_v2'])
 if s.get('custom_teams'):
  import my_league_plus as plus
  rows=plus.round_robin(s['custom_teams'],s['season'])
 else:
  rows=copy.deepcopy(ziru_data.payload(f"schedules/ml_schedule_{s['competition_id']}.json")['schedule_list'])"""),
("""   seed=s['season']*31+fx['fixture']*17+match['home_team_id']*7+match['away_team_id']
   match.update(home_goals=seed%4,away_goals=(seed//7)%4)""",
"""   if s.get('plus_realistic',True):
    import my_league_plus as plus
    hg,ag=plus.simulate(s['season'],fx['fixture'],match['home_team_id'],match['away_team_id'])
    match.update(home_goals=hg,away_goals=ag)
   else:
    seed=s['season']*31+fx['fixture']*17+match['home_team_id']*7+match['away_team_id']
    match.update(home_goals=seed%4,away_goals=(seed//7)%4)"""),
("""   if existing.get('completed') or existing.get('fixture', 1) > len(fixtures(existing)):
    existing['season'] = 1 + existing.get('season', 0)
    existing['fixture'] = 1
    existing['played'] = {}
    existing['completed'] = False
    existing['active'] = None
    existing['schedule_v2'] = fixtures(existing)
    save(conn, existing)""",
"""   if existing.get('completed') or existing.get('fixture', 1) > len(fixtures(existing)):
    import my_league_plus as plus
    plus.next_season(conn, existing, ranking(existing))
    existing['schedule_v2'] = fixtures(existing)
    save(conn, existing)"""),
("""  if s.get('completed') or s.get('fixture', 1) > len(fixtures(s)):
   s['season'] = 1 + s.get('season', 0)
   s['fixture'] = 1
   s['played'] = {}
   s['completed'] = False
   s['active'] = None
   s['schedule_v2'] = fixtures(s)
   save(conn, s)""",
"""  if s.get('completed') or s.get('fixture', 1) > len(fixtures(s)):
   import my_league_plus as plus
   plus.next_season(conn, s, ranking(s))
   s['schedule_v2'] = fixtures(s)
   save(conn, s)"""),
(""" s=dict(team_id=team,competition_id=comp,fixture=1,played={},completed=False,active=None,cpu_level='NORMAL',season=1+(existing or {}).get('season',0))""",
""" s=dict(team_id=team,competition_id=comp,fixture=1,played={},completed=False,active=None,cpu_level='NORMAL',season=1+(existing or {}).get('season',0))
 s['history']=copy.deepcopy((existing or {}).get('history',[]))"""),
("""is_promote='NO',is_relegate='NO',next_compe_unit_id=s['competition_id'])""",
"""is_promote='NO',is_relegate='NO',next_compe_unit_id=s['competition_id'])
  if s['completed']:
   import my_league_plus as plus
   season.update(plus.season_end_fields(s,table))"""),
]
for path in sys.argv[1:]:
    src = open(path, encoding='utf-8').read()
    if 'my_league_plus' in src:
        print('da va roi', path); continue
    for old, new in REPL:
        assert src.count(old) == 1, (path, old[:70])
        src = src.replace(old, new)
    open(path, 'w', encoding='utf-8').write(src)
    print('patched', path)
