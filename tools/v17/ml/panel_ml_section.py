# ---------------------------------------------------------------- My League+ (Master League)
def _ml():
    import my_league as ML, my_league_plus as plus
    return ML, plus


def _ml_season(ML, conn):
    s = ML.state(conn)
    return s, (s['season'] if s else 0)


def _tx(conn):
    conn.execute('BEGIN IMMEDIATE')


def cmd_ml_info(conn, req, logic):
    ML, plus = _ml()
    labels = _names()[0]
    return plus.view(conn, ML.state(conn), ML.ranking, names=lambda pid: _card_name(conn, pid, labels))


def cmd_ml_settings(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    with conn:
        cfg = plus.set_settings(conn, req.get('settings') or {})
        st = ML.state(conn)
        if st is not None and st.get('plus_realistic', True) != cfg['realistic_results']:
            st['plus_realistic'] = cfg['realistic_results']; ML.save(conn, st)
    return dict(settings=cfg, message='Đã lưu cài đặt. Cúp bật/tắt áp dụng từ mùa sau.')


def cmd_ml_market(conn, req, logic):
    ML, plus = _ml()
    res = cmd_search_cards(conn, req, logic)
    for c in res['cards']:
        c['age'] = plus.card_age(c['card_id'])
        c['ml_price'] = plus.value(c.get('overall'), c['age'])
        c['ml_wage'] = plus.wage(c['ml_price'])
    res['money'] = plus.career(conn)['money']
    return res


def _grant_payload(conn, card, cid, source):
    """Insert one owned copy of a card payload (own transaction); returns the stored player."""
    import club_store as store
    pid = int(cid)
    conn.execute('BEGIN IMMEDIATE')
    try:
        maximum = conn.execute('SELECT COALESCE(MAX(serial),0) FROM gameplayers WHERE id=?', (pid,)).fetchone()[0]
        next_row = conn.execute('SELECT next_serial FROM managed_serials WHERE card_id=?', (str(cid),)).fetchone()
        serial = (store.player_identity.allocate(conn) if store.player_identity.enabled(conn)
                  else max(maximum + 1, next_row[0] if next_row else 1, 1))
        conn.execute('INSERT INTO managed_serials VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET next_serial=excluded.next_serial', (str(cid), serial + 1))
        player = copy.deepcopy(card); player['gameplayer_id'] = {'id': pid, 'serial': serial}
        for field in ('games', 'goal', 'assist', 'red_card'): player[field] = 0
        player['acquisition_date'] = int(time.time()); player['is_lock'] = 'NO'
        if not store.add_player(conn, player, source):
            raise ValueError('Không thêm được thẻ (trùng serial), thử lại')
        got = store.player_by_key(conn, pid, player['gameplayer_id']['serial'])
        store.log_event(conn, source, {'card_id': str(cid)})
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return got


def _years(req):
    return _int(req.get('years', 3), 'số mùa hợp đồng', 1, 5)


def cmd_ml_buy(conn, req, logic):
    import club_store as store, managed_card_pool
    ML, plus = _ml()
    _guard(logic)
    cid = str(_int(req.get('card_id'), 'card id', 1)); years = _years(req)
    card = managed_card_pool.library_entry(conn, cid)
    if card is None: raise ValueError('Không có thẻ này')
    rating = _rating(card.get('parameters') or []); age = plus.card_age(cid)
    cost = plus.value(rating, age)
    if plus.career(conn)['money'] < cost:
        raise ValueError('Không đủ tiền (%s / %s). Thắng trận, về đích cao hoặc bán cầu thủ để có thêm tiền.' % (
            plus.money_text(plus.career(conn)['money']), plus.money_text(cost)))
    got = _grant_payload(conn, card, cid, 'my_league_transfer')
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        plus.book(c, season, 'Mua %s' % _card_name(conn, cid), -cost)
        plus.sign(c, int(cid), got['gameplayer_id']['serial'], season, _rating(got.get('parameters') or []), age, years)
        plus.save_career(conn, c)
        store.log_event(conn, 'my_league_transfer', {'card_id': cid, 'cost': cost, 'years': years})
        conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'],
                message='Đã mua (%s, hợp đồng %d mùa). Thêm cầu thủ vào đội hình My League trong game.' % (plus.money_text(cost), years))


def _owned_card(conn, req):
    player = _player(conn, req)
    if player.get('is_lock') == 'YES':
        raise ValueError('Cầu thủ đang bị khoá, mở khoá trong game trước.')
    return player


def cmd_ml_sell(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    player = _owned_card(conn, req); pid, serial = player['gameplayer_id']['id'], player['gameplayer_id']['serial']
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn); k = c['contracts'].get('%d:%d' % (pid, serial))
        age = plus.age_now(k, season) if k else plus.card_age(pid)
        fee = int(round(plus.value(_rating(player.get('parameters') or []), age) * .85, -4))
        name = _card_name(conn, pid)
        plus.release_in_tx(conn, [(pid, serial)])
        c['contracts'].pop('%d:%d' % (pid, serial), None)
        c['offers'] = [o for o in c['offers'] if (o['pid'], o['serial']) != (pid, serial)]
        plus.book(c, season, 'Bán %s' % name, fee)
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'], message='Đã bán %s (+%s).' % (name, plus.money_text(fee)))


