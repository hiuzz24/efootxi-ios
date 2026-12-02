"""Master League fixes in our adapter efx_ml_compat.py (26 Oct). Idempotent; backups in review\\ml-ranking\\backup\\.

  1. CMD_GET_RANKING (ML_EVENT_* ranking types): after a Master League match the client shows the supporters
     ranking and keeps "Tiep theo" locked until a PUBLISHED ranking with rows arrives (Gemini's analysis of
     AUCMenuUserRankingBase). The gateway answered an empty NOERR, so the season could not continue.
     Rows: the league table from ml_event_match.ranking(state) (the same call the EFX panel uses),
     sorted by fans for ML_EVENT_FANS and by points otherwise. Other ranking types keep the normal reply.
  2. ML debug log: written to Documents/Efootxi-China-logs/ml_debug.log when EFOOTXI_DOCUMENTS is not set
     (it never is on iOS, so the log was never written). lay_log_tran_dau.bat now pulls it.
  3. Transfer market lists: every request logs how many players the list had before and after the client's
     search filter; when the filter removes every player, the whole list is shown instead of an empty screen.

  python tools\\sua_ml_xep_hang.py [--kiem-tra]    then dong_ipa_v17.bat"""
import shutil, sys
from pathlib import Path

EF = Path(__file__).resolve().parents[1]
BACK = EF / 'review' / 'ml-ranking' / 'backup'
CHECK = '--kiem-tra' in sys.argv
FILES = [EF / 'source' / 'gateway-release' / 'work' / 'tools' / 'efx_ml_compat.py',
         EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools' / 'efx_ml_compat.py']

LOG_OLD = """    home = os.environ.get('EFOOTXI_DOCUMENTS')
    if not home:
        return
    try:
        path = Path(home) / 'ml_debug.log'
"""
LOG_NEW = """    home = os.environ.get('EFOOTXI_DOCUMENTS')
    try:
        # 26 Oct: EFOOTXI_DOCUMENTS is not set on iOS; write beside the other EFX logs instead.
        path = Path(home) / 'ml_debug.log' if home else Path.home() / 'Documents' / 'Efootxi-China-logs' / 'ml_debug.log'
        path.parent.mkdir(parents=True, exist_ok=True)
"""

MARKET_OLD = """    search = req.get('search_info') if isinstance(req.get('search_info'), dict) else {}
    chosen = _sorted([i for i in items if _match(i, search)], search)
"""
MARKET_NEW = """    search = req.get('search_info') if isinstance(req.get('search_info'), dict) else {}
    kept = [i for i in items if _match(i, search)]
    if items and not kept:
        kept = list(items)   # 26 Oct: a search field we read wrongly must not leave the market empty
    chosen = _sorted(kept, search)
    _debug_log(mid + '#counts', dict(search=search, start_index=req.get('start_index')),
               dict(total=len(items), after_filter=len(chosen)))
"""

RANK_FUNC = '''

# --- supporters / league ranking after a Master League match (26 Oct) ---------------

def _ranking_rows(self):
    import ml_event_match
    import ziru_data
    state = _state(self)
    team = int(state.get('team_id') or 0)
    table = []
    try:
        table = list(ml_event_match.ranking(state) or []) if team else []
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    rows = []
    for r in table:
        if not isinstance(r, dict):
            continue
        tid = int(r.get('team_id') or 0)
        if not tid:
            continue
        g = lambda k: int(r.get(k) or 0)  # noqa: E731
        rows.append(dict(team_id=tid, team_name=ziru_data.team_label(tid) or 'Team %d' % tid, is_user=tid == team,
                         winning_points=g('winning_points') or g('points'), wins=g('wins'), draws=g('draws'),
                         losses=g('losses'), goals=g('goals'), goals_against=g('goals_against'),
                         diff=g('diff') or g('goals') - g('goals_against')))
    if team and not any(x['is_user'] for x in rows):
        rows.insert(0, dict(team_id=team, team_name=ziru_data.team_label(team) or 'Team %d' % team, is_user=True,
                            winning_points=0, wins=0, draws=0, losses=0, goals=0, goals_against=0, diff=0))
    fans = int(state.get('fans') or 0)
    for x in rows:
        x['fans'] = fans if x['is_user'] else 1000 + x['wins'] * 300 + x['draws'] * 100 + x['goals'] * 10
    return rows


def ranking(self, previous, mid, req):
    options = [o for o in (req.get('ranking_option_list') or []) if isinstance(o, dict)]
    if not options or not all(str(o.get('ranking_type') or '').startswith('ML_EVENT') for o in options):
        return previous(self, mid, req)
    try:
        import time
        import club_store as store
        rows = _ranking_rows(self)
        try:
            user_name = store.get_meta(self.conn, 'user_name', '') or 'EFX'
        except Exception:  # noqa: BLE001
            user_name = 'EFX'
        user_id = int(req.get('user_id') or 0)
        now = int(time.time())
        lists = []
        for opt in options:
            kind = opt['ranking_type']
            if kind == 'ML_EVENT_FANS':
                order = sorted(rows, key=lambda x: (-x['fans'], -x['winning_points'], -x['diff'], x['team_id']))
            else:
                order = sorted(rows, key=lambda x: (-x['winning_points'], -x['diff'], -x['goals'], x['team_id']))
            data = []
            for rank, x in enumerate(order, 1):
                mine = x['is_user']
                score = x['fans'] if kind == 'ML_EVENT_FANS' else x['winning_points']
                data.append(dict(
                    rank=rank,
                    user_info=dict(user_id=user_id if mine else 0, user_name=user_name if mine else x['team_name'],
                                   platform='IOS', is_deleted='NO',
                                   avatar=dict(is_already_set='NO', player_id=0, special_id=0, background_id=0,
                                               special_id_background=0, is_enable_player='NO')),
                    team_id=x['team_id'], selected_team_id=x['team_id'], team_name=x['team_name'],
                    rating=score, value=score, record=score, winning_points=x['winning_points'],
                    match_num=x['wins'] + x['draws'] + x['losses'], wins=x['wins'], losses=x['losses'],
                    draws=x['draws'], goals=x['goals'], goals_against=x['goals_against'], diff=x['diff'],
                    trophy_type=0, accomplished_time=0, is_com='NO' if mine else 'YES', is_myself='YES' if mine else 'NO'))
            lists.append(dict(date=now, ranking_type=kind, ranking_state='STATE_PUBLISHED', total_rank_num=len(data),
                              is_exist_myself='YES' if any(x['is_user'] for x in rows) else 'NO',
                              start_index=int(opt.get('start_index') or 0), ranking_data_list=data))
        reply = dict(result='NOERR', msgid=mid, rqid=req.get('rqid'), online_last_update=now, ranking_data_lists=lists)
        _debug_log(mid, req, reply)
        return reply
    except Exception:  # noqa: BLE001 - never worse than the normal reply
        traceback.print_exc()
        return previous(self, mid, req)


HANDLERS = {
    'CMD_GET_RANKING': ranking,'''


def main():
    for p in FILES:
        s = o = p.read_text(encoding='utf-8')
        if 'def _ranking_rows' not in s:
            assert s.count('\nHANDLERS = {') == 1, '%s: khong tim thay HANDLERS' % p
            s = s.replace('\nHANDLERS = {', RANK_FUNC, 1)
        if "Efootxi-China-logs' / 'ml_debug.log'" not in s:
            assert s.count(LOG_OLD) == 1, '%s: khong tim thay _debug_log' % p
            s = s.replace(LOG_OLD, LOG_NEW, 1)
        if '#counts' not in s:
            assert s.count(MARKET_OLD) == 1, '%s: khong tim thay market_players' % p
            s = s.replace(MARKET_OLD, MARKET_NEW, 1)
        if s == o:
            print('  da co', p); continue
        compile(s, p.name, 'exec')
        if CHECK:
            print('  se ghi', p); continue
        BACK.mkdir(parents=True, exist_ok=True)
        b = BACK / (p.parents[3].name + '__' + p.name)
        if not b.exists(): shutil.copy2(p, b)
        p.write_text(s, encoding='utf-8'); print('  ghi', p)
    bat = EF / 'lay_log_tran_dau.bat'
    t = bat.read_bytes()
    if b'ml_debug.log' not in t:
        t = t.replace(b'livedata.jsonl) do (', b'livedata.jsonl ml_debug.log) do (')
        assert b'ml_debug.log' in t
        print('  se ghi' if CHECK else '  ghi', bat)
        if not CHECK: bat.write_bytes(t)
    print('xong' if not CHECK else 'kiem tra xong')


if __name__ == '__main__':
    main()
