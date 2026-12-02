"""Project competition results into the game's own overview widget."""
from __future__ import annotations

from functools import partial
import re
import textwrap

import cup_competition as rules
import cup_i18n as i18n
import cup_report
from local_cup_api import _group_slot_name, _stage, ranking_player_names


RANKS_PER_PLATE = 6
TEXTS_PER_PLATE = 8


def _team_label(state, team_id, limit=20):
    team = state['teams'][str(team_id)]
    name = team.get('name') or str(team_id)
    if len(name) > limit:
        for field in ('short_name', 'short', 'uefa_club_name', 'fifa_country_code'):
            alias = team.get(field)
            if alias and len(alias) <= limit:
                return alias
        return name[:limit - 1].rstrip() + '…'
    return name


def _row_text(language, state, rank, row):
    name = _team_label(state, row['team_id'])
    points = i18n.single(language, f"{row['points']} 分", f"{row['points']} pts")
    return f"{rank}   {name}   {points}   {row['goal_difference']:+d}"


def _standing_boards(state):
    if state['mode'] == 'UCL':
        standing = rules.standings(state)
        if ranking := state.get('league_ranking'):
            table = {row['team_id']: row for row in standing}
            standing = [table[team] for team in ranking]
        return [('', standing)]
    ranking = state.get('qualification', {}).get('group_rankings') or rules.standings(state)
    boards = []
    for group, teams in sorted(state['groups'].items()):
        rows = ranking[group]
        if not any(row['played'] for row in rows):
            table = {row['team_id']: row for row in rows}
            rows = [table[team] for team in teams]
        boards.append((group, rows))
    return boards


def group_overview(mode, edition, state, language, native_team):
    """Keep the native draw's team IDs and ordered group seats intact."""
    if state is None:
        groups = edition['definition'].get('groups', {})
        return [
            dict(group_index=page, team_index=slot, team_id=native_team(team))
            for page, group in enumerate(sorted(groups), 1)
            for slot, team in enumerate(groups[group], 1)
        ], {}

    competition = i18n.competition_title(language, mode)
    if mode == 'UCL':
        title = i18n.single(language, f'{competition}联赛积分榜', f'{competition} league standings')
    else:
        title = i18n.single(language, f'{competition}小组积分榜', f'{competition} group standings')

    text = {'0': title}
    rows = []
    page = 0
    for group, board in _standing_boards(state):
        for offset in range(0, len(board), RANKS_PER_PLATE):
            page += 1
            plate = board[offset:offset + RANKS_PER_PLATE]
            base = page * TEXTS_PER_PLATE
            text[str(base)] = (i18n.single(language, f'{group} 组', f'Group {group}') if group else
                               i18n.single(language, f'第 {offset + 1}–{offset + len(plate)} 名',
                                           f'Places {offset + 1}–{offset + len(plate)}'))
            for slot, row in enumerate(plate, 1):
                rows.append(dict(group_index=page, team_index=slot, team_id=native_team(row['team_id'])))
                text[str(base + slot)] = _row_text(language, state, offset + slot, row)
    return rows, text


def _pages(section, title, rows, focus=None):
    """Keep related rows together; the initial plate can be anywhere in a long table."""
    count = (len(rows) + RANKS_PER_PLATE - 1) // RANKS_PER_PLATE
    start = len(section['pages'])
    for index in range(count):
        offset = index * RANKS_PER_PLATE
        heading = title if count == 1 else f'{title}  {index + 1}/{count}'
        section['pages'].append(dict(title=heading, rows=rows[offset:offset + RANKS_PER_PLATE]))
    if focus is not None:
        section['initial'] = start + focus // RANKS_PER_PLATE


def _fixture_sides(state, match, language, row):
    """One native row per side keeps each crest beside the team it identifies."""
    tr = partial(i18n.single, language)
    result = match['result']
    extra = (result or {}).get('extra_time') or (0, 0)
    sides = []
    for i, (side, label) in enumerate((('home', tr('主队', 'Home')), ('away', tr('客队', 'Away')))):
        team = match[side + '_team_id']
        score = str(result[side + '_goals'] + extra[i]) + '   ' if result is not None else ''
        sides.append(row(f'{label}   {score}{_side_label(state, team, 24)}', team))
    return sides


