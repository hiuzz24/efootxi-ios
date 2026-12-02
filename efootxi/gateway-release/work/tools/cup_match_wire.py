"""Read actual stadium-side scores, including extra time and shoot-outs."""
from __future__ import annotations

from cup_service import CupError

SCORE_FIELDS = ('score_1st', 'score_2nd', 'score_ex1st', 'score_ex2nd', 'score_pk')


def legacy_history(game, result, native_result):
    """Recover an older recorded game's known aggregate and identity."""
    player = native_result.get('player_data') or {}
    user_id = player.get('user_id')
    if (type(user_id) is not int or not 0 < user_id < 2**32
            or player.get('side') != game['user_side']
            or native_result.get('gameend_reason') != 'NORMAL_END'):
        return None
    # The production game ID allocator uses Unix microseconds. Old saves
    # contain aggregate goals, but did not retain the split between halves.
    date = game['game_id'] // 1_000_000
    if date < 1_500_000_000:
        return None
    extra = result.get('extra_time') or (0, 0)
    penalties = result.get('penalties') or (0, 0)
    return dict(user_id=user_id, user_name=(player.get('user_info') or {}).get('user_name', ''),
                played_at=date, score=[
                    dict(zip(SCORE_FIELDS, (0, result[key], 0, extra[side], penalties[side]), strict=True))
                    for side, key in enumerate(('home_goals', 'away_goals'))])


def read_score(request, game, *, history=None):
    rows = request.get('score')
    if not isinstance(rows, list) or len(rows) != 2 or not all(isinstance(row, dict) for row in rows):
        raise CupError('two_cup_score_rows_required')
    labels = [row.get('side') for row in rows]
    if any(label is not None for label in labels):
        if set(labels) != {'HOME', 'AWAY'}:
            raise CupError('ambiguous_cup_score_sides')
        rows = [next(row for row in rows if row['side'] == side) for side in ('HOME', 'AWAY')]
        provenance = 'explicit_stadium_side'
    else:
        # Same observed order as the existing native match protocol. The
        # request's controlled-team side must not silently reverse these rows.
        provenance = 'legacy_stadium_order_unverified'
    for row in rows:
        if not any(key in row for key in ('score_1st', 'score_2nd')):
            raise CupError('missing_cup_regulation_score')
        for key in SCORE_FIELDS:
            value = row.get(key, 0)
            if type(value) is not int or not 0 <= value < 2**31:
                raise CupError('invalid_cup_score')
    normal = [row.get('score_1st', 0)+row.get('score_2nd', 0) for row in rows]
    extra = [row.get('score_ex1st', 0)+row.get('score_ex2nd', 0) for row in rows]
    penalty = [row.get('score_pk', 0) for row in rows]
    context = game['match_context']
    aggregate = context.get('aggregate') or dict(home_goals=0, away_goals=0)
    tied = normal[0]+aggregate['home_goals'] == normal[1]+aggregate['away_goals']
    if context.get('direct_group_penalties') is True:
        if any(extra):
            raise CupError('euro_group_shootout_cannot_have_extra_time')
        if any(penalty) and normal[0] != normal[1]:
            raise CupError('euro_group_shootout_requires_drawn_regulation_score')
    terminal = request.get('match_result') or {}
    reason = terminal.get('abnormalend_reason') or terminal.get('gameend_reason') or ''
    if reason not in ('', 'NOERR', 'NORMAL', 'NORMAL_END'):
        # Abandonment/forfeit handling must come from an explicit competition
        # rule. Do not turn an incomplete or corrupt match into a normal win.
        raise CupError('cup_match_not_normally_finished')
    discipline = request.get('cup_discipline', [0, 0])
    if (not isinstance(discipline, list) or len(discipline) != 2
            or any(type(value) is not int or value < 0 for value in discipline)):
        raise CupError('invalid_cup_discipline')
    if history is not None:
        history['score'] = [{key: row.get(key, 0) for key in SCORE_FIELDS} for row in rows]
    return dict(home_goals=normal[0], away_goals=normal[1],
                extra_time=extra if any(extra) or context['needs_extra_time'] and tied else None,
                penalties=penalty if any(penalty) else None, discipline=discipline,
                score_provenance=provenance)
