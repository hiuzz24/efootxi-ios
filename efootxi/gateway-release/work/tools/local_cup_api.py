"""Cup-centre business API; called on the gateway's existing business executor."""
from __future__ import annotations

import copy
import json

import cup_competition as rules
import cup_eligibility
import cup_i18n as i18n
import cup_mission
import cup_report
import cup_selection
import game_language
from cup_service import CupError, EVENTS, MODES


MAX_REQUEST_BYTES = 16384
STAGES = {'group': '小组赛', 'league': '联赛阶段', 'playoffs': '淘汰赛附加赛',
          'round_of_32': '32强', 'round_of_16': '16强', 'quarter_finals': '四分之一决赛',
          'semi_finals': '半决赛', 'medal_matches': '决赛／季军赛', 'third_place': '季军赛',
          'final': '决赛', 'complete': '已结束'}
STAGES_EN = {'group': 'Group stage', 'league': 'League phase', 'playoffs': 'Knockout play-offs',
             'round_of_32': 'Round of 32', 'round_of_16': 'Round of 16', 'quarter_finals': 'Quarter-finals',
             'semi_finals': 'Semi-finals', 'medal_matches': 'Final and third-place match',
             'third_place': 'Third-place match', 'final': 'Final', 'complete': 'Completed'}
MESSAGES = {
    'match_running': '请先结束或退出当前比赛。',
    'cup_not_entered': '请先选择参赛球队。',
    'choose_a_team_for_each_unavailable_seat': '请为数据尚未齐全的席位选择替代球队。',
    'choose_a_team_for_each_unavailable_roster': '请为阵容尚未齐全的席位选择替代球队。',
    'cup_native_resources_incomplete': '本届还有球队数据未齐，请先完成席位选择。',
    'replacement_already_participates': '同一支球队只能占一个参赛席位。',
    'duplicate_participant_country': '同一个国家只能占一个参赛席位。',
    'replacement_roster_not_ready': '这支球队的阵容数据尚未齐全，请选择其他球队。',
    'explicit_restart_required_to_change_entered_cup': '本届已保存，请继续当前赛事。',
    'cup_competition_not_complete': '请先完成本届赛事，再重新开始。',
    'cup_competition_changed': '当前赛事已变化，请刷新后重试。',
    'unknown_competition_match': '这场比赛已不在本届赛程中，请刷新后重试。',
    'invalid_completed_cup_identity': '请刷新赛事页面后重新开始。',
    'entered_cup_field_is_frozen': '赛事开始后不能更换参赛席位。',
    'replacement_seat_required': '请自行选择一支参赛球队，替换它的席位。',
    'unknown_competition_seat': '这个参赛席位已变化，请重新选择。',
    'conflicting_replacement_seat': '替换球队和席位不一致，请重新选择。',
    'cup_selection_changed': '参赛名单已变化，请刷新并重新确认替换席位。',
    'wrong_team_kind': '欧冠只能选择俱乐部，世界杯和欧洲杯只能选择国家队。',
    'outside_cup_region': '本赛事只能选择欧洲球队。',
    'cup_team_match_data_not_ready': '这支球队的比赛数据尚未齐全，请选择其他球队。',
    'cup_team_identity_not_reviewed': '这支俱乐部的真实球队身份尚未核定。',
    'cup_team_coefficient_not_ready': '这支俱乐部的赛事排名数据尚未齐全。',
    'no_eligible_replacement_seat': '没有可替换的参赛席位，请重新选择球队。',
    'cup_coach_not_owned': '请在比赛计划中重新选择已持有的主教练。',
    'cup_game_plan_required': '请先在游戏中保存完整比赛计划。',
    'cup_aggregate_native_binding_not_ready': '本轮双回合比赛规则仍在接入，暂不能开赛；赛事进度已保留。',
    'started_cup_plan_is_frozen': '本场比赛已经开始，请先完成本场。',
    'invalid_cup_difficulty': '请选择游戏支持的难度。',
    'no_remaining_user_fixture': '本届已结束，请重新选择球队。',
    'card_belongs_to_another_country': '该球员不属于所选国家队。',
    'card_belongs_to_another_national_team': '该卡的国家队关联与参赛球队不符。',
    'card_belongs_to_another_club': '该卡不属于所选俱乐部。',
    'empty_starting_slot': '请补齐首发十一人。',
    'unverified_card_country': '这张卡的国籍未能核实。',
    'unverified_national_team_identity': '这张卡的国家队归属未能核实。',
    'owned_instance_missing': '计划中的球员已不存在，请回到比赛计划重新选择。',
    'duplicate_or_invalid_person': '同一名球员只能使用一个卡片版本。',
    'invalid_roster_slot': '这个阵容位置已变化，请刷新后重试。',
    'cup_default_card_missing': '这个位置没有默认卡，请选择符合规则的已持有卡。',
    'unavailable': '杯赛中心暂未就绪，请回到游戏后重新打开。',
}
POSITIONS = ('门将','中卫','左后卫','右后卫','后腰','中前卫','左前卫','右前卫',
             '前腰','左边锋','右边锋','影锋','中锋')