def _fixture_detail(state, match, language, row, names):
    tr = partial(i18n.single, language)
    heading = _day_title(match['stage'], match['round'], state['mode'], language)
    label = _fixture_label(match, language)
    if label:
        heading += '   ' + label
    lines = _fixture_sides(state, match, language, row)
    result = match['result']
    if result is None:
        lines.append(row(tr('尚未开赛', 'Not played yet')))
    else:
        if result.get('extra_time') is not None:
            regulation = f"{result['home_goals']}–{result['away_goals']}"
            extra = '–'.join(map(str, result['extra_time']))
            lines.append(row(tr(f'常规时间 {regulation}   加时 {extra}',
                                f'90 min {regulation}   Extra time {extra}')))
        if pens := result.get('penalties'):
            lines.append(row(tr('点球大战', 'Penalties') + f'   {pens[0]}–{pens[1]}'))
        if match.get('legs') == 2 and (aggregate := result.get('aggregate')):
            lines.append(row(tr('两回合总比分', 'Aggregate') +
                             f"   {aggregate['home_goals']}–{aggregate['away_goals']}"))
        if points := rules.fixture_points(match):
            lines.append(row(tr('本场积分', 'Match points') + f'   {points[0]}–{points[1]}'))
        elif winner := result.get('winner_team_id'):
            lines.append(row(tr('胜者', 'Winner') + '   ' + _team_label(state, winner), winner))

        scorers = cup_report.match_rankings(match)
        contributions = {}
        for column, key in enumerate(('goal_ranking', 'assist_ranking')):
            for player in scorers[key]:
                identity = (player['team_id'], player['player_id'])
                contributions.setdefault(identity, [0, 0])[column] += player['value']
        for side, own_extra in zip(('home', 'away'), result.get('extra_time') or (0, 0)):
            team = match[side + '_team_id']
            uncredited = result[side + '_goals'] + own_extra
            for (tid, pid), (goals, assists) in contributions.items():
                if tid != team:
                    continue
                stats = []
                if goals:
                    stats.append(tr(f'{goals} 球', f'Goals {goals}'))
                if assists:
                    stats.append(tr(f'{assists} 助攻', f'Assists {assists}'))
                uncredited -= goals
                lines.append(row('   '.join([names.get(pid) or f'#{pid}', *stats]), team))
            if uncredited > 0:
                lines.append(row(_team_label(state, team, 16) + '   ' +
                                 tr(f'{uncredited} 球未记录进球者', f'{uncredited} goals without a recorded scorer'), team))
    pages = []
    for start in range(0, len(lines), RANKS_PER_PLATE):
        page_title = heading if not start else (
            _team_label(state, match['home_team_id'], 12) + ' / ' +
            _team_label(state, match['away_team_id'], 12) + '   ' + tr('球员数据', 'Player stats'))
        pages.append(dict(title=page_title, rows=lines[start:start + RANKS_PER_PLATE]))
    return pages


def _day_title(stage, day, mode, language):
    tr = partial(i18n.single, language)
    label = _stage(stage, language)
    if stage in ('group', 'league'):
        return f'{label}  ' + tr(f'第 {day} 轮', f'Matchday {day}')
    if mode == 'UCL' and stage != 'final':
        return f'{label}  ' + tr(f'第 {day} 回合', f'Leg {day}')
    return label


def _side_label(state, team, limit=13):
    label = _team_label(state, team, limit)
    return '★ ' + label if team == state['user_team_id'] else label


def _fixture_badge(state, match):
    return state['user_team_id'] if match['away_team_id'] == state['user_team_id'] else match['home_team_id']


def _scoreline(state, match, language, *, aggregate=False):
    tr = partial(i18n.single, language)
    result = match['result']
    limit = 10 if result and (result.get('penalties') or result.get('extra_time') is not None) else 13
    home = _side_label(state, match['home_team_id'], limit)
    away = _side_label(state, match['away_team_id'], limit)
    if result is None:
        return f'{home}  vs  {away}'
    extra = result.get('extra_time') or (0, 0)
    home_goals = result['home_goals'] + extra[0]
    away_goals = result['away_goals'] + extra[1]
    text = f'{home}  {home_goals}–{away_goals}  {away}'
    if result.get('extra_time') is not None:
        text += tr('  加时', '  AET')
    if aggregate and match.get('legs') == 2 and (total := result.get('aggregate')):
        value = f"{total['home_goals']}–{total['away_goals']}"
        text += tr(f'  总比分 {value}', f'  agg {value}')
    if pens := result.get('penalties'):
        text += tr(f'  点球 {pens[0]}–{pens[1]}', f'  pens {pens[0]}–{pens[1]}')
    return text


