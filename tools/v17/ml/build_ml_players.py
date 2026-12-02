"""My League CPU squads (25 Oct): native rosters of every My League club, decoded from our own iOS dt870
(PlayerAssignment.bin + Player.bin), as owned-card parameter arrays. The gateway serves these players (buffed with
the same formula as every card, up to 10 skills) instead of letting the client load the unbuffed built-in team.
Output: efootxi/ml_players.json.gz  {rosters:{team:[pid..]}, players:{pid:[147 params]}, ages:{pid:age}, source}
Usage: python build_ml_players.py   (then copy to stage, done by this script)"""
import gzip, hashlib, json, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'legends'))
from paths import EF, LX
from merge_cpk import read_cpk
from wes import unpack_wesys
import player_codec

CPK = LX / 'dt870_mobile_ios.cpk'
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
REG = STAGE / 'gateway-release' / 'outputs' / 'reference' / 'ziru-data' / 'ml_competition_registry.json'
raw = CPK.read_bytes()
files = read_cpk(raw)[3]
def table(name):
    for (d, f), (row, p) in files.items():
        if f == name:
            return unpack_wesys(p) if p[3:8] == b'WESYS' else p
    raise KeyError(name)
assign, player = table('PlayerAssignment.bin'), table('Player.bin')
rows = {struct.unpack_from('<Q', player, i + 8)[0]: player[i:i + 400] for i in range(0, len(player), 400)}
teams = {int(t) for c in json.loads(REG.read_text(encoding='utf-8'))['competitions'].values() for t in c.get('team_ids') or []}
rosters = {}
for i in range(0, len(assign), 24):
    pid = struct.unpack_from('<Q', assign, i + 8)[0]; team = struct.unpack_from('<I', assign, i + 16)[0]
    if team in teams and pid in rows:
        rosters.setdefault(team, [])
        if pid not in rosters[team]: rosters[team].append(pid)
players, ages = {}, {}
for team, pids in rosters.items():
    for pid in pids:
        players[pid] = player_codec.decode(rows[pid])
        ages[pid] = ((int.from_bytes(rows[pid], 'little') >> 536) & 63) + 10   # Player row bit 536: age - 10
doc = dict(source=dict(cpk=CPK.name, sha256=hashlib.sha256(raw).hexdigest()),
           rosters={str(t): v for t, v in sorted(rosters.items())}, players={str(p): v for p, v in players.items()},
           ages={str(p): v for p, v in ages.items()})
out = gzip.compress(json.dumps(doc, separators=(',', ':')).encode(), 9)
(STAGE / 'ml_players.json.gz').write_bytes(out)
(EF / 'source' / 'ml_players.json.gz').write_bytes(out)
missing = sorted(teams - set(rosters))
print('teams', len(rosters), '/', len(teams), 'players', len(players), 'bytes', len(out), 'missing', missing[:20])
