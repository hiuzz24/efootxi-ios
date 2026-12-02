"""O20 read-only Chaquopy search bridge; existing business executor only.

Returns card ID membership, never player payloads or a replacement account
snapshot. Native view predicates keep their actual copy keys and other filters.
No route, database migration, saved search term, or independent executor.
"""
from __future__ import annotations

import json

import live_data
import player_catalog
import player_name_search

MAX_JSON_BYTES = 4096


class SearchError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _ids(values):
    result = set()
    for value in values:
        text = str(value)
        if not text.isascii() or not text.isdecimal() or not 0 < int(text) < 1 << 63:
            raise SearchError('unavailable')
        result.add(str(int(text)))
    return result


def candidate_ids(conn, scope):
    import pending_cards
    if scope == 'owned':
        # Account-local current inventory, including both active and reserve
        # locations. A native view intersects these IDs with its own rows, so
        # this cannot move reserve cards or add players to a squad. Do not read
        # or clone thousands of 147-parameter JSON player objects per keystroke.
        owned = _ids(row[0] for row in conn.execute('SELECT DISTINCT id FROM gameplayers'))
        return owned - pending_cards.UNREVIEWED_LEGACY_CARDS
    if scope != 'gp':
        raise SearchError('invalid')
    # Same sources as GateLogic._scout_library: the registered definitions,
    # reviewed catalog cards (not staging), and validated live cards. Native
    # Player.bin contains 46k records; having a name must never make one signable.
    registered = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone()
    ids = _ids(row[0] for row in conn.execute('SELECT card_id FROM managed_cards')) if registered else set()
    try:
        catalog = player_catalog.load_data()
    except (OSError, ValueError, KeyError):
        catalog = {}
    ids.update(_ids(key for key, row in (catalog.get('cards') or {}).items()
                    if isinstance(row, dict) and isinstance(row.get('payload'), dict)))
    ids.update(_ids(live_data.cards()))
    try:
        ids.update(_ids(pending_cards.library(conn)))
    except (OSError, ValueError, KeyError):
        pass
    try:
        import selected_weekly
        data = selected_weekly.load_data()
        if data:
            ids.update(_ids(data.get('cards', {})))
    except (OSError, ValueError, KeyError):
        pass
    return ids - pending_cards.ids(conn)


def handle(conn, request, *, index=None):
    if (not isinstance(request, dict) or set(request) != {'scope', 'query'}
            or request.get('scope') not in ('owned', 'gp')):
        raise SearchError('invalid')
    query = request['query']
    try:
        terms = player_name_search.query_terms(query)
    except ValueError as error:
        raise SearchError('invalid') from error
    if terms is None:
        return dict(scope=request['scope'], matched_ids=None, data_revision=None)
    try:
        index = player_name_search.load_index() if index is None else index
        allowed = candidate_ids(conn, request['scope'])
        matched = player_name_search.matching_ids(
            query, candidate_ids=allowed, index=index, include_diy=True)
    except SearchError:
        raise
    except Exception as error:
        raise SearchError('unavailable') from error
    return dict(scope=request['scope'], matched_ids=sorted(matched, key=int),
                data_revision=index.revision)


def _binding(logic):
    row = logic.conn.execute('SELECT value FROM meta WHERE key=?', ('user_id',)).fetchone()
    return logic.conn, row[0] if row else ''


def _validate_request(request):
    if (not isinstance(request, dict)
            or set(request) != {'scope','query','view_id','request_seq'}
            or request.get('scope') not in ('owned','gp')):
        raise SearchError('invalid')
    for key in ('view_id','request_seq'):
        if type(request[key]) is not int or not 0 < request[key] < 1 << 63:
            raise SearchError('invalid')
    try:
        player_name_search.query_terms(request['query'])
    except ValueError as error:
        raise SearchError('invalid') from error


def _same_binding(state, binding):
    return state['conn'] is binding[0] and state['account'] == binding[1]


def _clear_session(logic):
    logic._player_name_search_cursor = None
    logic._player_name_search_pending = None
    logic._player_name_gp_query = None