def _id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise CupError('invalid_identity')
    return value


def _service(logic):
    import cup_runtime
    return getattr(logic, '_cup_service', None) or cup_runtime.service(logic)


def _name(service, team):
    if team is None:
        return ''
    return service.catalogue['registry'].get(str(team), {}).get('name') or str(team)


def _group_slot_name(slot, language):
    if len(slot) == 2:
        return i18n.single(language, f'{slot[1]} 组第 {slot[0]} 名',
                              f'Group {slot[1]}, place {slot[0]}')
    return i18n.single(language, '最佳第三名', 'Best third-place team')


def _stage(stage, language):
    if stage in ('league', 'group'):
        return i18n.labels(language)['league' if stage == 'league' else 'group_stage']
    return i18n.single(language, STAGES[stage], STAGES_EN[stage])


def _knockout_preview(service, mode):
    language = i18n.report_language(service.conn)

    def text(zh, en):
        return i18n.single(language, zh, en)

    state = service.state(mode)
    league = mode == 'UCL'
    data = dict(title=i18n.competition_title(language, mode) + ' · ' + text('淘汰赛', 'Knockout'),
                close=text('关闭', 'Close'), settings=text('活动设置', 'Activity settings'),
                action='standings', ready=False, entered=state is not None,
                primary=text('查看联赛排名', 'League standings') if league else
                        text('查看小组排名', 'Group standings'))
    if not state:
        data.update(status=text('尚未参赛', 'Entry pending'),
                    detail=text('请先选择参赛球队。', 'Choose a team to enter the competition.'),
                    primary='')
        return data

    qualified = rules.qualified_for_knockout(state)
    if qualified is False:
        data.update(status=text('未晋级', 'Did not qualify'),
                    detail=text('本队未获得本届淘汰赛席位。', 'Your team did not qualify for the knockout stage.'))
        return data

    if qualified is None and state['phase'] in ('group', 'league'):
        team = state['user_team_id']
        fixtures = [row for row in state['matches'] if row['stage'] == state['phase']
                    and team in (row['home_team_id'], row['away_team_id'])]
        played = sum(row['result'] is not None for row in fixtures)
        detail = (text('联赛前 24 名晋级。', 'The top 24 teams qualify from the league phase.') if league else
                  text('小组赛结束后按排名确定晋级球队。', 'Final group standings determine qualification.'))
        if fixtures:
            detail = f'{_stage(state["phase"], language)}  {played}/{len(fixtures)}  ·  {detail}'
        data.update(status=text('等待晋级', 'Qualification pending'), detail=detail)
        return data

    data.update(action='schedule', primary=text('查看淘汰赛赛程', 'Knockout fixtures'))
    if state['phase'] == 'complete':
        champion = _name(service, state.get('champion_team_id'))
        detail = text(f'冠军 · {champion}', f'Champion · {champion}') if champion else ''
        data.update(status=text('本届已结束', 'Competition completed'), detail=detail)
    elif rules.knockout_elimination(state):
        data.update(status=text('本队已出局', 'Your team was eliminated'),
                    detail=text('仍可查看各轮对阵和赛果。', 'View fixtures and results for every round.'))
    else:
        fixture = rules.next_match(state, state['user_team_id'])
        if fixture:
            home, away = (_name(service, fixture[key]) for key in ('home_team_id', 'away_team_id'))
            detail = f'{_stage(fixture["stage"], language)}  ·  {home} – {away}'
        else:
            detail = text('淘汰赛对阵已公布。', 'The knockout fixtures are available.')
        data.update(status=text('淘汰赛已开放', 'Knockout stage open'), detail=detail, ready=True)
    return data


