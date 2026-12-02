"""Experimental Master League (ML_EVENT) probe.

There is no verified request/response capture for CMD_GET_ML_EVENT_INFO yet.
This module therefore exposes only a *probe* shape and is enabled by the
EFOOTXI_ML_EVENT_PROBE environment variable.  It never writes saves and never
invents episodes, teams or rewards.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import club_store as store

COMMAND = 'CMD_GET_ML_EVENT_INFO'
EVENT_ID = 100004
# filesDir/embedded-gateway/work/tools -> filesDir
PROBE_FLAG = Path(__file__).resolve().parents[3] / 'Download' / 'ml-event-probe.flag'
_LIST_FIELDS = (
    'ml_event_episode_list', 'ml_event_player_list', 'ml_event_match_bonus',
    'ml_event_match_result_list', 'ml_event_player_update_info',
    'ml_event_reward_info',
)


def enabled() -> bool:
    return (os.environ.get('EFOOTXI_ML_EVENT_PROBE') == '1'
            or PROBE_FLAG.is_file())


def mainmenu_info(resp: dict) -> dict:
    """Return the main-menu object with a probe-only entry flag."""
    out = copy.deepcopy(resp)
    if not enabled():
        return out
    info = out.get('ml_event_info')
    if not isinstance(info, dict):
        # The verified creative-menu capture carries null while the event is
        # closed. The client only renders the entry from a real object.
        info = {
            'event_id': EVENT_ID,
            'event_end_time': 2147483647,
            'event_panel_close_time': 2147483647,
            'banner_file_name': '',
            'use_ranking': 'YES',
            'is_entry': 'YES',
        }
        out['ml_event_info'] = info
    else:
        # The client uses is_entry to render the Master League entry.  This is
        # only a probe; the real event state still has to answer the command.
        info['is_entry'] = 'YES'
        info['use_ranking'] = 'YES'
    return out


def info(conn, resp: dict, req: dict) -> dict:
    """Minimal, non-invented response for the first client probe.

    Lists stay empty.  The requested event id is logged so the next iteration
    can use the real client request instead of guesses.
    """
    out = copy.deepcopy(resp or {})
    meta = out.get('ml_event_info')
    if not isinstance(meta, dict):
        meta = {
            'event_id': EVENT_ID,
            'event_end_time': 2147483647,
            'event_panel_close_time': 2147483647,
            'banner_file_name': '',
            'use_ranking': 'YES',
            'is_entry': 'YES',
        }
    else:
        meta = copy.deepcopy(meta)
        meta.setdefault('event_id', EVENT_ID)
        meta['is_entry'] = 'YES'
    out.update(msgid=COMMAND, rqid=req.get('rqid'), result='NOERR',
               event_id=meta['event_id'], ml_event_info=meta)
    for field in _LIST_FIELDS:
        out.setdefault(field, [])
    out.setdefault('ml_event_team', {})
    if conn is not None:
        try:
            store.log_event(conn, 'ml_event_probe', {
                'rqid': req.get('rqid'),
                'request_fields': sorted(str(key)[:60] for key in req)[:40],
                'event_id': meta['event_id'],
            })
            conn.commit()
        except Exception:
            pass
    return out
