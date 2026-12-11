"""Native iOS UCL screen data and exactly-once championship prize claims."""
import copy,time,sqlite3
import ucl36 as u
PRIZE=1_000_000
_native_sidecar=None

def install(logic):
    c=logic.conn
    if c.in_transaction:raise u.rules.UclError('Hãy đóng màn hiện tại rồi thử lại.')
    c.execute('CREATE TABLE IF NOT EXISTS ios_ucl36_prizes(instance TEXT PRIMARY KEY,gp INTEGER NOT NULL,claimed_at INTEGER NOT NULL,mode TEXT NOT NULL)');c.commit()

def claim(logic,instance):
    c=logic.conn
    if not isinstance(instance,str) or not 1<=len(instance)<=64:raise u.rules.UclError('Danh hiệu không hợp lệ.')
    if c.in_transaction:raise u.rules.UclError('Đang lưu dữ liệu. Hãy thử lại.')
    c.execute('BEGIN IMMEDIATE')
    try:
        honour=c.execute('select team_id from ios_ucl36_honours where instance=?',(instance,)).fetchone()
        if not honour:raise u.rules.UclError('Chưa có danh hiệu vô địch này.')
        old=c.execute('select gp,mode from ios_ucl36_prizes where instance=?',(instance,)).fetchone()
        if old:c.commit();return dict(already_claimed=True,gp=old[0],mode=old[1])
        fixed=u.store.get_meta(c,'account_resource_fixed','');balance=int(u.store.get_meta(c,'gp','0'))
        if not 0<=balance<=2**31-1:raise u.rules.UclError('Số dư GP không hợp lệ; tiến trình được giữ nguyên.')
        amount=0 if fixed else min(PRIZE,2**31-1-balance);mode='fixed' if fixed else 'credited'
        if amount:u.store.set_meta(c,'gp',str(balance+amount))
        c.execute('insert into ios_ucl36_prizes values(?,?,?,?)',(instance,amount,int(time.time()),mode));c.commit();return dict(already_claimed=False,gp=amount,mode=mode)
    except Exception:c.rollback();raise

def _row(title,detail='',**kw):return dict(title=title,detail=detail,**kw)

