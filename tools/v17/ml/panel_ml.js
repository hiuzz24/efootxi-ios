// ---------------- My League+ (Master League)
let mq='', mlSub='home';
const POS=['GK','CB','LB','RB','DMF','CMF','LMF','RMF','AMF','LWF','RWF','SS','CF'];
const eur=n=>{n=+n||0;const s=n<0?'-':'';n=Math.abs(n);return s+(n>=1e6?'€'+(n/1e6).toFixed(1)+'M':'€'+Math.round(n/1e3)+'K')};
const tbl=(heads,rows)=>`<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:13px"><tr>${heads.map(h=>`<th style="text-align:left;color:var(--mut);padding:3px 5px;white-space:nowrap">${h}</th>`).join('')}</tr>${rows.join('')}</table></div>`;
const td=(v,st='')=>`<td style="padding:3px 5px;white-space:nowrap;${st}">${v}</td>`;
async function pML(){
  const d=await safe(()=>call('ml_info')); if(!d) return; const s=d.season, c=d.settings;
  const SUB=[['home','Tổng quan'],['squad','Đội & hợp đồng'],['market','Chuyển nhượng'],['academy','Học viện'],['cups','Cúp'],['news','Tin chuyển nhượng'],['cfg','Cài đặt']];
  const own=s?((s.table.find(r=>r.team===s.team)||{}).name||s.team):'My League';
  $('#main').innerHTML=`<div class="row"><b style="font-size:16px">${esc(own)}</b>${s?`<span class="mut">Mùa ${s.season} · ${esc(s.competition_name)}${s.super_league?' (SIÊU GIẢI)':''} · trận ${Math.min(s.fixture,s.fixtures)}/${s.fixtures} · ${esc(s.cpu_level)}</span>`:''}<span>Ngân sách <b id="money" style="color:${d.money<0?'var(--bad)':'var(--acc)'}">${eur(d.money)}</b></span></div>
  <div class="row" id="sub">${SUB.map(([k,l])=>`<button class="btn sm ${k==mlSub?'pri':''}" data-s="${k}">${l}</button>`).join('')}</div><div id="mlb"></div>`;
  $('#sub').onclick=e=>{const k=e.target.dataset.s;if(k){mlSub=k;pML()}};
  const B=$('#mlb'), money=v=>{if(v!==undefined){$('#money').textContent=eur(v)}};
  if(!s&&!['cfg','market'].includes(mlSub)){B.innerHTML='<div class="mut">Chưa chọn đội My League. Vào chế độ My League trong game, chọn đội rồi mở lại bảng.</div>';return}
  if(mlSub==='home'){
    const t=s.table.map(r=>`<tr style="${r.team===s.team?'color:var(--acc);font-weight:700':''}">${td(r.rank)}${td(esc(r.name))}${td(r.pts)}${td(r.w+'-'+r.d+'-'+r.l)}${td(r.gd)}${td(r.strength)}</tr>`);
    const cups=Object.values(s.cups||{}).map(k=>`<div class="mut">${esc(k.name)}: ${k.status==='champion'?'🏆 VÔ ĐỊCH':k.status==='out'?'đã bị loại':'đang tham dự'}</div>`).join('')||'<div class="mut">Mùa này không có cúp (bật trong Cài đặt, áp dụng mùa sau).</div>';
    const hist=s.history.length?s.history.slice().reverse().map(h=>`<div class="mut">Mùa ${h.season}: ${esc(h.competition_name)}${h.super_league?' (Siêu giải)':''} – hạng ${h.rank}/${h.teams}${h.promoted?' ⬆ lên hạng':''}${h.relegated?' ⬇ xuống hạng':''} · vô địch ${esc(h.champion_name)}${h.cups?Object.entries(h.cups).map(([k,v])=>` · ${k==='cl'?'C1':'Cúp'}: ${esc(v)}`).join(''):''} · thưởng ${eur(h.bonus)}</div>`).join(''):'<div class="mut">Chưa có mùa nào kết thúc.</div>';
    B.innerHTML=`<h3>Cúp</h3>${cups}${s.cl_next?'<div class="mut">Đã giành vé Champions League mùa sau.</div>':''}
    <h3>Thu chi gần đây</h3>${d.ledger.slice(0,12).map(e=>`<div class="row" style="margin:0"><span class="mut" style="flex:1">M${e.season} · ${esc(e.text)}</span><b style="color:${e.amount<0?'var(--bad)':'var(--acc)'}">${e.amount?eur(e.amount):''}</b></div>`).join('')||'<div class="mut">Chưa có.</div>'}
    <div class="mut" style="margin-top:4px">Quỹ lương đội hình: ${eur(d.wage_bill)}/mùa (trừ dần sau mỗi trận giải).</div>
    <h3>Bảng xếp hạng</h3>${tbl(['#','Đội','Đ','T-H-B','HS','Sức mạnh'],t)}<h3>Lịch sử</h3>${hist}`;
  }
  if(mlSub==='squad'){
    const offers=d.offers.length?d.offers.map(o=>`<div class="item"><div class="n"><div>${esc(o.team_name)} hỏi mua ${esc(o.name)}</div><div class="mut">Giá ${eur(o.fee)}</div></div><button class="btn sm pri" data-o="${o.id}" data-a="1">Bán</button><button class="btn sm" data-o="${o.id}" data-a="0">Từ chối</button></div>`).join(''):'<div class="mut">Chưa có đề nghị. CLB khác hỏi mua ở kỳ chuyển nhượng giữa mùa và đầu mùa.</div>';
    const rows=d.contracts.map(p=>`<tr>${td(`<b style="color:var(--acc)">${p.rating}</b>`)}${td(esc(p.name))}${td(POS[p.position]||'?')}${td(p.age)}${td(eur(p.value))}${td(eur(p.wage))}${td(p.until<s.season?'<span style="color:var(--bad)">hết hạn</span>':'M'+p.until)}${td((p.growth>0?'+':'')+(p.growth||'')+(p.potential?' / tiềm năng '+p.potential:''))}${td(`<select data-y="${p.id}:${p.serial}" style="padding:3px">${[1,2,3,4,5].map(y=>`<option>${y}</option>`).join('')}</select> <button class="btn sm" data-r="${p.id}:${p.serial}">Gia hạn</button> <button class="btn sm" data-x="${p.id}:${p.serial}" ${p.locked?'disabled':''}>Bán</button>`)}</tr>`);
    const gr=d.growth.length?d.growth.map(g=>`<span class="mut">${esc(g.name)} (${g.age}t) ${g.before}→<b style="color:${g.after>=g.before?'var(--acc)':'var(--bad)'}">${g.after}</b></span>`).join(' · '):'';
    B.innerHTML=`<h3>Đề nghị mua cầu thủ</h3><div class="list" id="ofs">${offers}</div>
    <h3>Đội hình My League (${d.contracts.length} người · lương ${eur(d.wage_bill)}/mùa)</h3><div class="mut">Hợp đồng tính cho các cầu thủ trong đội hình My League. Bán ngay được 85% giá trị. Hết hạn thì tự gia hạn (tắt trong Cài đặt thì cầu thủ rời CLB).</div>
    ${tbl(['','Cầu thủ','VT','Tuổi','Giá trị','Lương/mùa','Hết hạn','Phát triển',''],rows)}${gr?`<h3>Phát triển mùa trước</h3><div>${gr}</div>`:''}`;
    B.onclick=e=>{const o=e.target.closest('button[data-o]'),r=e.target.closest('button[data-r]'),x=e.target.closest('button[data-x]');
      if(o) safe(async()=>{const q=await call('ml_offer',{offer:o.dataset.o,accept:o.dataset.a==='1'});toast(q.message);pML()});
      if(r) safe(async()=>{const [id,serial]=r.dataset.r.split(':').map(Number);const y=+document.querySelector(`select[data-y="${r.dataset.r}"]`).value;const q=await call('ml_renew',{id,serial,years:y});toast(q.message);pML()});
      if(x&&!x.dataset.c){x.dataset.c=1;x.textContent='Chắc chắn?';x.classList.add('pri');setTimeout(()=>{delete x.dataset.c;x.textContent='Bán';x.classList.remove('pri')},3000)}
      else if(x) safe(async()=>{const [id,serial]=x.dataset.x.split(':').map(Number);const q=await call('ml_sell',{id,serial});toast(q.message);pML()})};
  }
  if(mlSub==='market'){
    B.innerHTML=`<div class="row"><input type="search" id="q" placeholder="Tên cầu thủ…" value="${esc(mq)}"><label>Hợp đồng</label><select id="yr">${[1,2,3,4,5].map(y=>`<option ${y==3?'selected':''}>${y}</option>`).join('')}</select><span class="mut">mùa</span><button class="btn" id="go">Tìm</button></div><div class="mut">Giá theo chỉ số và tuổi; lương/mùa = 12% giá trị.</div><div class="list" id="l"></div>`;
    const run=()=>safe(async()=>{mq=$('#q').value;const r=await call('ml_market',{query:mq});money(r.money);
      $('#l').innerHTML=r.cards.map(x=>`<div class="item"><div class="ovr">${x.overall??''}</div><div class="n"><div>${esc(x.name)}</div><div class="mut">${x.kind} · ${x.position} · ${x.age}t · ${eur(x.ml_price)} · lương ${eur(x.ml_wage)}</div></div><button class="btn sm" data-c="${x.card_id}">Mua</button></div>`).join('')||'<div class="mut">Không thấy</div>'});
    $('#go').onclick=run;$('#q').onkeydown=e=>{if(e.key==='Enter')run()};
    $('#l').onclick=e=>{const b=e.target.closest('button[data-c]');if(b)safe(async()=>{const r=await call('ml_buy',{card_id:b.dataset.c,years:+$('#yr').value});money(r.money);toast(r.message)})};
    if(mq) run();
  }
  if(mlSub==='academy'){
    B.innerHTML=`<div class="mut">Mỗi mùa học viện giới thiệu ${d.academy.length||3} cầu thủ trẻ (≤19 tuổi). Ký hợp đồng 3 mùa; cầu thủ trẻ tăng chỉ số mỗi mùa đến khi chạm tiềm năng.</div><div class="list">${d.academy.map(p=>`<div class="item"><div class="ovr">${p.rating}</div><div class="n"><div>${esc(p.name)}</div><div class="mut">${POS[p.position]||'?'} · ${p.age} tuổi · tiềm năng ${p.potential} · ${eur(p.fee)}</div></div><button class="btn sm" data-p="${p.pid}">Ký</button></div>`).join('')||'<div class="mut">Hết cầu thủ trẻ mùa này.</div>'}</div>`;
    B.onclick=e=>{const b=e.target.closest('button[data-p]');if(b)safe(async()=>{const r=await call('ml_sign',{pid:+b.dataset.p});toast(r.message);pML()})};
  }
  if(mlSub==='cups'){
    const cups=Object.values(s.cups||{});
    B.innerHTML=cups.length?cups.map(k=>`<h3>${esc(k.name)} · ${k.teams} đội · ${k.status==='champion'?'🏆 vô địch':k.status==='out'?'đã bị loại':'đang tham dự'}</h3>${k.rounds.map(r=>`<div style="margin:6px 0"><b>${esc(r.name)}</b> <span class="mut">(trận ${r.fixture} của mùa)</span>${r.matches.length?r.matches.map(m=>{const me=m.home===s.team||m.away===s.team;return `<div class="mut" style="${me?'color:var(--acc)':''}">${m.winner===m.home?'<b>':''}${esc(m.home_name)}${m.winner===m.home?'</b>':''} ${m.score?m.score.join(' - '):'vs'} ${m.winner===m.away?'<b>':''}${esc(m.away_name)}${m.winner===m.away?'</b>':''}${m.pens?' (luân lưu)':''}</div>`}).join(''):'<div class="mut">Chờ vòng trước</div>'}</div>`).join('')}`).join(''):'<div class="mut">Mùa này không có cúp. Bật "Cúp quốc gia & Champions League" trong Cài đặt, áp dụng từ mùa sau.</div>';
    B.insertAdjacentHTML('beforeend','<div class="mut" style="margin-top:8px">Các vòng cúp xen vào lịch thi đấu, đá như trận thường trong game, không tính vào bảng xếp hạng. Hòa thì phân định bằng luân lưu.</div>');
  }
  if(mlSub==='news'){
    B.innerHTML=d.news.length?d.news.map(m=>`<div class="mut">M${m.season}${m.tag==='mid'?' (giữa mùa)':''}: <b style="color:var(--txt)">${esc(m.name)}</b> ${esc(m.frm_name)} → ${esc(m.to_name)} · ${eur(m.fee)}${m.back_name?` · ${esc(m.back_name)} đi theo chiều ngược lại`:''}</div>`).join(''):'<div class="mut">Chưa có kỳ chuyển nhượng nào. Các CLB máy mua bán ở giữa mùa và đầu mỗi mùa mới.</div>';
  }
  if(mlSub==='cfg'){
    const opts=[['cpu_cards','Đội máy ra sân bằng thẻ đã buff, đủ 10 skill (bản Buff)'+(d.buffed?'':' – bản Gốc không áp dụng')],['finance','Tài chính: ngân sách, lương, hợp đồng, đề nghị mua'],['auto_renew','Tự gia hạn hợp đồng hết hạn (tắt: cầu thủ hết hạn rời CLB)'],['growth','Cầu thủ phát triển theo tuổi mỗi mùa (thẻ thường; thẻ huyền thoại/đặc biệt giữ nguyên chỉ số)'],['ai_transfers','CLB máy mua bán cầu thủ với nhau'],['cups','Cúp quốc gia & Champions League (áp dụng từ mùa sau)'],['super_league','Vô địch giải lớn → mùa sau đá Siêu giải (20 CLB mạnh nhất châu Âu)'],['auto_level','Vô địch → tự tăng độ khó mùa sau'],['realistic_results','Kết quả các đội khác theo sức mạnh đội hình']];
    B.innerHTML=opts.map(([k,l])=>`<div class="row"><label><input type="checkbox" data-k="${k}" ${c[k]?'checked':''}> ${l}</label></div>`).join('')+`<div class="row"><button class="btn pri" id="cs">Lưu</button></div><div class="mut">Lên/xuống hạng (3 đội): Ligue 1 ↔ Ligue 2, J1 ↔ J2, MLS ↔ USL. Vé Champions League: top 4 giải lớn, top 8 Siêu giải, vô địch giải hạng nhất hoặc vô địch C1.</div>`;
    $('#cs').onclick=()=>safe(async()=>{const st={};document.querySelectorAll('#mlb input[data-k]').forEach(i=>st[i.dataset.k]=i.checked);const r=await call('ml_settings',{settings:st});toast(r.message)});
  }
}