def _fixture_label(match, language):
    tr = partial(i18n.single, language)
    if match['id'] == 'medal_matches:103':
        return tr('季军赛', 'Third place')
    if match['id'] == 'medal_matches:104':
        return tr('决赛', 'Final')
    if group := match.get('group'):
        return tr(f'{group}组', f'Group {group}')
    return ''


def _table_section(section, state, language, row):
    tr = partial(i18n.single, language)
    own_place = ''
    for group, board in _standing_boards(state):
        group_name = tr(f'{group} 组', f'Group {group}') if group else i18n.labels(language)['league']
        heading = group_name + tr('　积分　胜/平/负　进/失　净胜', '   Pts   W/D/L   GF/GA   GD')
        table = []
        focus = None
        for rank, standing in enumerate(board, 1):
            team = standing['team_id']
            wins = standing['wins']
            draws = standing['points'] - 3 * wins
            losses = standing['played'] - wins - draws
            if team == state['user_team_id']:
                focus = rank - 1
                place = (tr(f'第 {rank} 名', f'Rank {rank}') if standing['played'] else
                         tr('尚未出场', 'Yet to play'))
                own_place = f'{group_name}  {place}'
                preview = [row(own_place), row(_side_label(state, team, 24), team)]
                if standing['played']:
                    pts = standing['points']
                    gd = standing['goal_difference']
                    preview += [row(tr(f'{pts} 积分　净胜 {gd:+d}', f'{pts} pts   GD {gd:+d}')),
                                row(tr(f'{wins} 胜　{draws} 平　{losses} 负',
                                       f'{wins} W   {draws} D   {losses} L'))]
                section['preview'] = preview
            position = str(rank) if standing['played'] else '–'
            text = (f"{position}  {_side_label(state, team)}  {standing['points']}  {wins}/{draws}/{losses}  "
                    f"{standing['goals_for']}/{standing['goals_against']}  {standing['goal_difference']:+d}")
            table.append(row(text, team))
        _pages(section, heading, table, focus)
    if state['mode'] != 'UCL':
        _third_place_pages(section, state, language, row)
    return own_place


def _third_place_pages(section, state, language, row):
    if not any(m['stage'] == 'group' and m['result'] is not None for m in state['matches']):
        return
    tr = partial(i18n.single, language)
    ranked = rules.third_place_standings(state)
    frozen = state.get('qualification', {}).get('third_place_rankings')
    cutoff = 4 if state['mode'] == 'EURO' else 8
    if frozen is None:
        ranked = [item for item in ranked if item['played']]
        title = tr(f'小组第三名即时排名　前 {cutoff} 名晋级', f'Third-place standings   Top {cutoff} advance')
    else:
        qualified = {item['team_id'] for item in frozen}
        ranked = [*frozen, *(item for item in ranked if item['team_id'] not in qualified)]
        title = tr(f'小组第三名最终排名　前 {cutoff} 名晋级', f'Final third-place standings   Top {cutoff} advance')
    lines = []
    for place, item in enumerate(ranked, 1):
        team, group = item['team_id'], item['group']
        if frozen is None:
            status = tr('晋级区', 'In') if place <= cutoff else tr('线外', 'Out')
        else:
            status = tr('已晋级', 'Qualified') if place <= len(frozen) else tr('未晋级', 'Out')
        points = tr(f"{item['points']}分", f"{item['points']} pts")
        name = _side_label(state, team, 12)
        lines.append(row(f"{place}  {group}  {name}  {points}  {item['goal_difference']:+d}  {status}", team))
    _pages(section, title, lines)


def _schedule_section(section, state, language, row, focus_id, names):
    mode = state['mode']
    tr = partial(i18n.single, language)
    originals = {m['id']: m for m in state['matches']}
    for day in cup_report.schedule(state):
        title = _day_title(day['stage'], day['round'], mode, language)
        fixtures = []
        focus = None
        for match in day['match_list']:
            prefix = _fixture_label(match, language)
            if match['id'] == focus_id:
                focus = len(fixtures)
                status = tr('下一场', 'Up next') if match['result'] is None else tr('赛果', 'Result')
                section['preview'] = [row(status + '   ' + (prefix if match['stage'] == 'medal_matches' else title)),
                                      *_fixture_sides(state, match, language, row)]
            score = _scoreline(state, match, language, aggregate=True)
            fixtures.append(row(f'{prefix}   {score}' if prefix else score, _fixture_badge(state, match)))
        if undrawn := day.get('undrawn'):
            fixtures.append(row(tr(f'{undrawn} 场对阵待定', f'{undrawn} fixtures to be drawn')))
        start_page = len(section['pages'])
        _pages(section, title, fixtures, focus)
        for index, page in enumerate(section['pages'][start_page:]):
            start = index * RANKS_PER_PLATE
            matches = day['match_list'][start:start + RANKS_PER_PLATE]
            if not matches:
                continue
            page['id'] = matches[0]['id']
            details = []
            for match in matches:
                if match['id'] == focus_id:
                    page['detail_initial'] = len(details)
                details.extend(_fixture_detail(state, originals[match['id']], language, row, names))
            page['details'] = details


