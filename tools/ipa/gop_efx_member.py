"""Merge the member's EFX fixes (Telegram\\Efootxi-V17-HAN-updateTools.ipa, 26 Oct) into our sources. Idempotent.

Taken from the member build:
  * Style 2 is chosen from a list (DEFENSIVE_STYLES) instead of a free number 0..40; a wrong number left the
    player without a playing style in game ("chon Style luc duoc luc khong").
  * Booster 1 / Booster 2 editor (parameters[144:146] + initial_booster_id_list), names from the booster catalogue.
  * player_skills.SKILL_NAMES: the English in-game skill names (display only; ids unchanged).
NOT taken: its STATS table (GK block 29..32 back to the wrong order), its removal of the Master League tab.
Backups: review\\han-ipa\\backup\\.   python tools\\gop_efx_member.py [--kiem-tra]"""
import re, shutil, sys
from pathlib import Path

EF = Path(__file__).resolve().parents[1]
MOD = Path(r'D:\PES2027\pes2027-mod') if sys.platform == 'win32' else EF.parent / 'PES2027' / 'pes2027-mod'
HAN = EF / 'review' / 'han-ipa'
BACK = HAN / 'backup'
CHECK = '--kiem-tra' in sys.argv
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
PANELS = [MOD / 'ios' / 'efootxi' / 'efootxi_panel_ios.py', STAGE / 'efootxi_panel_ios.py', STAGE / 'bridge' / 'efootxi_panel_ios.py']
PAGES = [MOD / 'ios' / 'efootxi' / 'panel' / 'index.html', STAGE / 'panel' / 'index.html']
SKILLS = [EF / 'source' / 'gateway-release' / 'work' / 'tools' / 'player_skills.py',
          STAGE / 'gateway-release' / 'work' / 'tools' / 'player_skills.py']


def save(p, s, tag):
    if CHECK:
        print('  se ghi', p); return
    BACK.mkdir(parents=True, exist_ok=True)
    b = BACK / (tag + '__' + p.name)
    if not b.exists(): shutil.copy2(p, b)
    p.write_text(s, encoding='utf-8'); print('  ghi', p)


def member_block(src, start, end):
    a = src.index(start); b = src.index(end, a)
    return src[a:b]