def _session(logic, request):
    """Reserve a query token, without changing the last committed GP query.

    A failed newer lookup must also invalidate an older pending reply. The
    active filter only changes when Java confirms that this exact result is
    still current; changing text or leaving a view can discard its reply.
    """
    _validate_request(request)
    binding = _binding(logic)
    previous = getattr(logic, '_player_name_search_cursor', None)
    if previous and not _same_binding(previous, binding):
        _clear_session(logic)
        previous = None
    token = request['view_id'], request['request_seq']
    if previous:
        old = previous['view_id'], previous['request_seq']
        if token <= old:
            raise SearchError('stale')
        if token[0] == old[0] and previous['scope'] != request['scope']:
            raise SearchError('invalid')
    current = dict(conn=binding[0],account=binding[1],scope=request['scope'],
                   view_id=token[0],request_seq=token[1])
    logic._player_name_search_cursor = current
    logic._player_name_search_pending = None
    return current


def apply_gp_query(logic, request, players):
    """Only GateLogic._scout_list may call this, before its sort/pagination.

    No guessed request field: the actual native GP request is unchanged. The
    local UI bridge has already committed its view query on the same business
    executor. Other response collections and global account snapshots never
    call this function.
    """
    state = getattr(logic, '_player_name_gp_query', None)
    if state is None:
        return players
    binding = _binding(logic)
    if not _same_binding(state, binding):
        _clear_session(logic)
        return players
    # Re-evaluate against this response's actual candidates and current name
    # resource; a purchase/release/catalog update cannot retain a stale roster.
    return player_name_search.filter_players(players, state['query'])


def gp_page_start(logic, request):
    """A newly committed query begins at page zero, regardless of old UI offset."""
    state = getattr(logic, '_player_name_gp_query', None)
    if state and _same_binding(state, _binding(logic)) and state.get('first_page'):
        return 0
    return max(0, int(request.get('start_index') or 0))


def gp_page_delivered(logic):
    state = getattr(logic, '_player_name_gp_query', None)
    if state and _same_binding(state, _binding(logic)):
        state['first_page'] = False


def _read_call(request_json):
    if not isinstance(request_json, str) or len(request_json.encode('utf8')) > MAX_JSON_BYTES:
        raise SearchError('invalid')
    try:
        request = json.loads(request_json)
    except ValueError as error:
        raise SearchError('invalid') from error
    import embedded_gateway
    logic = getattr(embedded_gateway, '_logic', None)
    if logic is None:
        raise SearchError('unavailable')
    return logic, request


def _error_reply(error):
    return json.dumps(dict(ok=False, code=error.code if isinstance(error, SearchError)
                           else 'unavailable'))


def dispatch(request_json='{}'):
    """Compute/stage on EmbeddedGateway.business; do not publish the GP filter.

    Java rechecks its current view/query token after this returns, then calls
    commit with the same JSON before accepting IDs and publishing a revision.
    """
    try:
        logic, request = _read_call(request_json)
        current = _session(logic, request)
        result = handle(logic.conn, {'scope':request['scope'],'query':request['query']})
        logic._player_name_search_pending = dict(current, query=request['query'],
                                                active=result['matched_ids'] is not None)
        result.update(view_id=current['view_id'],request_seq=current['request_seq'])
        return json.dumps(dict(ok=True, data=result), ensure_ascii=False)
    except Exception as error:
        return _error_reply(error)


def commit(request_json='{}'):
    """Activate exactly one still-current staged result; no roster/index reads.

    Called on the same business FIFO while Java holds its small view-state
    lock. An obsolete reply, cancelled query or old leave callback cannot alter
    the backend query. Successful owned/blank commits clear the GP filter.
    """
    try:
        logic, request = _read_call(request_json)
        _validate_request(request)
        binding = _binding(logic)
        current = getattr(logic, '_player_name_search_cursor', None)
        pending = getattr(logic, '_player_name_search_pending', None)
        if ((current and not _same_binding(current, binding))
                or (pending and not _same_binding(pending, binding))):
            _clear_session(logic)
            raise SearchError('stale')
        fields = ('scope', 'view_id', 'request_seq')
        if (not current or not pending
                or any(current[key] != request[key] or pending[key] != request[key]
                       for key in fields)
                or pending['query'] != request['query']):
            raise SearchError('stale')
        if pending['scope'] == 'gp' and pending['active']:
            pending['first_page'] = True
            logic._player_name_gp_query = pending
        else:
            logic._player_name_gp_query = None
        logic._player_name_search_pending = None
        return json.dumps(dict(ok=True, data=dict(scope=pending['scope'],
            view_id=pending['view_id'],request_seq=pending['request_seq'],committed=True)))
    except Exception as error:
        return _error_reply(error)