def _knockout_section(section, state, language, row, focus_id):
    tr = partial(i18n.single, language)
    by_id = {match['id']: match for match in state['matches']}
    mode = state['mode']
    for round_data in cup_report.knockout_bracket(state):
        stage = round_data['stage']
        title = _stage(stage, language)
        played = f"{round_data['played']}/{round_data['match_count']}"
        goals, decided = round_data['goals'], round_data['decided']
        title += tr(f"　已赛 {played}　{goals} 球　{decided} 组决出",
                    f"   {played} played   {goals} goals   {decided} decided")
        lines = []
        focus = 0 if stage == state['phase'] else None
        for tie in round_data['ties']:
            number = tie['number']
            prefix = tr(f'第{number}场', f'Match {number}') if mode == 'WORLD_CUP' else str(tie['slot'])
            if tie['match_ids']:
                if focus_id in tie['match_ids']:
                    focus = len(lines)
                matches = [by_id[identity] for identity in tie['match_ids']]
                match = next((m for m in reversed(matches) if m['result'] is not None), matches[0])
                detail = _scoreline(state, match, language, aggregate=True)
                if match['legs'] == 2:
                    prefix += tr(f"  第{match['leg']}回合", f"  Leg {match['leg']}")
                elif medal := _fixture_label(match, language):
                    prefix = medal
                team = _fixture_badge(state, match)
            else:
                team = None
                slots = tie['group_slots']
                if slots:
                    detail = '  vs  '.join(_group_slot_name(slot, language) for slot in slots)
                elif stage == 'medal_matches':
                    detail = (tr('半决赛负者争夺季军', 'Semi-final losers play for third place')
                              if number == 103 else tr('半决赛胜者争夺冠军', 'Semi-final winners play for the title'))
                else:
                    detail = tr('对阵待定', 'To be drawn')
            if tie['next_slot']:
                if stage == 'semi_finals' and mode == 'WORLD_CUP':
                    detail += tr('  ·  胜者进决赛', '  ·  Winner to final')
                else:
                    dest = tie['next_slot']
                    if mode == 'WORLD_CUP':
                        dest = rules.WC_KNOCKOUT_NUMBERS[tie['next_stage']][dest - 1]
                        detail += tr(f'  → 第{dest}场', f'  → Match {dest}')
                    else:
                        detail += '  → ' + _stage(tie['next_stage'], language) + f' {dest}'
            lines.append(row(f'{prefix}   {detail}', team))
        if state['phase'] == 'complete' and stage in ('medal_matches', 'final'):
            focus = len(lines) - 1
        if focus is not None or 'preview' not in section:
            section['preview'] = [row(_stage(stage, language))]
            match_ids = round_data['ties'][focus or 0]['match_ids']
            if match_ids:
                match = by_id[focus_id] if focus_id in match_ids else by_id[match_ids[-1]]
                section['preview'].extend(_fixture_sides(state, match, language, row))
                winner = (match.get('result') or {}).get('winner_team_id')
                if winner:
                    final = stage == 'final' or match['id'] == 'medal_matches:104'
                    caption = tr('冠军', 'Champion') if final else tr('胜者', 'Winner')
                    section['preview'].append(row(caption + '   ' + _team_label(state, winner), winner))
            elif state['phase'] not in ('group', 'league'):
                section['preview'].append(row(tr('对阵待定', 'To be drawn')))
            elif mode == 'UCL':
                section['preview'].append(row(tr('联赛第 9–24 名参加附加赛', 'League places 9–24 enter the play-offs')))
            else:
                cutoff = 4 if mode == 'EURO' else 8
                section['preview'].extend([
                    row(tr('每组前两名直接晋级', 'The top two in each group qualify')),
                    row(tr(f'成绩最好的 {cutoff} 支小组第三名晋级', f'The best {cutoff} third-placed teams also qualify'))])
        _pages(section, title, lines, focus)


