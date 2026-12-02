"""Persist isolated cup competitions and exact match/roster/result identities.

The game adapter supplies owned-plan validation, official opponent bindings and
reply construction. This service never reads or rewrites My League, AI Division,
owned players, coaches, resource profiles or currency.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
import hashlib
import json
import time
import uuid

import cup_competition as rules
import cup_eligibility as eligibility
from cup_mission import CPU_LEVELS, DEFAULT_CPU_LEVEL, FIRST_STAGES, current_cpu_level


MODES = ('UCL', 'WORLD_CUP', 'EURO')
EVENTS = {'UCL': (1120106, 1120107), 'WORLD_CUP': (1120110, 1120111),
          'EURO': (1120112, 1120113)}
COMPETITIONS = {'UCL': (16102, 16101), 'WORLD_CUP': (16112, 16111),
                'EURO': (16122, 16121)}
CONTEXT_COMMANDS = frozenset((
    'CMD_GET_EVENT_MISSION_AI_MATCH_LIST', 'CMD_GET_EVENT_COMPE_INFO',
    'CMD_GET_EVENT_COMPE_TOURNAMENT_MATCH_LIST', 'CMD_GET_EVENT_SELF_RECORD',
    'CMD_GET_USEABLE_TEAM_LIST', 'CMD_TEAM_SELECT',
    'CMD_SET_MYCLUB_SPECIAL_DREAM_SQUAD_INFO', 'CMD_SET_EVENT_GAMEPLAN',
    'CMD_GET_VSCOM_OPPONENT', 'CMD_GET_MYCLUB_VSCOM_OPPONENT'))


class CupError(ValueError):
    pass


class SimulationUnavailable(CupError):
    """Keep a real completed match while automatic fixtures await their input."""


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def retire_interrupted_games(conn, session, *, instance=None):
    """Release kickoff records in the active editions using the caller's transaction."""
    tables, = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' "
                           "AND name IN ('cup_game_instances','cup_competitions','cup_result_receipts')").fetchone()
    if tables != 3:
        return
    rows = conn.execute(
        'SELECT g.game_id,g.document FROM cup_game_instances g '
        'JOIN cup_competitions c ON c.instance=g.instance '
        'LEFT JOIN cup_result_receipts r ON r.game_id=g.game_id '
        'WHERE r.game_id IS NULL AND (? IS NULL OR g.instance=?)',
        (instance, instance)).fetchall()
    for game_id, document in rows:
        game = json.loads(document)
        if game.get('status') == 'started' and (session is None or game.get('session') != session):
            game['status'] = 'abandoned'
            conn.execute('UPDATE cup_game_instances SET document=? WHERE game_id=?', (_json(game), game_id))