def _participants(service, mode, state=None):
    return cup_selection.participants(service, mode, state=state)


def _teams(service, mode):
    return cup_selection.teams(service, mode)


def _standings(state, service, language):
    table = rules.standings(state)
    mode = state['mode']
    if mode == 'UCL':
        if state.get('league_ranking'):
            by_team = {row['team_id']: row for row in table}
            table = [dict(by_team[team], rank=i) for i, team in enumerate(state['league_ranking'], 1)]
        table = {'': table}
        third_teams = set()
    else:
        qualification = state.get('qualification', {})
        table = qualification.get('group_rankings', table)
        third_rows = qualification.get('third_place_rankings')
        if third_rows is None:
            third_rows = rules.third_place_standings(state)[:4 if mode == 'EURO' else 8]
        third_teams = {row['team_id'] for row in third_rows}
    boards = []
    for group, rows in table.items():
        display = []
        for row in rows:
            rank, team = row['rank'], row['team_id']
            qualification = ('未晋级', 'Outside qualification places')
            if mode == 'UCL' and rank <= 24:
                qualification = ('直进16强', 'Round of 16') if rank <= 8 else ('附加赛', 'Play-offs')
            elif mode != 'UCL' and rank <= 2:
                qualification = ('直接晋级', 'Direct qualification')
            elif mode != 'UCL' and team in third_teams:
                qualification = ('最佳第三名', 'Best third-place teams')
            drawn = row['points']-3*row['wins']
            display.append(dict(rank=rank, name=_name(service, team), team_id=team,
                played=row['played'], won=row['wins'], drawn=drawn, lost=row['played']-row['wins']-drawn,
                goals_for=row['goals_for'], goals_against=row['goals_against'], points=row['points'],
                qualification=i18n.single(language, *qualification)))
        boards.append(dict(group=group, rows=display))
    return boards


def _fixture_view(service, state, match, language):
    result = match['result']
    score = ''
    home_goals = away_goals = None
    if result:
        extra = result.get('extra_time') or (0, 0)
        home_goals, away_goals = result['home_goals'] + extra[0], result['away_goals'] + extra[1]
        score = f'{home_goals} : {away_goals}'
        if result.get('penalties'):
            score += '  ' + i18n.single(language, '点球', 'Pens') + ' ' + ':'.join(map(str, result['penalties']))
    medal = {'medal_matches:103': ('季军赛', 'Third-place match'), 'medal_matches:104': ('决赛', 'Final')}
    medal_round = i18n.single(language, *medal[match['id']]) if match['id'] in medal else ''
    return dict(id=match['id'], stage=_stage(match['stage'], language), round=match['round'],
                home=_name(service, match['home_team_id']), away=_name(service, match['away_team_id']),
                home_team_id=match['home_team_id'], away_team_id=match['away_team_id'],
                home_goals=home_goals, away_goals=away_goals, played=result is not None,
                after_extra_time=result is not None and result.get('extra_time') is not None,
                penalties=result.get('penalties') if result else None,
                winner=_name(service, result.get('winner_team_id')) if result else '',
                score=score, group=match.get('group'), medal_round=medal_round, legs=match['legs'],
                points=rules.fixture_points(match), aggregate=result.get('aggregate') if result else None,
                user_match=state['user_team_id'] in (match['home_team_id'], match['away_team_id']))