def _players_sections(sections, state, language, row, ranks, names):
    tr = partial(i18n.single, language)
    for key, players in ranks.items():
        section = sections[key]
        title = section['title'] + tr('  ·  全赛事', '  ·  All stages')
        lines = []
        for player in players:
            card = player['player_id']
            name = names.get(card) or f'#{card}'
            if len(name) > 21:
                name = name[:20].rstrip() + '…'
            team = player['team_id']
            value = player['value']
            stat = (tr(f'{value} 球', f'{value} G') if key == 'goal_ranking' else
                    tr(f'{value} 助攻', f'{value} A'))
            text = f"{player['rank']}   {name}   {stat}   {_team_label(state, team, 12)}"
            lines.append(row(text, team))
        empty = (tr('本届暂无进球者记录', 'No scorers recorded this edition') if key == 'goal_ranking' else
                 tr('本届暂无助攻记录', 'No assists recorded this edition'))
        _pages(section, title, lines or [row(empty)])
        section['preview'] = lines[:3] or [row(empty)]


def _format_pages(section, mode, language, row):
    tr = partial(i18n.single, language)
    summary = cup_report.rules_summary(mode, language)
    lines = []
    for sentence in re.split(r'。|\.\s*', summary):
        if not sentence:
            continue
        # Break at natural phrase boundaries so the game's single-line name
        # widget never receives an entire paragraph of qualification rules.
        if language in ('zha', 'chi'):
            parts = re.split('[，；]', sentence)
        else:
            parts = textwrap.wrap(sentence, 50, break_on_hyphens=False)
        lines.extend(row(part) for part in parts)
    _pages(section, tr('赛制与晋级', 'Format and qualification'), lines)


def _published_draw(mode, edition, language, sections, row):
    """A pre-entry preview uses published seats. The actual draw belongs to the edition."""
    tr = partial(i18n.single, language)
    teams = edition.get('teams', [])
    by_id = {team['id']: team for team in teams if team.get('id')}
    definition = edition.get('definition', {})
    waiting = tr('请先选择参赛球队', 'Choose a team to enter')
    _pages(sections['progress'], i18n.competition_title(language, mode), [row(waiting)])
    table = sections['standings']
    for group, members in sorted(definition.get('groups', {}).items()):
        names = [row((by_id.get(team) or {}).get('name') or str(team), team) for team in members if team]
        if names:
            _pages(table, tr(f'{group} 组  ·  抽签结果', f'Group {group}  ·  Draw'), names)
    if mode == 'UCL' and teams:
        _pages(table, tr('联赛阶段参赛球队', 'League-phase teams'),
               [row(team['name'], team.get('id')) for team in teams])
    if not table['pages']:
        _pages(table, table['title'], [row(tr('参赛名单待定', 'Participants to be confirmed'))])

    matchdays = {}
    for fixture in definition.get('league_fixtures', []):
        names = [fixture.get(side + '_name') or (by_id.get(fixture.get(side + '_team_id')) or {}).get('name')
                 or tr('待定', 'TBD') for side in ('home', 'away')]
        matchdays.setdefault(fixture['round'], []).append(row('  vs  '.join(names), fixture.get('home_team_id')))
    for day, fixtures in sorted(matchdays.items()):
        _pages(sections['schedule'], _day_title('league', day, mode, language), fixtures)
    if not matchdays:
        _pages(sections['schedule'], sections['schedule']['title'],
               [row(tr('选队后生成本届赛程', 'Fixtures are created after team selection'))])
    rounds = [row(_stage(stage, language) + tr(f'　{ties * legs} 场', f'   {ties * legs} matches'))
              for stage, ties, legs in cup_report.KNOCKOUT[mode]]
    _pages(sections['knockout'], sections['knockout']['title'], rounds)
    for key in ('goal_ranking', 'assist_ranking'):
        _pages(sections[key], sections[key]['title'], [row(tr('尚未开赛', 'The competition has not started'))])


