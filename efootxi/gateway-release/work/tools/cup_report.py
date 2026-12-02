"""Read-only cup views and match-scoped player events."""
from collections import defaultdict

import cup_competition

KNOCKOUT = {
    'UCL': (('playoffs', 8, 2), ('round_of_16', 8, 2), ('quarter_finals', 4, 2),
            ('semi_finals', 2, 2), ('final', 1, 1)),
    'WORLD_CUP': (('round_of_32', 16, 1), ('round_of_16', 8, 1), ('quarter_finals', 4, 1),
                  ('semi_finals', 2, 1), ('medal_matches', 2, 1)),
    'EURO': (('round_of_16', 8, 1), ('quarter_finals', 4, 1), ('semi_finals', 2, 1), ('final', 1, 1)),
}


def rules_summary(mode, language='zha'):
    from cup_i18n import single

    zh = {
        'UCL': '36 支球队各打 8 场联赛阶段比赛。第 1 至 8 名直接晋级 16 强，第 9 至 24 名争夺另外 8 个名额。附加赛至半决赛采用主客场两回合，决赛单场决胜。',
        'WORLD_CUP': '48 支球队分为 12 组，每组 4 队各打 3 场。小组前两名及成绩最好的 8 支第三名晋级 32 强。淘汰赛单场决胜。',
        'EURO': '24 支球队分为 6 组，每组 4 队各打 3 场。小组前两名及成绩最好的 4 支第三名晋级 16 强。淘汰赛单场决胜。',
    }[mode]
    en = {
        'UCL': '36 teams play eight league-phase matches each. The top eight advance directly to the round of 16. Teams ranked 9–24 compete for the other eight places. From the play-offs through the semi-finals, ties are played over two legs. The final is a single match.',
        'WORLD_CUP': '48 teams play in 12 groups of four, with three matches per team. The top two from each group and the eight best third-placed teams advance to the round of 32. Knockout ties are single matches.',
        'EURO': '24 teams play in six groups of four, with three matches per team. The top two from each group and the four best third-placed teams advance to the round of 16. Knockout ties are single matches.',
    }[mode]
    return single(language, zh, en)


def recorded_events(conn, request, game, result):
    import match_protocol
    import match_stats
    import season_rankings

    context = game['match_context']
    side = game['user_side']
    opponent = game['opponent_team_id']
    extra = result.get('extra_time') or (0, 0)
    resolved = dict(side=side, gave_up=False, home=result['home_goals'] + extra[0],
                    away=result['away_goals'] + extra[1])
    own_team = context['home_team_id' if side == 'HOME' else 'away_team_id']
    own_squad = (game.get('start_reply') or {}).get('squad_data_' + side.lower()) or {}
    own_refs = [[row['gameplayer_id']['id'], row['gameplayer_id']['serial']]
                for row in own_squad.get('player_list', [])]
    opponent_refs = [row['gameplayer_id']['id'] for row in game['opponent'].get('player_list', [])]
    events = {}
    try:
        rows = match_stats.decode_result(conn, request, dict(eligible_player_instances=own_refs), resolved)
        events['own'] = season_rankings._own_rows(rows, dict(team_id=own_team))
    except match_protocol.MatchError:
        pass  # A later identical result can fill missing event vectors.
    try:
        events['opponent'] = season_rankings._opponent_rows(request, {}, resolved,
            dict(opponent_team_id=opponent, opponent_roster=opponent_refs))
    except match_protocol.MatchError:
        pass
    return events


def standings(state):
    rows = cup_competition.standings(state)
    return [{'group': '', 'rows': rows}] if isinstance(rows, list) else [
        {'group': group, 'rows': ranks} for group, ranks in rows.items()]