def ranking_player_names(ranks, language):
    wanted = {row['player_id'] for board in ranks.values() for row in board}
    if not wanted:
        return {}
    import cup_runtime
    import diy_author_cards
    import diy_ferguson
    from itertools import chain
    from player_identity import lineup_person_id
    from player_name_search import reviewed_definition_rows

    authored = (pack['cards'].items() for pack in (diy_ferguson.load_data(), diy_author_cards.load_data()) if pack)
    labels = {}
    for cid, definition in chain(reviewed_definition_rows(), *authored):
        card_id = int(cid)
        if card_id in wanted:
            local = definition.get('zh_name') if language in ('zha', 'chi', '') else None
            labels[card_id] = local or definition['label'][0]
    missing = wanted - labels.keys()
    if missing:
        cards = cup_runtime.card_metadata()
        for card_id in missing:
            labels[card_id] = (cards.get(card_id) or {}).get('name')
        unresolved = [cid for cid in missing if not labels[cid]]
        if unresolved:
            import player_name_search
            index = player_name_search.load_index()
            for cid in unresolved:
                labels[cid] = index.display_name(cid, language) or (cards.get(lineup_person_id(cid)) or {}).get('name')
    return labels


def _ranking_names(service, ranks, language):
    names = ranking_player_names(ranks, language)
    for board in ranks.values():
        for row in board:
            row['name'] = names[row['player_id']]
            row['team_name'] = _name(service, row['team_id'])
    return ranks


def _match_details(service, mode, request):
    state = service.state(mode)
    if not state or state['_instance'] != request.get('instance'):
        raise CupError('cup_competition_changed')
    match = rules._find(state, request.get('match_id'))
    language = i18n.report_language(service.conn, request.get('language'))
    details = _fixture_view(service, state, match, language)
    result = match['result']
    if not result:
        return details
    ranks = _ranking_names(service, cup_report.match_rankings(match), language)
    details.update(extra_time=result.get('extra_time'),
                   regulation=[result['home_goals'], result['away_goals']])
    details['teams'] = []
    for side, extra in zip(('home', 'away'), result.get('extra_time') or (0, 0)):
        team = match[side+'_team_id']
        scorers = [row for row in ranks['goal_ranking'] if row['team_id'] == team]
        assists = [row for row in ranks['assist_ranking'] if row['team_id'] == team]
        uncredited = result[side+'_goals'] + extra - sum(row['value'] for row in scorers)
        details['teams'].append(dict(name=details[side], scorers=scorers, assists=assists,
                                     uncredited_goals=max(0, uncredited)))
    return details


def _view(service, mode, language_override=None, *, match_running=None):
    state = service.state(mode)
    language = i18n.report_language(service.conn, language_override)
    edition = state['edition'] if state is not None else service.catalogue['editions'][mode]['definition'].get('edition')
    data = dict(mode=mode, title=i18n.competition_title(language, mode), edition=edition,
                language=language, labels=i18n.labels(language),
                qualification_rules=cup_report.rules_summary(mode, language),
                entered=state is not None, teams=_teams(service, mode), cpu_level=service.saved_cpu_level(mode, state),
                participants=_participants(service, mode, state), standings=[], fixtures=[], plan_saved=False,
                can_restart=False, can_reselect=False)
    if state is None:
        return data
    data.update(instance=state['_instance'], team_id=state['user_team_id'], team_name=_name(service, state['user_team_id']),
                phase=_stage(state['phase'], language), phase_id=state['phase'], complete=state['phase'] == 'complete',
                eliminated=bool(rules.elimination_fixture(state)), can_restart=rules.can_restart(state),
                champion_name=_name(service, state.get('champion_team_id')),
                plan_saved=state.get('user_plan') is not None, standings=_standings(state, service, language))
    # The live gateway knows whether a match is running. A historical started
    # row may survive a closed match and can be retired on confirmed reset.
    data['can_reselect'] = (not service.has_started_game(mode, state['_instance'])
                            if match_running is None else not match_running)
    if not data['can_restart']:
        data['cpu_levels'] = list(cup_mission.CPU_LEVELS)
    if data['complete']:
        data['completed_instance'] = state['_instance']
    if data['can_restart']:
        data['restart_instance'] = state['_instance']
    data['fixtures'] = [_fixture_view(service, state, match, language) for match in state['matches']]
    fixtures = {row['id']: row for row in data['fixtures']}
    if next_fixture := rules.next_match(state, state['user_team_id']):
        data['next_fixture'] = fixtures[next_fixture['id']]
    data['schedule'] = [dict(stage=day['stage'], label=_stage(day['stage'], language), round=day['round'],
                             undrawn=day.get('undrawn', 0),
                             matches=[fixtures[row['id']] for row in day['match_list']])
                        for day in cup_report.schedule(state)]
    data['ranking_provisional'] = state['phase'] in ('group', 'league')
    data['bracket'] = []
    for round_data in cup_report.knockout_bracket(state):
        stage = round_data['stage']
        ties = []
        for tie in round_data['ties']:
            destination = ''
            if tie['next_stage']:
                number = tie['next_slot']
                if mode == 'WORLD_CUP':
                    number = rules.WC_KNOCKOUT_NUMBERS[tie['next_stage']][number-1]
                    destination = i18n.single(language, f'第 {number} 场', f'Match {number}')
                else:
                    destination = _stage(tie['next_stage'], language) + ' · ' + i18n.single(
                        language, f'对阵 {number}', f'Tie {number}')
            if stage == 'playoffs' and not destination and tie['path_seed']:
                seed = tie['path_seed']
                destination = i18n.single(language, f'16强 · 对联赛第 {seed} 名',
                                             f'Round of 16 · against league rank {seed}')
            elif stage == 'semi_finals' and mode == 'WORLD_CUP':
                destination = i18n.single(language, '胜者进决赛 · 负者进季军赛',
                                             'Winner to final · loser to third-place match')
            ties.append(dict(number=tie['number'], slot=tie['slot'], destination=destination,
                             next_slot=tie['next_slot'],
                             third_place_slot=1 if stage == 'semi_finals' and mode == 'WORLD_CUP' else None,
                             group_slots=[_group_slot_name(slot, language) for slot in tie['group_slots']],
                             winner=_name(service, tie['winner_team_id']),
                             winner_team_id=tie['winner_team_id'], loser=_name(service, tie['loser_team_id']),
                             matches=[fixtures[match_id] for match_id in tie['match_ids']]))
        data['bracket'].append(dict(stage=stage, label=_stage(stage, language), ties=ties,
                                    match_count=round_data['match_count'], played=round_data['played'],
                                    decided=round_data['decided'], goals=round_data['goals']))
    data.update(_ranking_names(service, cup_report.rankings(state), language))
    data['event_id'] = EVENTS[mode][0 if state['phase'] in ('group', 'league') else 1]
    return data