def main():
    han = (HAN / 'efootxi_panel_ios.py').read_text(encoding='utf-8-sig')
    # backend pieces copied verbatim from the member file
    blk = member_block(han, 'DEFENSIVE_STYLES = {', '\n\ndef _logic():')
    assert '_booster_options' in blk and 'BOOSTER_NAMES' in blk
    styles27 = "22: 'Deep-Lying Forward', 27: 'All Action Defender', 28: 'Pass Disruptor', 29: 'Press Back'}"
    for i, p in enumerate(PANELS):
        s = o = p.read_text(encoding='utf-8')
        if 'DEFENSIVE_STYLES' not in s:
            s = s.replace("22: 'Deep-Lying Forward'}", styles27 + '\n' + blk.rstrip('\n'), 1)
            old = "    style = player.get('_efootxi_style') or (params[61:63] if len(params) == 147 else [0, 0])\n"
            new = old + ("    init_bst = player.get('initial_booster_id_list') or []\n"
                         "    b1 = params[144] if len(params) == 147 and type(params[144]) is int else (init_bst[0] if len(init_bst) > 0 else 0)\n"
                         "    b2 = params[145] if len(params) == 147 and type(params[145]) is int else (init_bst[1] if len(init_bst) > 1 else 0)\n")
            assert s.count(old) == 1; s = s.replace(old, new, 1)
            old = "gk=bool(params and params[0] == 0), style=list(style), attack_styles=ATTACK_STYLES,\n"
            new = old + "                defensive_styles=DEFENSIVE_STYLES, boosters=[b1, b2], booster_options=_booster_options(),\n"
            assert s.count(old) == 1; s = s.replace(old, new, 1)
            old = "        changes['style'] = [a, b]\n"
            new = old + """    # boosters (slot 1 & slot 2), member build 26 Oct
    if 'boosters' in req:
        bst = req.get('boosters')
        if isinstance(bst, list) and len(bst) >= 2:
            b1 = _int(bst[0], 'booster 1', 0, 1023)
            b2 = _int(bst[1], 'booster 2', 0, 1023)
            if [params[144], params[145]] != [b1, b2]:
                params[144] = b1
                params[145] = b2
                init_bst = list(player.get('initial_booster_id_list') or [0, 0, 0])
                while len(init_bst) < 3: init_bst.append(0)
                init_bst[0] = b1
                init_bst[1] = b2
                player['initial_booster_id_list'] = init_bst
                changes['boosters'] = [b1, b2]
"""
            assert s.count(old) == 1; s = s.replace(old, new, 1)
        if s != o:
            compile(s, p.name, 'exec'); save(p, s, ('src', 'stage', 'bridge')[i])
        else:
            print('  da co', p)
    for i, p in enumerate(PAGES):
        s = o = p.read_text(encoding='utf-8')
        if 'booster_options' not in s:
            old = "  const styleOpts=Object.entries(d.attack_styles).map(([k,v])=>`<option value=\"${k}\" ${+k===d.style[0]?'selected':''}>${esc(v)}</option>`).join('');\n"
            new = old + ("  const style2Opts=Object.entries(d.defensive_styles||d.attack_styles).map(([k,v])=>`<option value=\"${k}\" ${+k===d.style[1]?'selected':''}>${esc(v)}</option>`).join('');\n"
                         "  const bList=d.booster_options||[], curB=d.boosters||[0,0];\n"
                         "  const bOpts=sel=>(bList.some(b=>b.id===sel)?'':`<option value=\"${sel}\" selected>${sel}: Booster hiện tại</option>`)+bList.map(b=>`<option value=\"${b.id}\" ${b.id===sel?'selected':''}>${esc(b.name)}</option>`).join('');\n")
            assert s.count(old) == 1, p; s = s.replace(old, new, 1)
            old = '<label>Style 2</label><input type="number" id="s2" min="0" max="40" value="${d.style[1]}" style="width:60px"></div>\n'
            new = ('<label>Style 2</label><select id="s2">${style2Opts}</select></div>\n'
                   '  <h3>Booster</h3><div class="row"><label>Booster 1</label><select id="b1" style="max-width:240px">${bOpts(curB[0])}</select>'
                   '<label>Booster 2</label><select id="b2" style="max-width:240px">${bOpts(curB[1])}</select></div>\n')
            assert s.count(old) == 1, p; s = s.replace(old, new, 1)
            old = "style:[+$('#s1').value,+$('#s2').value],extra_skills:extra"
            new = "style:[+$('#s1').value,+$('#s2').value],boosters:[+$('#b1').value,+$('#b2').value],extra_skills:extra"
            assert s.count(old) == 1, p; s = s.replace(old, new, 1)
            save(p, s, ('src', 'stage')[i] + '-panel')
        else:
            print('  da co', p)
    names = member_block((HAN / 'player_skills.py').read_text(encoding='utf-8-sig'), 'SKILL_NAMES = (', '\n)\n') + '\n)\n'
    for i, p in enumerate(SKILLS):
        s = p.read_text(encoding='utf-8')
        cur = member_block(s, 'SKILL_NAMES = (', '\n)\n') + '\n)\n'
        if cur == names:
            print('  da co', p); continue
        assert len(re.findall(r"#\s*\d+", cur)) == len(re.findall(r"#\s*\d+", names)), 'so skill khac nhau'
        s = s.replace(cur, names, 1); compile(s, p.name, 'exec'); save(p, s, ('source', 'stage')[i])
    print('xong' if not CHECK else 'kiem tra xong')


if __name__ == '__main__':
    main()
