"""Native Master League integration (26 Oct), separate from My League+ state.

Uses the extracted iOS MlEvent adapters and their corrected native request/
reply contracts. Does not import the donor's editor, skills installer or full
port runtime. Existing VSCOM/My League commands fall through unchanged.
"""
import copy
import functools
import logging
import hashlib
import json

REVISION = 'efx-native-master-league-20261102-x21'
TITLE = 'Master League · Siêu giải châu Âu'
DESCRIPTION = ('20 CLB, 38 vòng sân nhà và sân khách. Chọn CLB, quản lý đội hình, '
               'mua bán cầu thủ và HLV, tập luyện, thi đấu hoặc mô phỏng từng trận.')
ROUTES = {
    'CMD_GET_ML_EVENT_INFO': ('info', ()),
    'CMD_CREATE_ML_EVENT_SQUAD': ('create_squad', ()),
    'CMD_SET_ML_EVENT_SQUAD_INFO': ('set_squad', ()),
    'CMD_SET_ML_EVENT_LOCK_GAMEPLAYER': ('lock_player', ()),
    'CMD_GET_ML_EVENT_MARKET_STANDARD_PLAYERLIST': ('market', ('player',)),
    'CMD_GET_ML_EVENT_MARKET_FREE_PLAYERLIST': ('market', ('player',)),
    'CMD_GET_ML_EVENT_MARKET_MYTEAM_PLAYERLIST': ('market', ('player',)),
    'CMD_GET_ML_EVENT_MARKET_STANDARD_COACHLIST': ('market', ('coach',)),
    'CMD_GET_ML_EVENT_MARKET_MYTEAM_COACHLIST': ('market', ('coach',)),
    'CMD_SELL_ML_EVENT_PLAYER': ('sell', ()),
    'CMD_SEND_ML_EVENT_RESTART': ('progress', ('restart',)),
    'CMD_SEND_ML_EVENT_PROCEED': ('progress', ('proceed',)),
    'CMD_SEND_ML_EVENT_EPISODE_CHOICES_INFO': ('progress', ('choice',)),
    'CMD_BUY_ML_EVENT_MARKET_PLAYER': ('buy_player', ()),
    'CMD_DRAW_ML_EVENT_PLAYER': ('buy_player', ()),
    'CMD_BUY_ML_EVENT_MARKET_COACH': ('buy_coach', ()),
    'CMD_BUY_ML_EVENT_LIFE': ('buy_life', ()),
    'CMD_USE_ML_EVENT_CAREERPLAN': ('use_careerplan', ()),
}