def model(logic,req):
    tab=req.get('tab',0);own_only=req.get('own_only',True)
    if type(tab)is not int or tab not in range(5) or type(own_only)is not bool:raise u.rules.UclError('Màn giải đấu không hợp lệ.')
    data=u.view(logic);s=u.state(logic.conn);sections=[];action='create' if not s else 'prepare' if data['alive'] else 'new'
    def name(i):return next((t['name'] for t in data['clubs'] if t['id']==i),'Chưa xác định')
    def section(title,rows):sections.append(dict(title=title,rows=rows))
    if not s:
        section('Bắt đầu Champions League',[_row('Chọn CLB đại diện','Thi đấu bằng cầu thủ và chiến thuật trong Đội của tôi.')])
        section('Thể thức',[_row('36 đội · 8 lượt phân hạng','4 trận sân nhà, 4 trận sân khách; mỗi đối thủ gặp một lần.'),_row('Top 8 vào vòng 16 đội','Hạng 9–24 đá play-off. Hạng 25–36 bị loại.'),_row('Loại trực tiếp hai lượt','Không tính bàn thắng sân khách. Chung kết một trận.')])
    elif tab==0:
        if s['phase']=='complete':section('Kết quả giải',[_row(name(s['champion'])+' vô địch','Á quân: '+name(s['runner_up']),trophy=s['champion']==s['user_team'])])
        elif not data['alive']:section('Giải đấu đã kết thúc với đội bạn',[_row('Bị loại','Lịch, bảng xếp hạng và kết quả đã được giữ lại.')])
        else:
            m=data['next']
            if m:
                detail=u.STAGES[m['stage']]+(' · Lượt '+str(m['leg']) if m['legs']==2 else ' · Lượt '+str(m['round']) if m['stage']=='league' else '')
                section('Trận tiếp theo',[_row(name(m['home'])+' — '+name(m['away']),detail,kind='match',home_id=m['home'],away_id=m['away'],home_name=name(m['home']),away_name=name(m['away']),score='VS')])
                if m['leg']==2:
                    f=next(x for x in s['matches'] if x['id']==m['first']);section('Kết quả lượt đi',[_row(name(f['home'])+' '+ '–'.join(map(str,f['result']['score']))+' '+name(f['away']),'Hòa tổng tỷ số: hiệp phụ rồi luân lưu.')])
            else:section('Vòng tiếp theo',[_row('Bạn được miễn vòng play-off','Bấm Chuẩn bị trận để mô phỏng các trận còn lại và chuyển vòng.')])
        section('Đội của bạn',[_row(name(s['user_team']),'Đội hình Đội của tôi · AI Legend'),_row('Quay lại sự kiện để thi đấu','Bấm Chuẩn bị trận, sau đó đóng màn này và bấm Bắt đầu trong game.')])
    elif tab==1:
        table=data['table']
        for lo,hi,label in ((1,8,'Vào vòng 16 đội'),(9,24,'Dự play-off'),(25,36,'Ngoài nhóm đi tiếp')):
            rows=[]
            for r in table[lo-1:hi]:
                title=f"{r['rank']}. {name(r['team'])}"+(' · Bạn' if r['team']==s['user_team'] else '')
                detail=f"{r['played']} trận · {r['w']} thắng · {r['d']} hòa · {r['l']} thua   |   BT {r['gf']} · BB {r['ga']} · HS {r['gd']:+}   |   {r['points']} điểm"
                rows.append(_row(title,detail,own=r['team']==s['user_team'],kind='standing',team_id=r['team'],team_name=name(r['team']),rank=r['rank'],played=r['played'],won=r['w'],drawn=r['d'],lost=r['l'],gd=r['gd'],points=r['points']))
            section(label,rows)
    elif tab==2:
        groups={}
        for m in s['matches']:
            if own_only and s['user_team'] not in (m['home'],m['away']):continue
            key=u.STAGES[m['stage']]+(' · Lượt '+str(m['round']) if m['stage']=='league' else '')
            r=m['result'];score=' — ' if not r else ' '+ '–'.join(str(r['score'][i]+(r['extra'] or [0,0])[i]) for i in (0,1))+' '
            detail='Chưa thi đấu' if not r else 'Đã kết thúc'
            if m['legs']==2:detail='Lượt '+str(m['leg'])+' · '+detail
            if r and m['leg']==2:detail+=' · Tổng '+ '–'.join(map(str,r['total']))
            if r and r['penalties']:detail+=' · Luân lưu '+ '–'.join(map(str,r['penalties']))
            groups.setdefault(key,[]).append(_row(name(m['home'])+score+name(m['away']),detail,own=s['user_team'] in (m['home'],m['away']),kind='match',home_id=m['home'],away_id=m['away'],home_name=name(m['home']),away_name=name(m['away']),score=score.strip() or 'VS'))
        for title,rows in groups.items():section(title,rows)
    elif tab==3:
        for stage in ('playoff','r16','quarter','semi','final'):
            rows=[]
            for m in s['matches']:
                if m['stage']!=stage or m['leg']!=1:continue
                second=next((x for x in s['matches'] if x.get('first')==m['id']),None);end=second or m;r=end['result']
                title=name(m['home'])+' — '+name(m['away']);detail='Chưa kết thúc cặp đấu'
                if r:
                    score=r['total'][::-1] if second else r['total'];detail=('Tổng hai lượt: ' if second else 'Tỷ số: ')+'–'.join(map(str,score))+' · Đi tiếp: '+name(r['winner'])
                    if r['penalties']:detail+=' (luân lưu)'
                rows.append(_row(title,detail,own=s['user_team'] in (m['home'],m['away']),kind='tie',home_id=m['home'],away_id=m['away'],home_name=name(m['home']),away_name=name(m['away']),score='–'.join(map(str,score)) if r else 'VS'))
            section(u.STAGES[stage],rows or [_row('Chưa bốc thăm','Cặp đấu xuất hiện khi vòng trước có đủ kết quả.')])
    elif tab==4:
        rows=[]
        for instance,team,won in logic.conn.execute('select instance,team_id,won_at from ios_ucl36_honours order by won_at desc'):
            receipt=logic.conn.execute('select gp,mode from ios_ucl36_prizes where instance=?',(instance,)).fetchone()
            detail='Đã nhận thưởng' if receipt else 'Nhận thưởng vô địch: tối đa 1.000.000 GP'
            if receipt and receipt[1]=='fixed':detail='Đã nhận danh hiệu · GP đang được đặt cố định'
            rows.append(_row(name(team)+' · Vô địch Champions League',detail,trophy=True,claim=instance if not receipt else ''))
        section('Danh hiệu & phần thưởng',rows or [_row('Chưa có danh hiệu','Vô địch giải để lưu cúp và nhận thưởng tại đây.')])
    side_rows=[]
    if s:
        for m in s['matches']:
            if m['stage']!='league' or s['user_team'] not in (m['home'],m['away']):continue
            r=m['result'];score='–'.join(map(str,r['score'])) if r else 'VS'
            side_rows.append(_row(name(m['home'])+' '+score+' '+name(m['away']), 'Lượt '+str(m['round'])+' · '+('Đã kết thúc' if r else 'Chưa thi đấu'),kind='match',home_id=m['home'],away_id=m['away'],home_name=name(m['home']),away_name=name(m['away']),score=score))
    return dict(title='Champions League',subtitle=data.get('phase_label','36 đội'),sections=sections,side_sections=[dict(title='8 trận của bạn',rows=side_rows)],tab=tab,own_only=own_only,primary_action=action,instance=data.get('instance'),clubs=data['clubs'],own=data.get('own'),native_ui=True,visual_revision=2)

def open_native(logic):
    global _native_sidecar
    try:
        import ctypes,sys
        from pathlib import Path
        ios=sys.modules.get('efootxi_ios');bundle=getattr(ios,'_bundle',None)
        if bundle is None:return False
        library=Path(bundle).parent/'Frameworks/EfootxiUcl.dylib'
        if not library.is_file():return False
        if _native_sidecar is None:_native_sidecar=ctypes.CDLL(str(library))
        show=_native_sidecar.efootxi_ucl_present_v1;show.argtypes=[];show.restype=ctypes.c_int
        return show()==1
    except (OSError,AttributeError):return False
