"""Persist the completed-season snapshot at the My League info boundary.

That snapshot and its first-access flag replay exactly for the same request.
The final Gate reply still overlays current global balances normally.

The native close callback only clears a local busy byte. This receipt records
reply generation, not popup display or a client acknowledgement. A process exit
after delivery but before native queuing can therefore miss the one-time popup.
"""
from __future__ import annotations

import copy
import hashlib
import json

FIELD = 'end_info_delivery_v1'


def _identity(state):
    values = [state.get(k) for k in ('season', 'team_id', 'competition_id')]
    return values if all(type(x) is int and x > 0 for x in values) else None


def _request(req):
    if req.get('msgid', 'CMD_GET_SEASON_INFO') != 'CMD_GET_SEASON_INFO':
        return None
    try:
        rqid = req.get('rqid')
        if not ((type(rqid) is int and 0 <= rqid < 1 << 64)
                or (isinstance(rqid, str) and 0 < len(rqid.encode('utf8')) <= 128)):
            return None
        owner = [req.get('user_id', 0), req.get('session_id')]
        if any(value is not None and not (type(value) is int and 0 <= value < 1 << 64 or
               isinstance(value, str) and len(value.encode('utf8')) <= 512) for value in owner):
            return None
        data = json.dumps([rqid]+owner, ensure_ascii=False, separators=(',', ':'))
        return hashlib.sha256(data.encode('utf8')).hexdigest()
    except UnicodeError:
        return None


def replay(state, req):
    """Return the exact first reply only for its same season/request identity."""
    if not state or state.get('completed') is not True:
        return None
    record = state.get(FIELD)
    if not isinstance(record, dict):
        return None
    identity, key = _identity(state), _request(req)
    if (not identity or not key or record.get('schema') != 1
            or record.get('identity') != identity or record.get('request') != key):
        return None
    reply = record.get('reply')
    if (not isinstance(reply, dict) or reply.get('is_end_season_first_access') != 'YES'
            or reply.get('is_end_season') != 'YES' or reply.get('result') != 'NOERR'
            or reply.get('team_id') != identity[1]
            or reply.get('compe_unit_id') != identity[2]
            or type(reply.get('rqid')) is not type(req.get('rqid'))
            or reply.get('rqid') != req.get('rqid')):
        return None
    return copy.deepcopy(reply)


def remember(state, req, reply):
    """Mark a generated reply within the caller's season-state transaction.

    Return whether the state changed. Invalid/missing request IDs never claim a
    receipt. Existing malformed receipts fail closed instead of reissuing YES.
    """
    reply['is_end_season_first_access'] = 'NO'
    identity, key = _identity(state), _request(req)
    if (state.get('completed') is not True or FIELD in state or not identity or not key
            or reply.get('result') != 'NOERR' or reply.get('is_end_season') != 'YES'
            or reply.get('team_id') != identity[1] or reply.get('compe_unit_id') != identity[2]
            or type(reply.get('rqid')) is not type(req.get('rqid'))
            or reply.get('rqid') != req.get('rqid')):
        return False
    candidate = copy.deepcopy(reply)
    candidate['is_end_season_first_access'] = 'YES'
    # Bound the one stored snapshot, rather than growing a request history.
    if len(json.dumps(candidate, ensure_ascii=False).encode('utf8')) > 2*1024*1024:
        return False
    state[FIELD] = dict(schema=1, identity=identity, request=key, reply=candidate)
    reply['is_end_season_first_access'] = 'YES'
    return True