def install(logic):
    cls = type(logic)
    if getattr(cls, '_efx_native_ml_revision', None) == REVISION:
        return True
    import club_store
    import player_skills
    import efx_ml_event_v16 as ml_event
    import ml_event_entry
    import ml_event_match
    import efx_ml_compat

    class MatchStore:
        def __getattr__(self, name):
            return getattr(club_store, name)

        def wire_player(self, player, *args, **kwargs):
            wire = club_store.wire_player(player, *args, **kwargs)
            wire['parameters'] = player_skills.match_parameters(player, wire['parameters'])
            return wire

    ml_event_match.store = MatchStore()
    ml_event_entry.TITLE = TITLE
    ml_event_entry.DESCRIPTION = DESCRIPTION
    _install_owned_transfers(ml_event, club_store)
    _install_training(efx_ml_compat, ml_event_match)
    previous = cls.handle

    @functools.wraps(previous)
    def handle(self, mid, req):
        if not isinstance(mid, str) or not isinstance(req, dict):
            return previous(self, mid, req)
        if req.get('event_id') == 100004:
            req['event_id'] = 1030006
        if req.get('match_category') == 'EVENT_ML':
            req['match_category'] = 'ML_EVENT'
        ml_command = 'ML_EVENT' in mid
        try:
            reply = ml_event_entry.handle(self, mid, req)
            if reply is None and mid in ROUTES:
                method, args = ROUTES[mid]
                reply = getattr(ml_event, method)(self.conn,
                    dict(result='NOERR', msgid=mid, rqid=req.get('rqid')), req, *args)
            elif reply is None and mid == 'CMD_GET_ML_EVENT_EPISODE_HISTORY':
                reply = dict(result='NOERR', msgid=mid, rqid=req.get('rqid'),
                             episode_history=copy.deepcopy(ml_event.state(self.conn).get('episode_history') or []))
            elif reply is None and 'ML_EVENT' in mid:
                reply = dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=req.get('rqid'))
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            self.conn.rollback()
            logging.getLogger(__name__).warning('Master League rejected %s: %s', mid, exc)
            reply = dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=req.get('rqid'))
        except Exception:  # 26 Oct review: an adapter fault must not take over other modes (login, My League...)
            if ml_command:
                raise
            try:
                self.conn.rollback()
            except Exception:
                pass
            logging.getLogger(__name__).exception('Master League adapter failed on %s; using the normal handler', mid)
            return previous(self, mid, req)
        if reply is not None:
            reply = self.fixup(self._quiet_home(mid, reply))
            if reply.get('result') == 'NOERR':
                if mid == 'CMD_START_GAME':
                    self.session_match_running = True
                    # Keep the optional per-match commentary feature for this mode too.
                    try:
                        import efootxi_commentary
                    except ImportError:
                        pass
                    else:
                        try:
                            efootxi_commentary.on_reply(self.conn, mid, req, reply)
                        except Exception:
                            logging.getLogger(__name__).exception('BLV match selection failed')
                elif mid == 'CMD_GET_VSCOM_GAME_RESULT':
                    self.session_match_running = False
            return reply
        reply = previous(self, mid, req)
        if mid in ml_event_entry.LIST_COMMANDS and not isinstance(reply.get('event_list'), list):
            alternate = previous(self, 'CMD_GET_EVENT_LIST_AND_LOG', req)
            if isinstance(alternate.get('event_list'), list):
                reply = copy.deepcopy(alternate)
                reply.update(msgid=mid, rqid=req.get('rqid'))
        try:
            # The 1.5 gateway also publishes Sprint (100004, category ML).
            # The native projector stops on any existing ML event, so Sprint
            # prevented it from publishing 1030006 requested by the iOS menu.
            if mid in ml_event_entry.LIST_COMMANDS:
                reply['event_list'] = [e for e in reply.get('event_list', [])
                                       if e.get('event_id') != 100004]
                reply['event_log_list'] = [e for e in reply.get('event_log_list', [])
                                           if e.get('event_id') != 100004]
            elif mid == ml_event_entry.MENU_COMMAND:
                # Rebuild entry state from the same native career as the list,
                # rather than relabeling Sprint's is_entry under another ID.
                reply.pop('ml_event_info', None)
            return ml_event_entry.project(mid, reply, self.conn)
        except Exception:  # 26 Oct review: keep the normal reply when the projection fails
            if ml_command:
                raise
            logging.getLogger(__name__).exception('Master League projection failed on %s', mid)
            return reply

    cls.handle = handle
    try:
        efx_ml_compat.wrap(cls)
    except Exception:
        cls.handle = previous
        raise
    cls._efx_native_ml_revision = REVISION
    return True


def overview(logic):
    """Panel summary. Native game screens own creation and mutation commands."""
    install(logic)
    import efx_ml_event_v16 as ml_event
    import ml_event_match
    import ziru_data
    state = ml_event.state(logic.conn)
    team = int(state.get('team_id') or 0)
    table = ml_event_match.ranking(state) if team else []
    players = ml_event.ml_players(state)
    return dict(revision=REVISION, title=TITLE, description=DESCRIPTION,
                phase=state.get('phase', 'NEW'), active=state.get('phase') == 'ACTIVE',
                team_id=team, team_name=ziru_data.team_label(team) if team else '',
                season=state.get('season', 1), fixture=state.get('fixture', 1),
                points=int(state.get('point') or 0), fans=int(state.get('fans') or 0),
                life=int(state.get('life') or 0), cpu_level=state.get('cpu_level', 'NORMAL'),
                players=len(players), ranking=table,
                features=['20 CLB · 38 vòng', 'Đội hình riêng theo CLB', 'Thị trường cầu thủ và HLV',
                          'Mua bán · khóa cầu thủ · tập luyện', '2 điểm tập luyện mỗi trận', 'Đá trực tiếp hoặc mô phỏng',
                          'Lịch sử mùa giải · 7 mức độ khó'])