def schedule(state):
    """Group by stage and matchday because round numbers restart at each stage."""
    rounds = {}
    for match in state['matches']:
        key = (match['stage'], match['round'])
        group = rounds.setdefault(key, dict(stage=key[0], round=key[1], match_list=[]))
        group['match_list'].append({key: value for key, value in match.items() if key != 'player_events'})
    for stage, slots, legs in KNOCKOUT[state['mode']]:
        for leg in range(1, legs + 1):
            day = rounds.setdefault((stage, leg), dict(stage=stage, round=leg, match_list=[]))
            day['undrawn'] = slots - len(day['match_list'])
    return list(rounds.values())


def knockout_bracket(state):
    """Show drawn ties and fixed advancement slots without predicting winners."""
    by_stage = defaultdict(dict)
    for match in state['matches']:
        if match['stage'] not in ('group', 'league'):
            by_stage[match['stage']].setdefault(match['tie_id'], []).append(match)
    mode = state['mode']
    stages = KNOCKOUT[mode]
    group_slots = cup_competition.group_knockout_slots(mode) if mode != 'UCL' else ()
    rounds = []
    for i, (stage, count, legs) in enumerate(stages):
        following = stages[i+1][0] if i+1 < len(stages) else None
        drawn = by_stage[stage]
        numbers = cup_competition.WC_KNOCKOUT_NUMBERS[stage] if mode == 'WORLD_CUP' else range(1, count+1)
        keys = [f'{stage}:tie:{number}' if legs == 2 else f'{stage}:{number}' for number in numbers]
        legacy = iter(matches for key, matches in drawn.items() if key not in keys)
        ties = []
        for slot, (number, key) in enumerate(zip(numbers, keys), 1):
            matches = drawn.get(key)
            if matches is None:
                matches = next(legacy, [])
            matches = sorted(matches, key=lambda match: match['leg'])
            final = next((match for match in matches if match['leg'] == legs), None)
            path_seed = final.get('path_seed') if final else None
            next_slot = (slot+1)//2 if following else None
            if mode == 'WORLD_CUP':
                order = cup_competition.WC_KNOCKOUT_ORDER.get(stage)
                if order:
                    next_slot = next(j for j, pair in enumerate(order, 1) if number in pair)
                elif stage == 'semi_finals':
                    next_slot = 2
            if stage == 'playoffs':
                lanes = state.get('round_of_16_lanes', [])
                next_slot = lanes.index(path_seed)+1 if path_seed in lanes else None
            result = (final.get('result') or {}) if final else {}
            winner = result.get('winner_team_id')
            loser = None
            if winner is not None:
                loser = final['away_team_id'] if final['home_team_id'] == winner else final['home_team_id']
            ties.append(dict(slot=slot, number=number, path_seed=path_seed,
                             group_slots=group_slots[slot-1] if i == 0 and group_slots else (),
                             match_ids=[m['id'] for m in matches],
                             winner_team_id=winner, loser_team_id=loser,
                             next_stage=following if next_slot else None, next_slot=next_slot))
        results = [match['result'] for matches in drawn.values() for match in matches if match['result'] is not None]
        goals = sum(result['home_goals'] + result['away_goals'] + sum(result.get('extra_time') or (0, 0))
                    for result in results)
        rounds.append(dict(stage=stage, ties=ties, match_count=count * legs, played=len(results), goals=goals,
                           decided=sum(tie['winner_team_id'] is not None for tie in ties)))
    return rounds


def rankings(state):
    import season_rankings

    return season_rankings.ranking_rows(
        row for match in state['matches'] for rows in match.get('player_events', {}).values() for row in rows)


def match_rankings(match):
    import season_rankings
    return season_rankings.ranking_rows(row for rows in match.get('player_events', {}).values() for row in rows)


def competition_info(state):
    rounds = schedule(state)
    return dict(
        league_table=standings(state)[0]['rows'] if state['mode'] == 'UCL' else [],
        group_rounds=[day for day in rounds if day['stage'] == 'group'],
        knockout_rounds=[day for day in rounds if day['stage'] not in ('league', 'group')],
        **rankings(state),
    )
