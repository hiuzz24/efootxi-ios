"""Read-only match centre. A fixture is shared by the calendar, bracket and match sheet."""
from functools import partial

import cup_competition as rules
import cup_i18n as i18n
import cup_report
from cup_native_overview import _day_title, _fixture_label, _standing_boards
from local_cup_api import _group_slot_name, _stage, ranking_player_names


def competition_screen(mode, edition, state, language):
    tr = partial(i18n.single, language)
    definition = edition.get('definition', {})
    own = state['user_team_id'] if state else None
    entrants = edition.get('teams', [])
    published = {str(t['id']): t for t in entrants if t.get('id')}
    teams = state['teams'] if state else published
    phase = state['phase'] if state else ''
    ranks = cup_report.rankings(state) if state else {'goal_ranking': [], 'assist_ranking': []}
    names = ranking_player_names(ranks, language)

    def player(row):
        return dict(name=names.get(row['player_id']) or tr('姓名待确认', 'Name unavailable'),
                    team=row['team_id'], rank=row['rank'], value=row['value'])

    fixture_rows, days, latest, upcoming, final = {}, [], None, None, None
    matches = {m['id']: m for m in state['matches']} if state else {}
    for day in cup_report.schedule(state) if state else ():
        label = _day_title(day['stage'], day['round'], mode, language)
        ids = []
        for match in day['match_list']:
            key = match['id']
            result = match['result']
            home, away = match['home_team_id'], match['away_team_id']
            item = dict(home=home, away=away, round=label, group=_fixture_label(match, language),
                        played=result is not None, own=own in (home, away))
            if result is not None:
                extra = result.get('extra_time')
                score = [result['home_goals'], result['away_goals']]
                item.update(score=[a + b for a, b in zip(score, extra or (0, 0))],
                            winner=result.get('winner_team_id'))
                if extra is not None:
                    item.update(regulation=score, extra=extra)
                if result.get('penalties'):
                    item['penalties'] = result['penalties']
                if match['legs'] == 2 and (aggregate := result.get('aggregate')):
                    item['aggregate'] = [aggregate['home_goals'], aggregate['away_goals']]
                if points := rules.fixture_points(match):
                    item['points'] = points
                records = cup_report.match_rankings(matches[key])
                item['scorers'] = [player(r) for r in records['goal_ranking']]
                item['assists'] = [player(r) for r in records['assist_ranking']]
                if item['own']:
                    latest = key
                if match['stage'] == 'final' or key == 'medal_matches:104':
                    final = key
            elif item['own'] and match['stage'] == phase and upcoming is None:
                upcoming = key
            fixture_rows[key] = item
            ids.append(key)
        days.append(dict(label=label, ids=ids, undrawn=day.get('undrawn', 0)))

    tables = []
    if state:
        for group, board in _standing_boards(state):
            rows = []
            for place, entry in enumerate(board, 1):
                wins = entry['wins']
                draws = entry['points'] - 3 * wins
                rows.append(dict(team=entry['team_id'], rank=place, played=entry['played'], points=entry['points'],
                                 wins=wins, draws=draws, losses=entry['played'] - wins - draws,
                                 gf=entry['goals_for'], ga=entry['goals_against'], gd=entry['goal_difference']))
            tables.append(dict(label=tr(f'{group} 组', f'Group {group}') if group else _stage('league', language),
                               rows=rows))
        if mode != 'UCL' and any(m['result'] is not None and m['stage'] == 'group' for m in matches.values()):
            frozen = state.get('qualification', {}).get('third_place_rankings')
            third = [r for r in rules.third_place_standings(state) if r['played']]
            if frozen is not None:
                advanced = {r['team_id'] for r in frozen}
                third = [*frozen, *(r for r in third if r['team_id'] not in advanced)]
            tables.append(dict(label=tr('最佳第三名', 'Third-place ranking'), third=True,
                               cutoff=4 if mode == 'EURO' else 8, final=frozen is not None,
                               rows=[dict(team=r['team_id'], rank=n, points=r['points'], gd=r['goal_difference'],
                                          group=r['group']) for n, r in enumerate(third, 1)]))
    else:
        boards = definition.get('groups', {}) if mode != 'UCL' else {}
        for group, ids in sorted(boards.items()):
            tables.append(dict(label=tr(f'{group} 组', f'Group {group}') if group else _stage('league', language),
                               entries=True, rows=[dict(team=t) for t in ids if t]))
        if mode == 'UCL' and entrants:
            tables.append(dict(label=_stage('league', language), entries=True,
                               rows=[dict(team=t.get('id'), name=t['name']) for t in entrants]))
        rounds = {}
        for n, match in enumerate(definition.get('league_fixtures', [])):
            day = match['round']
            label = _day_title('league', day, mode, language)
            key = f'published:{n}'
            fixture_rows[key] = dict(home=match.get('home_team_id'), away=match.get('away_team_id'),
                                     home_name=match.get('home_name'), away_name=match.get('away_name'),
                                     round=label, group='', own=False, played=False)
            rounds.setdefault(day, dict(label=label, ids=[], undrawn=0))['ids'].append(key)
        days.extend(rounds[d] for d in sorted(rounds))

    bracket = []
    if state:
        for stage in cup_report.knockout_bracket(state):
            ties = []
            for tie in stage['ties']:
                route = ''
                if stage['stage'] == 'semi_finals' and mode == 'WORLD_CUP':
                    route = tr('胜者进决赛，负者进季军赛', 'Winner to final, loser to third-place match')
                elif tie['next_slot']:
                    stage_id, slot = tie['next_stage'], tie['next_slot']
                    if mode == 'WORLD_CUP':
                        n = rules.WC_KNOCKOUT_NUMBERS[stage_id][slot - 1]
                        route = tr(f'胜者进入第 {n} 场', f'Winner advances to match {n}')
                    else:
                        route = _stage(stage_id, language) + tr(f' 第 {slot} 组对阵', f' · Tie {slot}')
                elif tie.get('path_seed'):
                    n = tie['path_seed']
                    route = tr(f'胜者对阵联赛第 {n} 名', f'Winner faces league rank {n}')
                number = tie['number']
                match_label = tr(f'第 {number} 场', f'Match {number}') if mode == 'WORLD_CUP' else tr(
                    f'对阵 {tie["slot"]}', f'Tie {tie["slot"]}')
                if stage['stage'] == 'medal_matches':
                    match_label = tr('季军赛', 'Third place') if number == 103 else tr('决赛', 'Final')
                ties.append(dict(label=match_label, route=route, ids=tie['match_ids'], winner=tie['winner_team_id'],
                                 slots=[_group_slot_name(s, language) for s in tie['group_slots']]))
            bracket.append(dict(id=stage['stage'], label=_stage(stage['stage'], language), ties=ties,
                                played=stage['played'], total=stage['match_count']))
    else:
        for stage, count, legs in cup_report.KNOCKOUT[mode]:
            bracket.append(dict(id=stage, label=_stage(stage, language), ties=[], played=0, total=count * legs))

    own_table = next((i for i,t in enumerate(tables) if not t.get('third') and
                      any(r['team'] == own for r in t['rows'])), 0)
    played = sum(m['result'] is not None for m in matches.values())
    total = (sum(m['stage'] in ('league','group') for m in matches.values())
             + sum(count * legs for _,count,legs in cup_report.KNOCKOUT[mode])) if state else 0
    return dict(mode=mode, language=language, title=i18n.competition_title(language, mode),
                labels=i18n.labels(language), instance=state.get('_instance', '') if state else '',
                phase=_stage(phase, language) if phase else '',
                phase_id=phase, own=own, own_table=own_table, champion=state.get('champion_team_id') if state else None,
                eliminated=bool(state and rules.elimination_fixture(state)), played=played, total=total,
                rules=cup_report.rules_summary(mode, language), upcoming=upcoming, latest=latest, final=final,
                teams={str(k): t.get('name') or published.get(str(k), {}).get('name') or tr(f'球队 {k}', f'Team {k}')
                       for k, t in teams.items()}, fixtures=fixture_rows, days=days,
                tables=tables, bracket=bracket, scorers=[player(r) for r in ranks['goal_ranking']],
                assists=[player(r) for r in ranks['assist_ranking']])