def _upgrades(points):
    import recommended_allocation as allocation
    count = 0
    while points >= allocation.price(count):
        points -= allocation.price(count)
        count += 1
    return count


def _install_owned_transfers(events, store):
    """Purchased main-club cards become independent ML copies in the same save.

    The donor otherwise keeps a borrowed identity and training cannot find the
    new player in ml_players. Never insert, train or release the account card.
    """
    if getattr(events.save, '_efx_owned_transfers', False):return
    previous = events.save

    @functools.wraps(previous)
    def save(conn, state, *args, **kwargs):
        roster = state.setdefault('ml_players', [])
        owned = {(p['gameplayer_id']['id'], p['gameplayer_id']['serial']) for p in roster}
        for slot in events.squad_data(state).get('player_list') or []:
            ident = slot.get('gameplayer_id') or {}
            key = ident.get('id'), ident.get('serial')
            if not key[0] or key in owned:continue
            player = store.player_by_key(conn, *key)
            if player:
                roster.append(copy.deepcopy(player))
                owned.add(key)
        return previous(conn, state, *args, **kwargs)

    save._efx_owned_transfers = True
    events.save = save


def _install_training(compat, matches):
    """The donor forwards ML-only identities to the main-club trainer (a no-op).

    Keep training inside the ML save instead: two earned points per completed
    round, the existing native group-cost curve, and durable replay receipts.
    """
    if getattr(matches.settle_round, '_efx_training', False):
        return
    previous = matches.settle_round

    @functools.wraps(previous)
    def settle(state, *args, **kwargs):
        season, fixture = state.get('season', 1), state.get('fixture', 1)
        result = previous(state, *args, **kwargs)
        key = '%s:%s' % (season, fixture)
        rewards = state.setdefault('efx_training_rewards', [])
        if key not in rewards:
            import efx_ml_event_v16 as ml_event
            for player in ml_event.ml_players(state):
                info = player.setdefault('level_info', {})
                info['customize_point'] = int(info.get('customize_point') or 0) + 2
            rewards.append(key)
            del rewards[:-80]
        return result

    settle._efx_training = True
    matches.settle_round = settle
    compat.HANDLERS['CMD_USE_ML_EVENT_CAREERPLAN'] = train
    base_tables = compat._careerplan_tables

    def tables(logic, player):
        output = base_tables(logic, player)
        import efx_ml_event_v16 as ml_event
        ident = compat._ident(player)
        member = ml_event.ml_player_by_key(ml_event.state(logic.conn), ident['id'], ident['serial']) if ident else None
        counts = (member or {}).get('_efx_ml_allocation') or {}
        import recommended_allocation as allocation
        for row in output:
            for group in row.get('data_list') or []:
                count = _upgrades(int(counts.get(group.get('parameter_type'), 0)))
                group.update(count=count, point=allocation.price(count))
        return output

    compat._careerplan_tables = tables
    previous_parameters = compat._original_parameters

    def original_parameters(logic, ident, player):
        import efx_ml_event_v16 as ml_event
        owned = ml_event.ml_player_by_key(ml_event.state(logic.conn), ident['id'], ident['serial'])
        base = (owned or {}).get('_efx_ml_training_base')
        return list(base) if isinstance(base, list) else previous_parameters(logic, ident, player)

    compat._original_parameters = original_parameters