def _plans(logic, service, mode):
    import club_store as store
    state = service.state(mode)
    if not state:
        raise CupError('cup_not_entered')
    rows = []
    for plan in store.squads(logic.conn):
        valid, reason = True, ''
        try:
            normalized = service.normalize_plan(mode, state['user_team_id'], copy.deepcopy(plan))
            service.validate_plan(mode, state['user_team_id'], normalized)
        except ValueError as error:
            valid = False
            code = getattr(error, 'code', None) or str(error)
            reason = MESSAGES.get(code, '请检查首发、替补和主教练是否符合参赛要求。')
            if getattr(error, 'slot', None) is not None:
                reason = '第'+str(error.slot+1)+'个球员位置：'+reason
        rows.append(dict(id=plan['squad_id'], name=plan.get('name') or '比赛计划 '+str(plan['squad_id']),
                         eligible=valid, reason=reason))
    return rows


def _plan_state(service,mode):
    state=service.state(mode)
    if not state:raise CupError('cup_not_entered')
    if not state.get('user_plan'):raise CupError('cup_game_plan_required')
    return state


def _slot(request,refs):
    value=request.get('slot')
    if type(value) is not int or not 0<=value<len(refs):
        raise CupError('invalid_roster_slot')
    return value


def _player_title(player,metadata):
    import native_overall
    identity=player['gameplayer_id'];params=player.get('parameters') or []
    name=metadata.get(identity['id'],{}).get('name') or player.get('_name') or player.get('name') or '球员'
    role=params[0] if len(params)==147 and type(params[0]) is int and 0<=params[0]<=12 else None
    overall=native_overall.rating(params) if role is not None else None
    return dict(card_id=identity['id'],serial=identity['serial'],name=name,overall=overall,
                position=POSITIONS[role] if role is not None else '')


def _affiliation_rules(service):
    from player_teams import card_base_teams, card_country_id
    source = service.catalogue
    return dict(affiliation_resolver=card_base_teams, country_resolver=card_country_id,
                national_team_ids=source['national_team_ids'],
                country_by_team={int(key): value for key, value in source['country_by_team'].items()})