def competition_overview(mode, edition, state, language, native_team):
    """Build every native report plate from the same edition without advancing it."""
    language = language if language in i18n.ROWS else 'zha'
    tr = partial(i18n.single, language)
    labels = i18n.labels(language)
    title = i18n.competition_title(language, mode)
    sections = {
        key: dict(key=key, title=caption, initial=0, pages=[])
        for key, caption in (
            ('progress', tr('赛事进度', 'Tournament progress')), ('standings', labels['standings']),
            ('goal_ranking', labels['scorers']), ('assist_ranking', labels['assists']),
            ('schedule', labels['schedule']), ('knockout', labels['knockout']))
    }
    snapshot = dict(title=f"{title} · {labels['overview']}", competition=title, match_title=labels['match_details'],
                    default='progress', sections=list(sections.values()))
    native_ids = {}

    def row(text, team=None):
        # The stock FString bridge accepts at most 96 UTF-16 code units.
        encoded = text.encode('utf-16-le')
        if len(encoded) > 192:
            text = encoded[:190].decode('utf-16-le', errors='ignore') + '…'
        values = dict(text=text)
        if team is not None:
            if team not in native_ids:
                native_ids[team] = native_team(team)
            if native_ids[team]:
                values['team_id'] = native_ids[team]
        return values

    if not state:
        _published_draw(mode, edition, language, sections, row)
        _format_pages(sections['progress'], mode, language, row)
        return snapshot

    team = state['user_team_id']
    matches = state['matches']
    phase = state['phase']
    own = [m for m in matches if team in (m['home_team_id'], m['away_team_id'])]
    latest = next((m for m in reversed(own) if m['result'] is not None), None)
    upcoming = min((m for m in own if m['stage'] == phase and m['result'] is None),
                   key=lambda m: m['round'], default=None)
    focus = upcoming or latest
    if phase == 'complete':
        focus = next((m for m in reversed(matches) if m['result'] is not None), focus)
    focus_id = focus['id'] if focus else None
    ranks = cup_report.rankings(state)
    names = ranking_player_names(ranks, language)
    placement = _table_section(sections['standings'], state, language, row)
    _schedule_section(sections['schedule'], state, language, row, focus_id, names)
    _knockout_section(sections['knockout'], state, language, row, focus_id)
    _players_sections(sections, state, language, row, ranks, names)

    played = sum(m['result'] is not None for m in matches)
    total = (sum(m['stage'] in ('group', 'league') for m in matches)
             + sum(ties * legs for _, ties, legs in cup_report.KNOCKOUT[mode]))
    progress = [row(_stage(phase, language) + tr(f'　已赛 {played}/{total} 场', f'   {played}/{total} played'))]
    if champion := state.get('champion_team_id'):
        progress.append(row(tr('冠军　', 'Champion   ') + _team_label(state, champion), champion))
    progress.append(row(tr('★ 本队　', '★ Your team   ') + f'{_team_label(state, team)}   {placement}', team))
    if phase != 'complete' and rules.elimination_fixture(state):
        progress.append(row(tr('本队已出局', 'Your team was eliminated'), team))
    if upcoming:
        progress.append(row(tr('下一场　', 'Next   ') + _scoreline(state, upcoming, language),
                            team))
    if latest:
        progress.append(row(tr('上一场　', 'Last result   ') + _scoreline(state, latest, language, aggregate=True),
                            team))
    sections['progress']['preview'] = progress
    _pages(sections['progress'], f"{title}  {state['edition']}", progress)
    _format_pages(sections['progress'], mode, language, row)
    return snapshot


def round_title(state, fixtures, language):
    """Summarize the actual native round beside its selected team's fixture."""
    if not fixtures:
        return ''
    from local_cup_api import STAGES, STAGES_EN

    stage = fixtures[0]['stage']
    title = i18n.single(language, STAGES[stage], STAGES_EN[stage])
    if fixtures[0]['legs'] == 2:
        leg = fixtures[0]['leg']
        title += i18n.single(language, f'  第 {leg} 回合', f'  Leg {leg}')
    team = state['user_team_id']
    own = next((match for match in fixtures if team in
                (match['home_team_id'], match['away_team_id'])), None)
    if own is None:
        return title
    home = _team_label(state, own['home_team_id'])
    away = _team_label(state, own['away_team_id'])
    result = own.get('result')
    score = 'vs'
    penalties = ''
    if result:
        extra = result.get('extra_time') or (0, 0)
        score = f"{result['home_goals'] + extra[0]}–{result['away_goals'] + extra[1]}"
        if result.get('penalties'):
            first, second = result['penalties']
            penalties = i18n.single(language, f'  点球 {first}–{second}', f'  pens {first}–{second}')
    return f'{title}    {home} {score} {away}{penalties}'
