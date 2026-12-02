"""Master League: the club chosen at event entry becomes the ML club (26 Oct). Idempotent.

Log (new player, 26 Oct 22:1x): the client sends the choice in CMD_SET_EVENT_ENTER
(event_id 1030006, is_first YES, select_team_id 173) and never sends CMD_CREATE_ML_EVENT_SQUAD.
v16 then shows the player's MAIN squad as the ML team, and the first CMD_SET_ML_EVENT_SQUAD_INFO activates
the career with it (team 1219). Fix in our adapter efx_ml_compat.py: on that first entry, create the ML club from
the chosen club's official roster (ml_rosters.json.gz) through the existing create_club path.
EFX panel: "Dat lai Master League" (backs up the ML save into efx_ml_state_backup, then clears it) for players who
already got the main squad. Backups of edited files: review\\ml-ranking\\backup-chon-doi\\.
  python tools\\sua_ml_chon_doi.py [--kiem-tra]"""
import shutil, sys
from pathlib import Path

EF = Path(__file__).resolve().parents[1]
MOD = Path(r'D:\PES2027\pes2027-mod') if sys.platform == 'win32' else EF.parent / 'PES2027' / 'pes2027-mod'
STAGE = EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi'
BACK = EF / 'review' / 'ml-ranking' / 'backup-chon-doi'
CHECK = '--kiem-tra' in sys.argv
COMPAT = [EF / 'source' / 'gateway-release' / 'work' / 'tools' / 'efx_ml_compat.py',
          STAGE / 'gateway-release' / 'work' / 'tools' / 'efx_ml_compat.py',
          EF / 'tools' / 'master_league' / 'efx_ml_compat.py']
PANELS = [MOD / 'ios' / 'efootxi' / 'efootxi_panel_ios.py', STAGE / 'efootxi_panel_ios.py', STAGE / 'bridge' / 'efootxi_panel_ios.py']
PAGES = [MOD / 'ios' / 'efootxi' / 'panel' / 'index.html', STAGE / 'panel' / 'index.html']

ENTER = '''

def enter_event(self, previous, mid, req):
    """26 Oct: the client picks the ML club in SET_EVENT_ENTER (is_first YES, select_team_id) and sends no
    CMD_CREATE_ML_EVENT_SQUAD; create the club from its official roster so the main squad is never used."""
    reply = previous(self, mid, req)
    try:
        if (req.get('event_id') != 1030006 or str(req.get('is_first') or '').upper() != 'YES'
                or not isinstance(reply, dict) or reply.get('result') != 'NOERR'):
            return reply
        team_id = int(req.get('select_team_id') or 0)
        state = _state(self)
        if team_id <= 0 or (state.get('phase') == 'ACTIVE' and state.get('club_roster_compat')):
            return reply
        if not _club_defaults()['teams'].get(str(team_id)):
            return reply
        import ml_event
        native = ml_event._native_team(self.conn, state)['squad']['squad_data']
        data = dict(squad_gameplan=copy.deepcopy(native.get('squad_gameplan') or {}))
        _club_members(self, team_id, data, default_roster=True)   # official roster + formation
        create = dict(msgid='CMD_CREATE_ML_EVENT_SQUAD', rqid=_internal_rqid(), event_id=1030006,
                      cpu_level=req.get('cpu_level'), squad_data=dict(selected_team_id=team_id, squad_data=data))
        out = create_club(self, previous, 'CMD_CREATE_ML_EVENT_SQUAD', create)
        _debug_log('CMD_SET_EVENT_ENTER#create', create, out)
    except Exception:  # noqa: BLE001 - never worse than the plain entry
        traceback.print_exc()
    return reply


HANDLERS = {
    'CMD_SET_EVENT_ENTER': enter_event,'''

RESET_PY = '''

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


def cmd_ml_native_info(conn, req, logic):'''

PAGE_OLD = "  $('#nml-refresh').onclick=pNativeML;\n"
PAGE_NEW = (PAGE_OLD + "  $('#main').insertAdjacentHTML('beforeend','<div class=\"row\"><button class=\"btn\" id=\"nml-reset\">Đặt lại Master League</button>"
            "<span class=\"mut\">Xóa CLB Master League hiện tại (có sao lưu) để chọn lại đội.</span></div>');\n"
            "  $('#nml-reset').onclick=e=>{const b=e.target;if(!b.dataset.c){b.dataset.c=1;b.textContent='Bấm lần nữa để xác nhận';"
            "b.classList.add('pri');setTimeout(()=>{delete b.dataset.c;b.textContent='Đặt lại Master League';b.classList.remove('pri')},4000);return}"
            "safe(async()=>{const r=await call('ml_native_reset');toast(r.message);pNativeML()})};\n")


def save(p, s, tag):
    if CHECK:
        print('  se ghi', p); return
    BACK.mkdir(parents=True, exist_ok=True)
    b = BACK / (tag + '__' + p.name)
    if not b.exists(): shutil.copy2(p, b)
    p.write_text(s, encoding='utf-8'); print('  ghi', p)


def main():
    for i, p in enumerate(COMPAT):
        s = p.read_text(encoding='utf-8')
        if 'def enter_event' in s:
            print('  da co', p); continue
        assert s.count('\nHANDLERS = {') == 1, p
        s = s.replace('\nHANDLERS = {', ENTER, 1); compile(s, p.name, 'exec'); save(p, s, 'compat%d' % i)
    for i, p in enumerate(PANELS):
        s = p.read_text(encoding='utf-8')
        if 'def cmd_ml_native_reset' in s:
            print('  da co', p); continue
        assert s.count('\n\ndef cmd_ml_native_info(conn, req, logic):') == 1 and "'ml_native_info': cmd_ml_native_info," in s, p
        s = s.replace('\n\ndef cmd_ml_native_info(conn, req, logic):', RESET_PY, 1)
        s = s.replace("'ml_native_info': cmd_ml_native_info,", "'ml_native_info': cmd_ml_native_info, 'ml_native_reset': cmd_ml_native_reset,", 1)
        assert 'import copy, json, time' in s, 'panel chua import time'
        compile(s, p.name, 'exec'); save(p, s, 'panel%d' % i)
    for i, p in enumerate(PAGES):
        s = p.read_text(encoding='utf-8')
        if 'nml-reset' in s:
            print('  da co', p); continue
        assert s.count(PAGE_OLD) == 1, p
        save(p, s.replace(PAGE_OLD, PAGE_NEW, 1), 'page%d' % i)
    print('xong' if not CHECK else 'kiem tra xong')


if __name__ == '__main__':
    main()