def fingerprint(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _positive(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise CupError('invalid_identity')
    return value


def _mode(value):
    if value not in MODES:
        raise CupError('unsupported_cup')
    return value


def _match_id(request):
    value = request.get('game_id')
    alternate = request.get('match_id')
    if value is not None and alternate is not None and value != alternate:
        raise CupError('conflicting_game_identity')
    return None if value is None and alternate is None else _positive(value if value is not None else alternate)


class CupService:
    def __init__(self, conn, catalogue, *, validate_plan, build_opponent,
                 simulate_fixture=None, next_game_id=None, normalize_plan=None,
                 simulate_group_penalties=None, default_plan_factory=None, validate_draft=None,
                 refresh_prepared_opponent=None, default_lineup_revision=None):
        self.conn, self.catalogue = conn, catalogue
        self.validate_plan = validate_plan
        self.validate_draft = validate_draft or validate_plan
        self.build_opponent = build_opponent
        self.refresh_prepared_opponent = refresh_prepared_opponent
        self.simulate_fixture = simulate_fixture
        self.simulate_group_penalties = simulate_group_penalties
        self.default_plan_factory = default_plan_factory
        self.default_lineup_revision = default_lineup_revision
        self.normalize_plan = normalize_plan or (lambda mode, team, plan: copy.deepcopy(plan))
        self.allocate_game_id = next_game_id or (lambda: time.time_ns()//1000)
        if conn.in_transaction:
            raise CupError('cup_initialization_during_transaction')
        with conn:
            for statement in (
                'CREATE TABLE IF NOT EXISTS cup_competitions('
                'mode TEXT PRIMARY KEY, instance TEXT UNIQUE NOT NULL, document TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_game_instances('
                'game_id INTEGER PRIMARY KEY, instance TEXT NOT NULL, mode TEXT NOT NULL,'
                'fixture TEXT NOT NULL, document TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_result_receipts('
                'game_id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_selection(id INTEGER PRIMARY KEY CHECK(id=1),mode TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_difficulty_preferences('
                'mode TEXT PRIMARY KEY,cpu_level TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_completed_competitions('
                'instance TEXT PRIMARY KEY, mode TEXT NOT NULL, document TEXT NOT NULL)',
                'CREATE TABLE IF NOT EXISTS cup_abandoned_competitions('
                'instance TEXT PRIMARY KEY, mode TEXT NOT NULL, document TEXT NOT NULL)',
            ):
                conn.execute(statement)

    @contextmanager
    def transaction(self):
        if self.conn.in_transaction:
            raise CupError('cup_request_during_transaction')
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def state(self, mode):
        row = self.conn.execute('SELECT document FROM cup_competitions WHERE mode=?', (_mode(mode),)).fetchone()
        if not row:
            return None
        state = json.loads(row[0])
        rules.resume_completed_stage(state)
        return state

    def _save(self, state):
        self.conn.execute('INSERT INTO cup_competitions(mode,instance,document) VALUES(?,?,?) '
                          'ON CONFLICT(mode) DO UPDATE SET instance=excluded.instance,document=excluded.document',
                          (state['mode'], state['_instance'], _json(state)))

    def saved_cpu_level(self, mode, state=None):
        if state is not None:
            return current_cpu_level(state)
        row = self.conn.execute('SELECT cpu_level FROM cup_difficulty_preferences WHERE mode=?',
                                (_mode(mode),)).fetchone()
        return row[0] if row and row[0] in CPU_LEVELS else DEFAULT_CPU_LEVEL

    def _select(self, mode):
        self.conn.execute('INSERT INTO cup_selection(id,mode) VALUES(1,?) '
                          'ON CONFLICT(id) DO UPDATE SET mode=excluded.mode', (_mode(mode),))

    def clear_context(self):
        with self.transaction():
            self.conn.execute('DELETE FROM cup_selection')

    def route(self, command, request):
        """Game ownership wins; a saved cup alone never owns another event."""
        gid = _match_id(request)
        event = request.get('event_id')
        competition = request.get('compe_unit_id')
        event_mode = next((m for m, ids in EVENTS.items() if type(event) is int and event in ids), None)
        competition_mode = next((m for m, ids in COMPETITIONS.items()
                                 if type(competition) is int and competition in ids), None)
        if event_mode and competition_mode and event_mode != competition_mode:
            raise CupError('conflicting_cup_identity')
        explicit = event_mode or competition_mode
        if gid is not None:
            row = self.conn.execute('SELECT mode FROM cup_game_instances WHERE game_id=?', (gid,)).fetchone()
            if row:
                if ((event is not None and event_mode != row[0])
                        or (competition is not None and competition_mode != row[0])):
                    raise CupError('wrong_cup_for_game')
                return row[0]
            if explicit:
                raise CupError('unknown_cup_game')
            return None
        if event is not None or competition is not None:
            if explicit and ((event is not None and not event_mode)
                             or (competition is not None and not competition_mode)):
                raise CupError('conflicting_cup_identity')
            return explicit
        if command not in CONTEXT_COMMANDS or request.get('match_category') not in (None, 'EVENT_COM'):
            return None
        row = self.conn.execute('SELECT mode FROM cup_selection WHERE id=1').fetchone()
        return row[0] if row else None

    def open(self, mode):
        _mode(mode)
        with self.transaction():
            self._select(mode)
        return self.state(mode)

    def restart_completed(self, mode, instance):
        return self.restart(mode, instance)

    def restart(self, mode, instance, *, allow_unfinished=False, retire_interrupted=False):
        """Archive the exact edition selected for a new tournament.

        A retry after selecting a new team must not clear the new edition.
        Match identities and result receipts remain available for isolation.
        """
        mode = _mode(mode)
        if (not isinstance(instance, str) or len(instance) != 32
                or any(c not in '0123456789abcdef' for c in instance)):
            raise CupError('invalid_completed_cup_identity')
        with self.transaction():
            saved = self.state(mode)
            archived = self.conn.execute(
                'SELECT 1 FROM cup_completed_competitions WHERE instance=? AND mode=? '
                'UNION ALL SELECT 1 FROM cup_abandoned_competitions WHERE instance=? AND mode=?',
                (instance, mode, instance, mode)).fetchone()
            if archived:
                return copy.deepcopy(saved)
            if not saved:
                raise CupError('cup_not_entered')
            if saved['_instance'] != instance:
                raise CupError('cup_competition_changed')
            if retire_interrupted:
                retire_interrupted_games(self.conn, session=None, instance=instance)
            self._archive(saved, allow_unfinished=allow_unfinished)
            return None

    def _archive(self, saved, *, allow_unfinished=False):
        finished = rules.can_restart(saved)
        if not finished and not allow_unfinished:
            raise CupError('cup_competition_not_complete')
        mode, instance = saved['mode'], saved['_instance']
        if self.has_started_game(mode, instance):
            raise CupError('match_running')
        # Older saves kept the player's choice in the edition document.
        if (saved.get('cpu_level_explicit') or saved.get('cpu_level_pending')) and saved.get('cpu_level') in CPU_LEVELS:
            self.conn.execute('INSERT OR IGNORE INTO cup_difficulty_preferences(mode,cpu_level) VALUES(?,?)',
                              (mode, saved['cpu_level']))
        archive = 'cup_completed_competitions' if finished else 'cup_abandoned_competitions'
        self.conn.execute(f'INSERT INTO {archive}(instance,mode,document) VALUES(?,?,?)',
                          (instance, mode, _json(saved)))
        self.conn.execute('DELETE FROM cup_competitions WHERE mode=? AND instance=?', (mode, instance))
        self.conn.execute('DELETE FROM cup_selection WHERE mode=?', (mode,))

    def _default_plan(self, state):
        if self.default_plan_factory is None:
            return
        import cup_defaults
        existing = state.get('user_plan')
        bundle = cup_defaults.checked_bundle(state, state['mode'], state['user_team_id'])
        if bundle is not None:
            source = bundle.get('source', {})
            if (self.default_lineup_revision is None
                    or source.get('lineup_revision') == self.default_lineup_revision
                    or source.get('source_kind') == 'project_authored_argentina_2022'
                    or bundle.get('default_plan') != existing
                    or not existing
                    or self.has_started_game(state['mode'], state['_instance'])):
                return
            # On entry, replace only an exact old default. A hand-edited or
            # already-started lineup retains its original snapshot and refs.
            existing = None
        frozen = self.default_plan_factory(state['mode'], state['user_team_id'], copy.deepcopy(state))
        if (not isinstance(frozen, dict) or not isinstance(frozen.get('default_loan_squad'), dict)
                or not isinstance(frozen.get('user_plan'), dict)):
            raise CupError('cup_default_squad_not_ready')
        state['default_loan_squad'] = copy.deepcopy(frozen['default_loan_squad'])
        cup_defaults.checked_bundle(state, state['mode'], state['user_team_id'])
        # Make this instance visible to read-only runtime resolvers inside the
        # same transaction. Any normalization/validation failure rolls it back.
        self._save(state)
        plan = existing or frozen['user_plan']
        normalized = self.normalize_plan(state['mode'], state['user_team_id'], copy.deepcopy(plan))
        validate = self.validate_draft if existing else self.validate_plan
        validate(state['mode'], state['user_team_id'], copy.deepcopy(normalized))
        state['user_plan'] = copy.deepcopy(normalized)
        self._save(state)

    def refresh_default_plan(self, mode):
        if self.default_plan_factory is None:
            return self.state(mode)
        with self.transaction():
            state = self.state(mode)
            if state is not None and not rules.can_restart(state):
                self._default_plan(state)
            return state

    def enter(self, mode, team_id, *, replace_team_id=None, seed=0, field_replacements=None,
              expected_selection_revision=None, restart_instance=None):
        mode, team_id = _mode(mode), _positive(team_id)
        import cup_field
        import cup_selection
        if replace_team_id is not None:
            replace_team_id = _positive(replace_team_id)
        registry = {int(key): value for key, value in self.catalogue['registry'].items()}
        with self.transaction():
            saved = self.state(mode)
            restarting = restart_instance is not None and saved is not None and saved['_instance'] == restart_instance
            if restarting:
                self._archive(saved)
                saved = None
            elif restart_instance is not None and (
                    not saved or (saved.get('entry_selection') or {}).get('previous_instance') != restart_instance):
                raise CupError('cup_competition_changed')
            if saved:
                if saved['user_team_id'] != team_id:
                    raise CupError('explicit_restart_required_to_change_entered_cup')
                receipt = saved.get('entry_selection') or {}
                if replace_team_id is not None and replace_team_id != receipt.get('replace_team_id', team_id):
                    raise CupError('entered_cup_field_is_frozen')
                cup_selection.check_revision(receipt.get('selection_revision'), expected_selection_revision)
                if field_replacements:
                    configured = cup_field.resolve(self.catalogue, mode, field_replacements)
                    if saved.get('explicit_field_replacements') != configured.get('explicit_field_replacements'):
                        raise CupError('entered_cup_field_is_frozen')
                self._default_plan(saved)
                self._select(mode)
                return copy.deepcopy(saved)
            choice = cup_selection.options(self, mode, team_id, field_replacements)
            cup_selection.check_revision(choice['selection_revision'], expected_selection_revision)
            edition = cup_field.resolve(self.catalogue, mode, field_replacements)
            teams = copy.deepcopy(edition['teams'])
            for index, row in enumerate(teams):
                row.setdefault('official_slot', index+1)
            ids = [row['id'] for row in teams]
            definition = copy.deepcopy(edition['definition'])
            replacement = None
            if team_id not in ids:
                if replace_team_id is None:
                    raise CupError('replacement_seat_required')
                replacement = _positive(replace_team_id)
                updated = eligibility.replace_team(mode, ids, replacement, team_id, registry=registry)
            else:
                if replace_team_id is not None and replace_team_id != team_id:
                    raise CupError('entered_team_already_has_a_place')
            eligibility.validate_participants(mode, ids, registry=registry)
            state = rules.create(definition, teams, replacement or team_id, seed=seed)
            if replacement is not None:
                slot = next(row['official_slot'] for row in teams if row['id'] == replacement)
                rules.replace_team(state, replacement,
                                   {**copy.deepcopy(registry[team_id]), 'id': team_id, 'official_slot': slot},
                                   eligible_team_ids=[team_id])
                if set(map(int, state['teams'])) != set(updated):
                    raise CupError('replacement_slot_mismatch')
            available = getattr(self, 'available_team_ids', None)
            if available is not None and any(int(tid) not in available for tid in state['teams']):
                raise CupError('cup_team_match_data_not_ready')
            state.update(_instance=uuid.uuid4().hex, user_plan=None, cpu_level=self.saved_cpu_level(mode))
            state['entry_selection'] = dict(team_id=team_id, replace_team_id=replacement or team_id,
                                           replace_slot=state['teams'][str(team_id)]['official_slot'],
                                           selection_revision=choice['selection_revision'])
            if restarting:
                state['entry_selection']['previous_instance'] = restart_instance
            state['explicit_field_replacements'] = copy.deepcopy(edition.get('explicit_field_replacements', []))
            self._default_plan(state)
            self._save(state)
            self._select(mode)
            return copy.deepcopy(state)

    def reset_to_default_plan(self, mode):
        """x37f (iOS): drop a saved lineup that breaks the cup affiliation rule and restore
        the selected team's own frozen squad. Never touches a cup whose match already started."""
        import cup_defaults
        with self.transaction():
            state = self.state(mode)
            if not state or rules.can_restart(state) or self.has_started_game(mode, state['_instance']):
                return False
            bundle = cup_defaults.checked_bundle(state, mode, state['user_team_id'])
            if bundle is None:
                state.pop('user_plan', None)
                self._save(state)
                self._default_plan(state)
                return True
            plan = cup_defaults.default_plan(bundle)
            normalized = self.normalize_plan(mode, state['user_team_id'], copy.deepcopy(plan))
            self.validate_plan(mode, state['user_team_id'], copy.deepcopy(normalized))
            state['user_plan'] = copy.deepcopy(normalized)
            self._save(state)
            return True

    def save_plan(self, mode, plan, *, draft=False):
        with self.transaction():
            state = self.state(mode)
            if not state:
                raise CupError('cup_not_entered')
            normalized = self.normalize_plan(mode, state['user_team_id'], copy.deepcopy(plan))
            if self.has_started_game(mode, state['_instance']):
                # The native Back button resubmits the plan even if the user
                # only opened it. An exact repeat does not alter frozen inputs.
                if draft and normalized == state.get('user_plan'):
                    return copy.deepcopy(normalized)
                raise CupError('started_cup_plan_is_frozen')
            validate = self.validate_draft if draft else self.validate_plan
            validate(mode, state['user_team_id'], copy.deepcopy(normalized))
            state['user_plan'] = copy.deepcopy(normalized)
            self._save(state)
            return copy.deepcopy(normalized)

    def _freeze_euro_companion(self, state, match):
        if not match or state['mode'] != 'EURO' or match['stage'] != 'group' or match['round'] != 3:
            return match
        frozen = state.setdefault('_frozen_ai_results', {})
        for other in state['matches']:
            if (other['stage'] != 'group' or other['group'] != match['group'] or other['round'] != 3
                    or other['id'] == match['id'] or other['result'] is not None
                    or state['user_team_id'] in (other['home_team_id'], other['away_team_id'])
                    or other['id'] in frozen):
                continue
            if self.simulate_fixture is None:
                raise SimulationUnavailable('missing_other_match_simulation')
            score = self.simulate_fixture(copy.deepcopy(state), rules.match_context(state, other['id']))
            if (not isinstance(score, dict) or score.get('extra_time') is not None
                    or score.get('penalties') is not None):
                raise CupError('invalid_frozen_group_regulation_score')
            for name in ('home_goals', 'away_goals'):
                if type(score.get(name)) is not int or not 0 <= score[name] <= 100:
                    raise CupError('invalid_frozen_group_regulation_score')
            costs = score.get('discipline', [0, 0])
            if (not isinstance(costs, (list, tuple)) or len(costs) != 2
                    or any(type(value) is not int or not 0 <= value <= 100 for value in costs)):
                raise CupError('invalid_frozen_group_discipline')
            frozen[other['id']] = dict(home_goals=score['home_goals'],away_goals=score['away_goals'],
                                       discipline=list(costs))
            if 'player_events' in score:
                frozen[other['id']]['player_events'] = score['player_events']
        return rules.match_context(state, match['id'])

    def _advance_ai(self, state):
        for _ in range(300):
            if rules.qualified_for_knockout(state) is False:
                return None
            user_match = rules.next_match(state, state['user_team_id'])
            if user_match:
                return user_match
            other = rules.next_match(state)
            if not other:
                return None
            frozen = state.get('_frozen_ai_results', {})
            if other['id'] in frozen:
                score = copy.deepcopy(frozen[other['id']])
            else:
                if self.simulate_fixture is None:
                    raise CupError('missing_other_match_simulation')
                score = self.simulate_fixture(copy.deepcopy(state), copy.deepcopy(other))
            if (other.get('direct_group_penalties') is True and score['home_goals'] == score['away_goals']
                    and score.get('penalties') is None):
                # Only a non-user fixture reaches this branch. Preserve its
                # existing regulation score when a shoot-out becomes required.
                if self.simulate_group_penalties is None:
                    raise SimulationUnavailable('missing_euro_ai_group_penalties')
                context = dict(copy.deepcopy(other), mode=state['mode'])
                score['penalties'] = self.simulate_group_penalties(
                    copy.deepcopy(state), context, copy.deepcopy(score))
                state.setdefault('_frozen_ai_results', {})[other['id']] = copy.deepcopy(score)
            rules.submit_result(state, other['id'], score['home_goals'], score['away_goals'],
                                extra_time=score.get('extra_time'), penalties=score.get('penalties'),
                                discipline=score.get('discipline', (0, 0)),
                                receipt='ai:'+state['_instance']+':'+other['id'])
            if 'player_events' in score:
                rules._find(state, other['id'])['player_events'] = {'simulated': score['player_events']}
        raise CupError('cup_simulation_did_not_converge')

    def upcoming(self, mode):
        with self.transaction():
            state = self.state(mode)
            if not state:
                raise CupError('cup_not_entered')
            if rules.can_restart(state):
                return None
            match = self._freeze_euro_companion(state, self._advance_ai(state))
            state.pop('automatic_results_pending', None)
            self._save(state)
            return copy.deepcopy(match)

    def game(self, game_id):
        row = self.conn.execute('SELECT document FROM cup_game_instances WHERE game_id=?',
                                (_positive(game_id),)).fetchone()
        return json.loads(row[0]) if row else None

    def history_games(self, mode, instance):
        return [json.loads(row[0]) for row in self.conn.execute(
            'SELECT document FROM cup_game_instances WHERE mode=? AND instance=? ORDER BY game_id DESC',
            (_mode(mode), instance))]

    def has_started_game(self, mode, instance):
        rows = self.conn.execute('SELECT document FROM cup_game_instances WHERE mode=? AND instance=?',
                                 (_mode(mode), instance))
        return any(json.loads(document)['status'] == 'started' for document, in rows)

    def result_receipt(self, game_id):
        row = self.conn.execute('SELECT response FROM cup_result_receipts WHERE game_id=?',
                                (_positive(game_id),)).fetchone()
        return json.loads(row[0]) if row else {}

    def _save_game(self, game):
        self.conn.execute('INSERT INTO cup_game_instances(game_id,instance,mode,fixture,document) '
                          'VALUES(?,?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET document=excluded.document',
                          (game['game_id'], game['instance'], game['mode'], game['fixture'], _json(game)))

    def set_cpu_level(self, mode, cpu_level, *, instance=None, activity_event=None):
        if cpu_level not in CPU_LEVELS:
            raise CupError('invalid_cup_difficulty')
        with self.transaction():
            state = self.state(mode)
            if state is None:
                raise CupError('cup_not_entered')
            if activity_event is not None:
                # Both stage menus belong to the same edition. Native can
                # still display the first-stage page after it resolves the draw.
                if (activity_event not in EVENTS[mode]
                        or self.route('CMD_GET_EVENT_COMPE_INFO', {}) != mode):
                    raise CupError('cup_competition_changed')
                if instance is None:
                    instance = state['_instance']
            if state['_instance'] != instance:
                raise CupError('cup_competition_changed')
            if rules.can_restart(state):
                raise CupError('no_remaining_user_fixture')
            for game in self.history_games(mode, instance):
                if game['status'] == 'prepared':
                    game['cpu_level'] = game['opponent']['cpu_level'] = cpu_level
                    self._save_game(game)
            # Store the choice alongside the active edition in the same transaction.
            state.update(cpu_level=cpu_level, cpu_level_explicit=True)
            state.pop('cpu_level_pending', None)
            self.conn.execute('INSERT INTO cup_difficulty_preferences(mode,cpu_level) VALUES(?,?) '
                              'ON CONFLICT(mode) DO UPDATE SET cpu_level=excluded.cpu_level', (mode, cpu_level))
            self._save(state)
            return state

    def prepare(self, mode, *, make_reply=None):
        with self.transaction():
            state = self.state(mode)
            if not state:
                raise CupError('cup_not_entered')
            if rules.elimination_fixture(state):
                raise CupError('cup_team_eliminated')
            if rules.can_restart(state):
                raise CupError('no_remaining_user_fixture')
            self.validate_plan(mode, state['user_team_id'], copy.deepcopy(state.get('user_plan')))
            upcoming = self._advance_ai(state)
            state.pop('automatic_results_pending', None)
            if upcoming:
                game = self._prepare_fixture(state, upcoming)
                self._save(state)
                return make_reply(copy.deepcopy(game)) if make_reply else game
            # A later attempt can finish previously unavailable automatic
            # fixtures. Commit their standings before reporting a terminal run.
            self._save(state)
        if rules.elimination_fixture(state):
            raise CupError('cup_team_eliminated')
        raise CupError('no_remaining_user_fixture')

    def _prepare_fixture(self, state, upcoming):
        mode = state['mode']
        cpu_level = current_cpu_level(state)
        row = self.conn.execute('SELECT document FROM cup_game_instances '
                                'WHERE instance=? AND fixture=? ORDER BY game_id DESC LIMIT 1',
                                (state['_instance'], upcoming['id'])).fetchone()
        previous = json.loads(row[0]) if row else None
        if previous and previous['status'] == 'started':
            return previous
        if previous and previous['status'] == 'prepared':
            opponent = previous['opponent']
            if self.refresh_prepared_opponent is not None:
                opponent = self.refresh_prepared_opponent(mode, previous['opponent_team_id'], opponent)
            if previous['cpu_level'] != cpu_level or opponent is not previous['opponent']:
                opponent['cpu_level'] = cpu_level
                previous.update(cpu_level=cpu_level, opponent=opponent)
                self._save_game(previous)
            return previous
        upcoming = self._freeze_euro_companion(state, upcoming)
        side = 'HOME' if upcoming['home_team_id'] == state['user_team_id'] else 'AWAY'
        opponent = upcoming['away_team_id'] if side == 'HOME' else upcoming['home_team_id']
        if (previous and previous['status'] == 'abandoned'
                and previous['user_side'] == side and previous['opponent_team_id'] == opponent):
            # A lost process needs a new game ID. It is still the same fixture
            # and retains its prepared formation, coach and player selection.
            payload = previous['opponent']
        else:
            payload = self.build_opponent(mode, opponent, copy.deepcopy(upcoming), cpu_level)
        if (not isinstance(payload, dict) or not isinstance(payload.get('player_list'), list)
                or not 11 <= len(payload['player_list']) <= 40
                or not isinstance(payload.get('squad_data'), dict)):
            raise CupError('incomplete_official_opponent_binding')
        payload = dict(payload, cpu_level=cpu_level)
        game = dict(game_id=_positive(self.allocate_game_id()), instance=state['_instance'],
                    mode=mode, fixture=upcoming['id'], user_side=side, opponent_team_id=opponent,
                    status='prepared', opponent=copy.deepcopy(payload), cpu_level=cpu_level,
                    match_context=rules.match_context(state, upcoming['id']))
        game['native_event_id'] = EVENTS[mode][0 if upcoming['stage'] in ('group', 'league') else 1]
        self._save_game(game)
        return game

    def resume_interrupted(self, mode, session):
        """Allow a fixture to be replayed after the process that started it exits."""
        with self.transaction():
            state = self.state(mode)
            if state and session is not None:
                retire_interrupted_games(self.conn, session, instance=state['_instance'])

    def start(self, game_id, *, request_refs=None, make_reply, session=None):
        with self.transaction():
            game = self.game(game_id)
            if not game or game['status'] not in ('prepared', 'started'):
                raise CupError('cup_game_not_prepared')
            state = self.state(game['mode'])
            if not state or state['_instance'] != game['instance']:
                raise CupError('old_cup_instance')
            if rules.can_restart(state):
                raise CupError('no_remaining_user_fixture')
            plan = state.get('user_plan')
            entries = self.validate_plan(game['mode'], state['user_team_id'], copy.deepcopy(plan))
            refs = [entry['gameplayer_id'] for entry in entries]
            if request_refs is not None:
                supplied = [row.get('gameplayer_id') if isinstance(row, dict) else None for row in request_refs]
                if supplied != refs:
                    raise CupError('request_does_not_match_cup_plan')
            digest = fingerprint(dict(plan=plan, entries=entries))
            if game['status'] == 'started':
                if digest != game.get('roster_hash'):
                    raise CupError('started_cup_roster_changed')
                return copy.deepcopy(game['start_reply'])
            # Construct first. A schema/rendering failure must not leave a
            # started game or a receipt claiming that it reached the engine.
            game['cpu_level'] = game['opponent']['cpu_level'] = current_cpu_level(state)
            reply = make_reply(copy.deepcopy(game), copy.deepcopy(plan), copy.deepcopy(entries))
            if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
                raise CupError('invalid_start_reply')
            game.update(status='started', roster_hash=digest, start_reply=copy.deepcopy(reply))
            if session is not None:
                game['session'] = session
            self._save_game(game)
            self._save(state)
            return reply

    def finish(self, game_id, score, *, make_reply, capture_events=None, native_history=None):
        pending_error = None
        with self.transaction():
            game = self.game(game_id)
            if not game:
                raise CupError('unknown_cup_game')
            digest = fingerprint(dict(game_id=game_id, instance=game['instance'], fixture=game['fixture'],
                                      mode=game['mode'], score=score))
            previous = self.conn.execute('SELECT fingerprint,response FROM cup_result_receipts '
                                         'WHERE game_id=?', (game_id,)).fetchone()
            if previous:
                if previous[0] != digest:
                    raise CupError('conflicting_cup_result_retry')
                if capture_events:
                    state = self.state(game['mode'])
                    if state and state['_instance'] == game['instance'] and self._record_events(state, game, capture_events):
                        self._save(state)
                return json.loads(previous[1])
            if game['status'] not in ('started', 'recorded'):
                raise CupError('cup_result_before_start')
            state = self.state(game['mode'])
            if not state or state['_instance'] != game['instance']:
                raise CupError('old_cup_instance')
            if game['status'] == 'recorded':
                if game.get('result_fingerprint') != digest:
                    raise CupError('conflicting_cup_result_retry')
                result = rules._find(state, game['fixture'])['result']
                if not result:
                    raise CupError('missing_recorded_cup_result')
            else:
                result = rules.submit_result(state, game['fixture'], score['home_goals'], score['away_goals'],
                    extra_time=score.get('extra_time'), penalties=score.get('penalties'),
                    discipline=score.get('discipline', (0, 0)), receipt='game:'+str(game_id))
                game.update(status='recorded', result_fingerprint=digest)
                if native_history is not None:
                    game['native_history'] = dict(copy.deepcopy(native_history), played_at=int(time.time()))
            try:
                if capture_events:
                    self._record_events(state, game, capture_events)
                progressed = copy.deepcopy(state)
                try:
                    self._advance_ai(progressed)
                    progressed.pop('automatic_results_pending', None)
                except SimulationUnavailable as error:
                    progressed['automatic_results_pending'] = str(error)
                settlement = rules.claim_champion(progressed) if progressed['phase'] == 'complete' else None
                reply = make_reply(copy.deepcopy(game), copy.deepcopy(progressed), copy.deepcopy(result), settlement)
                if not isinstance(reply, dict) or reply.get('result') != 'NOERR':
                    raise CupError('invalid_result_reply')
                encoded = _json(reply)
            except Exception as error:
                # Store the actual score even when optional simulation or the
                # native presentation fails. An exact retry completes the reply.
                pending_error = error
                self._save(state)
                self._save_game(game)
            else:
                game['status'] = 'settled'
                self._save_game(game)
                self._save(progressed)
                self.conn.execute('INSERT INTO cup_result_receipts(game_id,fingerprint,response) VALUES(?,?,?)',
                                  (game_id, digest, encoded))
        if pending_error is not None:
            raise pending_error
        return reply

    @staticmethod
    def _record_events(state, game, capture_events):
        match = rules._find(state, game['fixture'])
        previous = match.get('player_events', {})
        if 'own' in previous and 'opponent' in previous:
            return False
        incoming = capture_events(game, match['result'])
        updated = dict(incoming, **previous)
        if updated == previous:
            return False
        match['player_events'] = updated
        return True
