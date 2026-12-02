"""Install the reviewed donor ML adapters with backups, preserving other changes."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

sys.stdout.reconfigure(encoding='utf-8')
EF=Path(r'D:\Efootxi2027-iOS')
DONOR=Path(r'D:\Telegram\eFootball-iOS-Claude-20261026/Payload/PESmobile.app/efootxi')
MOD=Path(r'D:\PES2027\pes2027-mod/ios/efootxi')
HERE=Path(__file__).resolve().parent
REVIEW=EF/'review/master-league-20261026'
STAGE=EF/'stage/Payload/PESmobile.app/efootxi'
PYCS=('ml_event','ml_event_entry','ml_event_match','ml_career','ml_super_league',
      'league_sim_data','vscom_result','player_match_stats')
SOURCE=EF/'source/gateway-release/work/tools'
STAGED=STAGE/'gateway-release/work/tools'


def backup(path):
    if path.is_relative_to(EF):rel=Path('efootxi')/path.relative_to(EF)
    elif path.is_relative_to(MOD):rel=Path('mod')/path.relative_to(MOD)
    else:raise ValueError(path)
    dest=REVIEW/'before'/rel
    if path.exists() and not dest.exists():
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)


def write(path,data):
    if path.exists() and path.read_bytes()==data:return
    backup(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)


def patch_logic(text):
    if 'efootxi_master_league.install(self)' in text:return text
    marker='        self.session_match_running = False\n'
    assert text.count(marker)>=1
    return text.replace(marker,marker+'        import efootxi_master_league\n        efootxi_master_league.install(self)\n',1)


ML_BOOTSTRAP = '''    # Native Master League upgrade: keep adapters and adjacent roster data together.
    _ml_names = ("ml_event.pyc", "ml_event_entry.pyc", "ml_event_match.pyc", "ml_career.pyc",
                 "ml_super_league.pyc", "league_sim_data.pyc", "vscom_result.pyc", "player_match_stats.pyc",
                 "efootxi_master_league.py", "efx_ml_compat.py", "ml_rosters.json.gz", "gate_logic.py")
    _ml_target = target / "work" / "tools"
    _ml_target.mkdir(parents=True, exist_ok=True)
    for _ml_name in _ml_names:
        _ml_source, _ml_dest = bundle_tools / _ml_name, _ml_target / _ml_name
        if _ml_source.is_file() and (not _ml_dest.exists() or _ml_dest.read_bytes() != _ml_source.read_bytes()):
            shutil.copyfile(_ml_source, _ml_dest)
            for _ml_cache in (_ml_target / "__pycache__").glob(Path(_ml_name).stem + ".*.pyc"):
                _ml_cache.unlink()
'''


def patch_bootstrap(text):
    if '# Native Master League upgrade:' in text:return text
    marker='    bundle_tools = _bundle / "gateway-release" / "work" / "tools"\n'
    assert text.count(marker)==1
    return text.replace(marker,marker+ML_BOOTSTRAP,1)


PANEL_JS='''
// ---------------- native Master League
async function pNativeML(){
  $('#main').innerHTML='<div class="mut">Đang tải Master League…</div>';
  const d=await safe(()=>call('ml_native_info')); if(!d)return;
  const levels={VERYEASY:'Rất dễ',EASY:'Dễ',NORMAL:'Thường',HARD:'Khó',VERYHARD:'Rất khó',HARDEST:'Siêu sao',LEGEND:'Huyền thoại'};
  $('#main').innerHTML=`<h3>${esc(d.title)}</h3><p>${esc(d.description)}</p>
  <div class="mut">Vào <b>Trận đấu → Master League</b> trong game để chọn CLB, chỉnh đội hình, mua bán, tập luyện và thi đấu. My League đang chơi vẫn nằm ở tab My League.</div>
  <h3>${d.active?esc(d.team_name):'Chưa chọn CLB'}</h3>
  ${d.active?`<div class="grid"><div>Mùa ${d.season} · vòng ${d.fixture}</div><div>${d.players} cầu thủ</div><div>Ngân sách: ${d.points} điểm</div><div>Cổ động viên: ${d.fans}</div><div>Lượt mô phỏng: ${d.life}</div><div>Độ khó: ${esc(levels[d.cpu_level]||d.cpu_level)}</div></div>`:''}
  <h3>Nội dung</h3><div class="grid">${d.features.map(x=>`<div>• ${esc(x)}</div>`).join('')}</div>
  <div class="row" style="margin-top:14px"><button class="btn" id="nml-refresh">Làm mới</button></div>`;
  $('#nml-refresh').onclick=pNativeML;
}
'''


def main():
    REVIEW.mkdir(parents=True,exist_ok=True)
    records=[]
    for name in PYCS:
        source=DONOR/'gateway-release/work/tools'/(name+'.pyc')
        if not source.is_file():source=SOURCE/(name+'.pyc')
        data=source.read_bytes()
        assert data[:4]==bytes.fromhex('cb0d0d0a')
        for target in (SOURCE,STAGED):
            if (target/(name+'.py')).exists():raise ValueError('Would shadow existing source: '+name)
            write(target/(name+'.pyc'),data)
        records.append(dict(name=name+'.pyc',sha256=hashlib.sha256(data).hexdigest(),source=str(source)))
    # Keep reviewed local market/history/ranking fixes on every reinstall.
    compat=(HERE/'efx_ml_compat.py').read_bytes()
    roster_source=DONOR/'bridge/ml_rosters.json.gz'
    if not roster_source.is_file():roster_source=SOURCE/'ml_rosters.json.gz'
    rosters=roster_source.read_bytes()
    own=(HERE/'efootxi_master_league.py').read_bytes()
    for tools in (SOURCE,STAGED):
        for name,data in [('efx_ml_compat.py',compat),('ml_rosters.json.gz',rosters),('efootxi_master_league.py',own)]:write(tools/name,data)
        p=tools/'gate_logic.py';text=patch_logic(p.read_text(encoding='utf-8-sig'));compile(text,str(p),'exec');write(p,text.encode())
    for p in (MOD/'efootxi_panel_ios.py',STAGE/'efootxi_panel_ios.py',STAGE/'bridge/efootxi_panel_ios.py'):
        text=p.read_text(encoding='utf-8-sig')
        if 'def cmd_ml_native_info' not in text:
            text=text.replace('def _legacy(command):','def cmd_ml_native_info(conn, req, logic):\n    import efootxi_master_league\n    return efootxi_master_league.overview(logic)\n\n\ndef _legacy(command):',1)
            text=text.replace("COMMANDS = {'info':", "COMMANDS = {'ml_native_info': cmd_ml_native_info, 'info':",1)
            compile(text,str(p),'exec');write(p,text.encode())
    for p in (MOD/'panel/index.html',STAGE/'panel/index.html'):
        text=p.read_text(encoding='utf-8')
        if 'pNativeML' not in text:
            text=text.replace("['ml','My League']", "['ml','My League'],['mln','Master League']",1)
            text=text.replace('ml:pML,coaches:', 'ml:pML,mln:pNativeML,coaches:',1)
            text=text.replace('// ---------------- coaches',PANEL_JS+'\n// ---------------- coaches',1)
            assert 'mln:pNativeML' in text;write(p,text.encode())
    for p in (MOD/'efootxi_ios.py',STAGE/'efootxi_ios.py',STAGE/'bridge/efootxi_ios.py'):
        text=patch_bootstrap(p.read_text(encoding='utf-8-sig'))
        compile(text,str(p),'exec');write(p,text.encode())
    (REVIEW/'donor-files.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    print('INSTALLED',len(PYCS),'bytecode adapters; source/stage/panel updated; backups',REVIEW/'before')


if __name__=='__main__':main()
