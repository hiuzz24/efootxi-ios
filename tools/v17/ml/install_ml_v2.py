"""Install My League+ v2 (Master League) into stage + sources (25 Oct). Idempotent; backups in
review/v17-port/gateway-before/ml-v2/.  Usage: python tools/v17/ml/install_ml_v2.py"""
import re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EF = HERE.parents[2]
MOD = EF.parent / 'PES2027' / 'pes2027-mod' if (EF.parent / 'PES2027').is_dir() else Path(r'D:\PES2027\pes2027-mod')
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
SRC = MOD / 'ios' / 'efootxi'
TOOLS = [EF / 'source' / 'gateway-release' / 'work' / 'tools', STAGE / 'gateway-release' / 'work' / 'tools']
BACK = EF / 'review' / 'v17-port' / 'gateway-before' / 'ml-v2'
BACK.mkdir(parents=True, exist_ok=True)


def backup(p, tag):
    b = BACK / (tag + '__' + p.name)
    if not b.exists() and p.exists():
        shutil.copy2(p, b)


# 1. gateway tools
for i, tools in enumerate(TOOLS):
    tag = ('source', 'stage')[i]
    for n in ('my_league.py', 'my_league_plus.py', 'opponent_squad.py'):
        backup(tools / n, tag)
    shutil.copy2(HERE / 'my_league_plus.py', tools / 'my_league_plus.py')
    subprocess.check_call([sys.executable, str(HERE / 'patch_ml_squads.py'), str(tools / 'opponent_squad.py'), str(tools / 'my_league.py')])
    subprocess.check_call([sys.executable, str(HERE / 'patch_my_league_v2.py'), str(tools / 'my_league.py')])
    for n in ('my_league.py', 'my_league_plus.py', 'opponent_squad.py'):
        compile((tools / n).read_text(encoding='utf-8'), n, 'exec')

# 2. panel backend: replace the My League section + commands
section = (HERE / 'panel_ml_section.py').read_text(encoding='utf-8')
COMMANDS_ML = ("'ml_info': cmd_ml_info, 'ml_settings': cmd_ml_settings, 'ml_market': cmd_ml_market, 'ml_buy': cmd_ml_buy, "
               "'ml_sell': cmd_ml_sell, 'ml_offer': cmd_ml_offer, 'ml_renew': cmd_ml_renew, 'ml_sign': cmd_ml_sign, ")
for p in (SRC / 'efootxi_panel_ios.py', STAGE / 'efootxi_panel_ios.py', STAGE / 'bridge' / 'efootxi_panel_ios.py'):
    s = p.read_text(encoding='utf-8')
    if 'def cmd_ml_sell' not in s:
        backup(p, p.parent.name)
        a = s.index('# ---------------------------------------------------------------- My League+')
        b = s.index('def _legacy(command):')
        s = s[:a] + section + s[b:]
        old = "'ml_info': cmd_ml_info, 'ml_settings': cmd_ml_settings, 'ml_market': cmd_ml_market, 'ml_buy': cmd_ml_buy, "
        assert s.count(old) == 1
        s = s.replace(old, COMMANDS_ML)
        compile(s, p.name, 'exec')
        p.write_text(s, encoding='utf-8'); print('panel', p)
    else:
        print('panel da co', p)

# 3. panel page
js = (HERE / 'panel_ml.js').read_text(encoding='utf-8')
for p in (SRC / 'panel' / 'index.html', STAGE / 'panel' / 'index.html'):
    s = p.read_text(encoding='utf-8')
    if 'mlSub' not in s:
        backup(p, p.parent.parent.name + '-panel')
        a = s.index('// ---------------- My League+')
        b = s.index('// ---------------- coaches')
        s = s[:a] + js + '\n' + s[b:]
        p.write_text(s, encoding='utf-8'); print('page', p)
    else:
        print('page da co', p)

# 4. CPU roster data next to the other bundle files
data = STAGE / 'ml_players.json.gz'
assert data.is_file(), 'chay build_ml_players.py truoc'
shutil.copy2(data, SRC / 'ml_players.json.gz')

# 5. dong_ipa_v17.py: ship the roster data and check the v2 files
d = EF / 'tools' / 'dong_ipa_v17.py'
s = d.read_text(encoding='utf-8')
if 'ml_players.json.gz' not in s:
    backup(d, 'tools')
    s = s.replace("""              'ml_team_strength.json'):""", """              'ml_team_strength.json', 'ml_players.json.gz'):""")
    s = s.replace("""    ml = (TOOLS / 'my_league.py').read_bytes(); assert b'my_league_plus' in ml, 'my_league.py chua va My League+'""",
                  """    ml = (TOOLS / 'my_league.py').read_bytes(); assert b'def league_fixtures' in ml, 'my_league.py chua va My League+ v2'
    assert b'def build_team' in (TOOLS / 'opponent_squad.py').read_bytes(), 'opponent_squad.py chua co doi may My League'
    assert b'def merge_cups' in (TOOLS / 'my_league_plus.py').read_bytes(), 'my_league_plus.py chua phai v2'
    assert b'def cmd_ml_sell' in panel, 'efootxi_panel_ios.py chua co Master League'""")
    s = s.replace("  efootxi/panel/index.html, coach_shop.json,", "  efootxi/ml_players.json.gz  doi hinh goc cac CLB My League (doi may ra san bang the)\n  efootxi/panel/index.html, coach_shop.json,")
    assert s.count('ml_players.json.gz') >= 2 and 'def league_fixtures' in s
    d.write_text(s, encoding='utf-8'); print('dong_ipa_v17.py')
print('xong')