def _roster(logic,service,mode):
    import cup_runtime
    import club_store as store
    state=_plan_state(service,mode);plan=state['user_plan'];squad=plan['squad_data']
    valid,reason,invalid_slot=True,'',None
    try:
        entries=service.validate_plan(mode,state['user_team_id'],copy.deepcopy(plan))
    except ValueError as error:
        entries=[];valid=False
        reason=MESSAGES.get(str(error),'阵容需要调整，请更换失效球员或恢复默认阵容。')
        invalid_slot=getattr(error,'slot',None)
    resolved={(p['gameplayer_id']['id'],p['gameplayer_id']['serial']):p for p in entries}
    defaults=state.get('default_loan_squad',{}).get('players',[])
    default_cards={(p['gameplayer_id']['id'],p['gameplayer_id']['serial']):p for p in defaults}
    affiliation = _affiliation_rules(service) if invalid_slot is not None else None
    metadata=cup_runtime.card_metadata()
    gameplan=squad.get('squad_gameplan') or {};roles={}
    formation=next((f for f in gameplan.get('formation',[]) if f.get('use_multi_formation')=='NO'),{})
    order=gameplan.get('match_plan_settings',{}).get('order',[])
    for i,position in enumerate(formation.get('formation_offensive',[])[:11]):
        index=order[i] if i<len(order) else i
        roles[index]=POSITIONS[position['role']]
    rows=[]
    for slot,ref in enumerate(squad['player_list']):
        identity=ref['gameplayer_id'];key=(identity['id'],identity['serial'])
        player=resolved.get(key)
        if key == (0, 0):
            if slot >= 11:
                continue
            row = dict(card_id=0, serial=0, name='空缺', position='', overall=None)
        elif (player := player or default_cards.get(key) or store.player_by_key(logic.conn, *key)) is None:
            row=dict(card_id=identity['id'],serial=identity['serial'],
                     name=metadata.get(identity['id'],{}).get('name') or '失效卡片',
                     position='',overall=None,missing=True)
        else:
            row=_player_title(player,metadata)
        row.update(slot=slot,slot_label=roles.get(slot,'首发' if slot < 11 else '替补'),
                   default_card=key in default_cards)
        if slot == invalid_slot:
            row['validation_error'] = reason
        elif row.get('missing'):
            row['validation_error'] = MESSAGES['owned_instance_missing']
        elif key == (0, 0):
            row['validation_error'] = MESSAGES['empty_starting_slot']
        elif affiliation:
            if key in default_cards and not player.get('_nation_id'):
                player = dict(player, _nation_id=state['default_loan_squad'].get('country_id'))
            try:
                cup_eligibility.validate_card(mode, state['user_team_id'], player, **affiliation)
            except cup_eligibility.EligibilityError as error:
                row['validation_error'] = MESSAGES.get(error.code, reason)
        rows.append(row)
    return dict(players=rows,has_defaults=bool(defaults),valid=valid,validation_error=reason)


def _candidates(logic,service,mode,request):
    import club_store as store
    import cup_cpu_lineup
    import cup_runtime
    from player_identity import lineup_person_id
    state = _plan_state(service, mode)
    squad = state['user_plan']['squad_data']
    refs = squad['player_list']
    slot = _slot(request, refs)
    occupied={lineup_person_id(ref['gameplayer_id']['id'])
              for i,ref in enumerate(refs) if i!=slot and ref['gameplayer_id']['id']}
    plan = squad.get('squad_gameplan') or {}
    order = plan.get('match_plan_settings', {}).get('order', [])
    formation = next((row for row in plan.get('formation', ()) if row.get('use_multi_formation') == 'NO'), {})
    roles = formation.get('formation_offensive', [])[:11]
    role = next((row['role'] for i, row in enumerate(roles) if (order[i] if i < len(order) else i) == slot), None)
    affiliation = _affiliation_rules(service)
    metadata=cup_runtime.card_metadata();rows=[]
    import sqlite3
    try:
        kinds={int(cid):kind for cid,kind in logic.conn.execute('SELECT card_id,card_type FROM managed_cards')}
    except sqlite3.OperationalError as error:
        if 'no such table' not in str(error):raise
        kinds={}
    for player in store.players(logic.conn):
        identity=player.get('gameplayer_id') or {};cid=identity.get('id')
        if type(cid) is not int or lineup_person_id(cid) in occupied:continue
        try:
            cup_eligibility.validate_card(mode, state['user_team_id'], player, **affiliation)
        except ValueError:continue
        projected = store.wire_player(player, 'list')
        row = _player_title(projected, metadata)
        row['card_type']=kinds.get(cid,'')
        parameters = projected.get('parameters') or []
        if role is not None and len(parameters) == 147:
            row['slot_overall'] = cup_cpu_lineup._strength(tuple(parameters), 1, role, False)
        rows.append(row)
    rows.sort(key=lambda r:(-r.get('slot_overall', r['overall'] or 0),r['name'],r['card_id'],r['serial']))
    return dict(slot=slot,players=rows)