def train(logic, previous, mid, request):
    import efx_ml_event_v16 as ml_event
    import club_store as store
    import efx_ml_compat as compat
    import recommended_allocation as allocation
    conn = logic.conn
    error = dict(result='ERR_INVALID_PARAM', msgid=mid, rqid=request.get('rqid'))
    uses = request.get('gameplayer_use_list')
    rqid = request.get('rqid')
    if not isinstance(uses, list) or not 1 <= len(uses) <= 23 or rqid in (None, ''):
        return error
    fingerprint = hashlib.sha256(json.dumps({k:v for k,v in request.items() if k != 'rqid'},
                                            sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    conn.execute('SAVEPOINT efx_ml_training')
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS efx_ml_training_receipts('
                     'rqid TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, reply TEXT NOT NULL)')
        old = conn.execute('SELECT fingerprint,reply FROM efx_ml_training_receipts WHERE rqid=?', (str(rqid),)).fetchone()
        if old:
            conn.execute('RELEASE efx_ml_training')
            return json.loads(old[1]) if old[0] == fingerprint else error
        state = ml_event.state(conn)
        if state.get('phase') != 'ACTIVE':
            # 26 Oct: before a club is chosen the client still sends its automatic allocation for
            # main-club cards (log: phase NEW, card 89136409088426). Answering ERR_INVALID_PARAM
            # showed C_JMPL_9999 and blocked the Master League screen; use the protocol layer's own handler.
            conn.execute('ROLLBACK TO efx_ml_training')
            conn.execute('RELEASE efx_ml_training')
            return compat.use_careerplan(logic, previous, mid, request)
        if (state.get('active_match') or {}).get('started'):
            raise ValueError('Finish the active match before training')
        roster_keys = {(p.get('gameplayer_id') or {}).get('id', 0) for p in state.get('ml_players', [])}
        if not any(isinstance(u, dict) and (compat._ident(u.get('gameplayer_id')) or {}).get('id') in roster_keys
                   for u in uses):
            conn.execute('ROLLBACK TO efx_ml_training')
            conn.execute('RELEASE efx_ml_training')
            return compat.use_careerplan(logic, previous, mid, request)   # main-club cards: native My Club allocation
        result, seen = [], set()
        for use in uses:
            ident = compat._ident(use.get('gameplayer_id')) if isinstance(use, dict) else None
            if not ident or (ident['id'], ident['serial']) in seen:
                raise ValueError('Invalid or repeated ML identity')
            seen.add((ident['id'], ident['serial']))
            # ml_player_by_key returns a copy; mutate the actual isolated roster.
            player = next((p for p in state.get('ml_players', [])
                           if p.get('gameplayer_id') == ident), None)
            if player is None:
                raise ValueError('Player does not belong to this ML club')
            selected = {}
            rows = use.get('use_list')
            if not isinstance(rows, list):raise ValueError('Training groups required')
            for row in rows:
                group, points = row.get('parameter_type'), row.get('point')
                if (row.get('type') != 'PARAMETER' or group not in allocation.GROUP_INDICES
                        or group in selected or type(points) is not int or not 0 <= points <= 1000):
                    raise ValueError('Invalid training allocation')
                selected[group] = points
            info = player.setdefault('level_info', {})
            previous_points = player.get('_efx_ml_allocation') or {}
            budget = int(info.get('customize_point') or 0) + sum(previous_points.values())
            spent = sum(selected.values())
            if spent > budget:raise ValueError('Not enough earned training points')
            current = player.get('parameters') or []
            base = list(player.get('_efx_ml_training_base') or current)
            if len(base) < 147:raise ValueError('Invalid parameter layout')
            params = list(base)
            for group, points in selected.items():
                delta = _upgrades(points)
                for index in allocation.GROUP_INDICES[group]:
                    params[index] = min(127, params[index] + delta)
            # Only server-computed numerical abilities change; native identity,
            # skills, positions and booster fields remain those of this player.
            player.update(parameters=params, _efx_ml_training_base=base, _efx_ml_allocation=selected)
            info['customize_point'] = budget - spent
            wire = store.wire_player(player, 'list')
            result.append(dict(careerplan_result=dict(gameplayer=wire, careerplan_list=[]),
                               sell_point=getattr(ml_event, 'PLAYER_SELL_POINT', 50)))
        ml_event.save(conn, state, commit=False)
        for row in result:
            value = row['careerplan_result']
            value['careerplan_list'] = compat._careerplan_tables(logic, value['gameplayer'])
        reply = dict(result='NOERR', msgid=mid, rqid=rqid, careerplan_result_list=result)
        conn.execute('INSERT INTO efx_ml_training_receipts VALUES(?,?,?)',
                     (str(rqid), fingerprint, json.dumps(reply, ensure_ascii=False)))
        conn.execute('RELEASE efx_ml_training')
        return reply
    except (ValueError, TypeError, KeyError, IndexError):
        conn.execute('ROLLBACK TO efx_ml_training')
        conn.execute('RELEASE efx_ml_training')
        return error
    except Exception:
        conn.execute('ROLLBACK TO efx_ml_training')
        conn.execute('RELEASE efx_ml_training')
        raise