def cmd_ml_offer(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    oid = str(req.get('offer') or ''); accept = bool(req.get('accept'))
    s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        offer = next((o for o in c['offers'] if o['id'] == oid), None)
        if offer is None: raise ValueError('Lời đề nghị đã hết hạn')
        c['offers'] = [o for o in c['offers'] if o['id'] != oid]
        msg = 'Đã từ chối.'
        if accept:
            import club_store as store
            player = store.player_by_key(conn, offer['pid'], offer['serial'])
            if not player: raise ValueError('Cầu thủ không còn trong CLB')
            if player.get('is_lock') == 'YES': raise ValueError('Cầu thủ đang bị khoá, mở khoá trong game trước.')
            name = _card_name(conn, offer['pid'])
            plus.release_in_tx(conn, [(offer['pid'], offer['serial'])])
            c['contracts'].pop('%d:%d' % (offer['pid'], offer['serial']), None)
            base = int(offer['pid']) & 0xFFFFFFF
            if plus.player_position(base) is not None:          # the buyer's roster gains the native player
                r = plus.roster(None, offer['team'])
                if base not in r:
                    c['world']['rosters'][str(offer['team'])] = r + [base]
            c['world']['moves'].append(dict(pid=int(offer['pid']), frm=s['team_id'] if s else 0, to=offer['team'],
                                            fee=offer['fee'], back=None, season=season, tag='offer'))
            plus.book(c, season, 'Bán %s cho %s' % (name, ziru_data_label(offer['team'])), offer['fee'])
            msg = 'Đã bán %s (+%s).' % (name, plus.money_text(offer['fee']))
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'], message=msg)


def ziru_data_label(team):
    import ziru_data
    return ziru_data.team_label(team)


def cmd_ml_renew(conn, req, logic):
    ML, plus = _ml()
    _guard(logic)
    player = _player(conn, req); key = '%d:%d' % (player['gameplayer_id']['id'], player['gameplayer_id']['serial'])
    years = _years(req); s, season = _ml_season(ML, conn)
    _tx(conn)
    try:
        c = plus.career(conn)
        if key not in c['contracts']:
            plus.ensure_contracts(conn, c, season)
        if key not in c['contracts']: raise ValueError('Cầu thủ chưa có hợp đồng (chưa ở trong đội hình My League)')
        fee = plus.renew(c, key, season, years)
        if c['money'] < fee: raise ValueError('Không đủ tiền phí gia hạn (%s)' % plus.money_text(fee))
        plus.book(c, season, 'Gia hạn %s' % _card_name(conn, player['gameplayer_id']['id']), -fee)
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    k = c['contracts'][key]
    return dict(saved=True, money=c['money'], message='Đã gia hạn đến hết mùa %d, lương %s/mùa (phí %s).' % (
        k['until'], plus.money_text(k['wage']), plus.money_text(fee)))


def cmd_ml_sign(conn, req, logic):
    import managed_card_pool, opponent_squad
    ML, plus = _ml()
    _guard(logic)
    pid = _int(req.get('pid'), 'cầu thủ', 1)
    s, season = _ml_season(ML, conn)
    c = plus.career(conn)
    prospect = next((p for p in (c.get('academy') or {}).get('prospects') or [] if p['pid'] == pid), None)
    if prospect is None: raise ValueError('Cầu thủ trẻ này không còn trong học viện')
    if c['money'] < prospect['fee']: raise ValueError('Không đủ tiền (%s)' % plus.money_text(prospect['fee']))
    card = managed_card_pool.library_entry(conn, str(pid)) or opponent_squad._library_card(conn, pid)
    if card is None: raise ValueError('Không dựng được thẻ cho cầu thủ này')
    got = _grant_payload(conn, card, pid, 'my_league_academy')
    _tx(conn)
    try:
        c = plus.career(conn)
        plus.book(c, season, 'Học viện: ký %s' % _card_name(conn, pid), -prospect['fee'])
        plus.sign(c, pid, got['gameplayer_id']['serial'], season, prospect['rating'], prospect['age'], 3,
                  potential=prospect['potential'], academy=True)
        c['academy']['prospects'] = [p for p in c['academy']['prospects'] if p['pid'] != pid]
        plus.save_career(conn, c); conn.commit()
    except Exception:
        conn.rollback(); raise
    return dict(saved=True, money=c['money'],
                message='Đã ký cầu thủ trẻ (tiềm năng %d). Cậu ấy tăng chỉ số mỗi mùa cho đến khi chạm tiềm năng.' % prospect['potential'])


