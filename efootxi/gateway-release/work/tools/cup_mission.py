"""Native challenge-page projection for cup events, without donor rewards.

Each native event keeps the same match indices as rounds are drawn.
Advancement remains owned by the cup draw.
"""
from __future__ import annotations

import cup_competition


CPU_LEVELS = ('VERYEASY', 'EASY', 'NORMAL', 'HARD', 'VERYHARD', 'HARDEST', 'LEGEND')
DEFAULT_CPU_LEVEL = 'LEGEND'
FIRST_STAGES = ('group', 'league')
KNOCKOUT_MATCH_COUNTS = {'UCL': 9, 'WORLD_CUP': 5, 'EURO': 4}


def current_cpu_level(state):
    level = state.get('cpu_level') if state else None
    return level if level in CPU_LEVELS else DEFAULT_CPU_LEVEL


def empty_reward():
    return dict(reward_count=0, event_reward_list=[], rank_from=0, rank_to=0,
                panel_mission_progress_info=[])


def stage_matches(state, stage=None):
    if not state:
        return []
    team = state['user_team_id']
    return [row for row in state['matches'] if row['stage'] == (stage or state['phase'])
            and team in (row['home_team_id'], row['away_team_id'])]


def event_matches(state, knockout):
    if not state:
        return []
    team = state['user_team_id']
    return [row for row in state['matches'] if (row['stage'] not in FIRST_STAGES) == knockout
            and team in (row['home_team_id'], row['away_team_id'])]


def info_fields(state=None, *, knockout=None, mode=None):
    """Advertise the whole knockout path, including rounds yet to be drawn."""
    if knockout is None:
        knockout = bool(state and state['phase'] not in FIRST_STAGES)
    if knockout:
        mode = state['mode'] if state else mode
        count = KNOCKOUT_MATCH_COUNTS[mode]
        if mode == 'UCL' and state and state['user_team_id'] in state.get('league_ranking', [])[:8]:
            count -= 2
    else:
        count = len(event_matches(state, False))
    return dict(ch_mission_info_list=[dict(ch_mission='NORMAL',
                match_count=max(1, count),
                clear_condition=dict(type='NONE', value=0),
                ch_ai_com_level_list=list(CPU_LEVELS),
                # 0x754c7fc reads a three-field object. The wrapper contains
                # one current match, independently of the saved cup round.
                compe_phase_info=dict(compe_phase_id=0, mission_number=1,
                                      total_mission_count=1))],
                ch_clear_count_limit=0, ch_enable_change_cpu_level='YES',
                ch_is_ftue='NO', ch_is_challenge_unlocked='YES')


def log_fields(state=None, *, stage=None):
    """Pair the event-wide counter with its info row, without granting rewards."""
    stage = stage or (state['phase'] if state else None)
    knockout = stage not in (None, *FIRST_STAGES)
    matches = event_matches(state, knockout)
    played = wins = points = goals = difference = 0
    for match in matches:
        result = match['result']
        if result is None:
            continue
        side = int(match['away_team_id'] == state['user_team_id'])
        extra = result.get('extra_time') or (0, 0)
        totals = (result['home_goals'] + extra[0], result['away_goals'] + extra[1])
        played += 1
        goals += totals[side]
        difference += totals[side] - totals[1-side]
        match_points = cup_competition.fixture_points(match)
        if match_points is not None:
            points += match_points[side]
            wins += match_points[side] == 3
        else:
            deciding = result.get('penalties') or totals
            wins += deciding[side] > deciding[1-side]
    cleared = (state['phase'] == 'complete' and state.get('champion_team_id') == state['user_team_id']
               if knockout and state else stage_outcome(state, stage) == 'CLEAR')
    return dict(ch_mission_log=[dict(ch_mission='NORMAL', com_level=current_cpu_level(state),
                is_entry_mission='YES', is_current_mission='YES', win_num=wins,
                win_point=points, goals=goals, goal_diff=difference, played_match_num=played,
                cleared_count=int(cleared), ch_rival_team_id=0,
                first_clear_reward_list=empty_reward(),
                first_reward_second_list=empty_reward(), vscom_event_reward=[],
                first_cleared_com_level='VERYEASY', can_skip='NO')],
                pt_event_point=0, pt_cleared_point=0, pt_rest_point=0,
                pt_main_rest_point=0, pt_next_reward=[], pt_main_reward=[],
                pt_is_next_reward_dialog='NO')


def stage_outcome(state, stage=None):
    if not state:
        return 'IN_PROGRESS'
    stage = stage or state['phase']
    matches = stage_matches(state, stage)
    if not matches or any(row['result'] is None for row in matches):
        return 'IN_PROGRESS'
    team = state['user_team_id']
    if stage in FIRST_STAGES:
        qualified = cup_competition.qualified_for_knockout(state)
        return ('CLEAR' if qualified else 'FAILED') if qualified is not None else 'IN_PROGRESS'
    if stage == 'semi_finals' and state['mode'] == 'WORLD_CUP':
        return 'CLEAR'
    # The final leg decides the tie, including aggregate goals and penalties.
    final = next((row for row in reversed(matches) if row['leg'] == row['legs']), None)
    winner = (final['result'] or {}).get('winner_team_id') if final else None
    if winner is None:
        return 'IN_PROGRESS'
    return 'CLEAR' if winner == team else 'FAILED'


def result_status(state, stage):
    """Wire enum read by the native result page at 0x769db78."""
    eliminated = cup_competition.elimination_fixture(state)
    if eliminated and eliminated['stage'] == stage:
        # Close the native challenge while the match outcome retains the
        # actual score and the competition report shows the elimination.
        return 'CHALLENGE_CLEARED'
    outcome = stage_outcome(state, stage)
    if outcome == 'FAILED':
        return 'FAILED'
    if outcome == 'CLEAR':
        if state['phase'] == 'complete' and state.get('champion_team_id') == state['user_team_id']:
            return 'ALL_CLEARED'
        if stage in ('group', 'league') or state['phase'] == 'complete':
            return 'CHALLENGE_CLEARED'
    return 'CONTINUE'