def _replace(logic,service,mode,request,*,restore=False):
    import club_store as store
    state=_plan_state(service,mode);plan=copy.deepcopy(state['user_plan'])
    refs=plan['squad_data']['player_list'];slot=_slot(request,refs)
    if restore:
        defaults=state.get('default_loan_squad',{}).get('players',[])
        if slot>=len(defaults):raise CupError('cup_default_card_missing')
        identity=copy.deepcopy(defaults[slot]['gameplayer_id'])
    else:
        cid,serial=_id(request.get('card_id')),_id(request.get('serial'))
        player=store.player_by_key(logic.conn,cid,serial)
        if player is None:raise CupError('owned_instance_missing')
        identity=copy.deepcopy(player['gameplayer_id'])
    refs[slot]['gameplayer_id']=identity
    try:
        service.save_plan(mode,plan)
    except cup_eligibility.EligibilityError as error:
        if error.slot is None or error.slot == slot:
            raise
        if not restore:
            cup_eligibility.validate_card(mode, state['user_team_id'], player, **_affiliation_rules(service))
        service.save_plan(mode, plan, draft=True)
    return _roster(logic,service,mode)


def handle(logic, command, request):
    if not isinstance(request, dict):
        raise CupError('invalid_request')
    if command in ('view', 'match_details', 'knockout_preview'):
        game_language.synchronize(logic.conn)
    service = _service(logic)
    if command == 'catalogue':
        return dict(modes=[dict(mode=mode, title=i18n.competition_title(i18n.language(service.conn), mode),
                     edition=service.catalogue['editions'][mode]['definition'].get('edition'),
                     entered=service.state(mode) is not None) for mode in MODES
                     if mode in service.catalogue['editions']])
    mode = request.get('mode')
    if mode not in MODES or mode not in service.catalogue['editions']:
        raise CupError('unsupported_cup')
    match_running = getattr(logic, 'session_match_running', None)
    live_match = match_running if match_running or getattr(logic, '_match_session', None) is not None else None

    def view(language_override=None):
        return _view(service, mode, language_override, match_running=live_match)

    if command == 'view':
        return view(request.get('language'))
    if command == 'knockout_preview':
        return _knockout_preview(service, mode)
    if command == 'match_details':
        return _match_details(service, mode, request)
    if command == 'selection':
        return cup_selection.options(service, mode, _id(request.get('team_id')), request.get('field_replacements'))
    if command == 'plans':
        return dict(plans=_plans(logic, service, mode))
    if command in ('enter', 'save_plan', 'select', 'replace_card', 'restore_card', 'restore_default',
                   'restart', 'restart_active') and match_running:
        raise CupError('match_running')
    if command == 'restart_active':
        service.restart(mode, request.get('instance'), allow_unfinished=True,
                        retire_interrupted=live_match is False)
        return view(request.get('language'))
    if command == 'restart':
        instance = request.get('completed_instance', request.get('restart_instance'))
        if 'restart_instance' in request and request['restart_instance'] != instance:
            raise CupError('cup_competition_changed')
        service.restart_completed(mode, instance)
        return view()
    if command == 'set_cpu_level':
        service.set_cpu_level(mode, request.get('cpu_level'), instance=request.get('instance'))
        return view(request.get('language'))
    if command == 'activity_set_cpu_level':
        state = service.set_cpu_level(mode, request.get('cpu_level'), instance=request.get('instance'),
                                      activity_event=_id(request.get('event_id')))
        return dict(instance=state['_instance'], cpu_level=state['cpu_level'])
    if command=='roster':return _roster(logic,service,mode)
    if command=='candidates':return _candidates(logic,service,mode,request)
    if command in ('replace_card','restore_card'):
        return _replace(logic,service,mode,request,restore=command=='restore_card')
    if command=='restore_default':
        import cup_defaults
        state=_plan_state(service,mode)
        bundle=cup_defaults.checked_bundle(state,mode,state['user_team_id'])
        if bundle is None:raise CupError('cup_default_card_missing')
        service.save_plan(mode,cup_defaults.default_plan(bundle))
        return _roster(logic,service,mode)
    if command == 'enter':
        team = _id(request.get('team_id'))
        replacements = request.get('field_replacements')
        restart = request.get('restart_instance')
        seat = request.get('replace_slot')
        replace_id = request.get('replace_team_id')
        if replace_id is not None:
            replace_id = _id(replace_id)
        if seat is not None:
            seat = _id(seat)
            saved = service.state(mode)
            if saved and saved['_instance'] != restart:
                receipt = saved.get('entry_selection') or {}
                if saved['user_team_id'] != team or seat != receipt.get('replace_slot'):
                    raise CupError('entered_cup_field_is_frozen')
                selected_id = receipt['replace_team_id']
            else:
                choice = cup_selection.options(service, mode, team, replacements)
                selected = next((row for row in choice['participants'] if row['slot'] == seat), None)
                if selected is None:
                    raise CupError('unknown_competition_seat')
                selected_id = selected['team_id']
            if replace_id is not None and replace_id != selected_id:
                raise CupError('conflicting_replacement_seat')
            replace_id = selected_id
        service.enter(mode, team, replace_team_id=replace_id, field_replacements=replacements,
                      expected_selection_revision=request.get('expected_selection_revision'),
                      restart_instance=restart)
        return view()
    if command == 'save_plan':
        import club_store as store
        sid = _id(request.get('squad_id'))
        plan = next((row for row in store.squads(logic.conn) if row['squad_id'] == sid), None)
        if plan is None:
            raise CupError('cup_game_plan_required')
        service.save_plan(mode, plan)
        return view()
    if command == 'select':
        state = service.state(mode)
        if not state:
            raise CupError('cup_not_entered')
        if rules.can_restart(state):
            raise CupError('no_remaining_user_fixture')
        # Freeze the current round before the native event-list refresh. EURO
        # final-group shoot-out settings depend on the other frozen fixture.
        upcoming = service.upcoming(mode)
        if upcoming:
            import cup_native_rules
            if cup_native_rules.aggregate_hook_required(upcoming):
                raise CupError('cup_aggregate_native_binding_not_ready')
        state = service.state(mode)
        if rules.can_restart(state):
            raise CupError('no_remaining_user_fixture')
        service.open(mode)
        return dict(event_id=EVENTS[mode][0 if state['phase'] in ('group', 'league') else 1],
                    title=i18n.competition_title(i18n.language(service.conn), mode))
    raise CupError('unsupported_cup_command')


def dispatch(command, request_json='{}'):
    logic, ticket = None, None
    try:
        if not isinstance(request_json, str) or len(request_json.encode('utf8')) > MAX_REQUEST_BYTES:
            raise CupError('invalid_request')
        request = json.loads(request_json)
        import embedded_gateway
        import inventory_publication
        logic = getattr(embedded_gateway, '_logic', None)
        if logic is None:
            raise CupError('unavailable')
        ticket = inventory_publication.begin(logic)
        result = handle(logic, command, request)
        return json.dumps(dict(ok=True, data=result), ensure_ascii=False)
    except Exception as error:
        code = getattr(error, 'code', None) or str(error)
        if not isinstance(error, ValueError):
            code = 'unavailable'
        message = MESSAGES.get(code, '请检查所选球队及比赛计划后重试。')
        return json.dumps(dict(ok=False, code=code, error=message), ensure_ascii=False)
    finally:
        if logic is not None:
            import inventory_publication
            inventory_publication.finish(logic, ticket)
