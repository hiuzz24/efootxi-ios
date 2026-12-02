"""Publish committed content tokens on the existing business FIFO, without HTTP.

The native UI synchronously reads Java primitives only. A request is marked
busy before any player writes, then the committed SQLite snapshot is published
in finally. No actor or Android View crosses into Python. Plain host tests
without Chaquopy retain the same game behavior and never manufacture a token.
"""
from dataclasses import dataclass
from functools import lru_cache
import uuid

import inventory_revision


@lru_cache(maxsize=1)
def _java():
    from java import jclass
    return jclass('org.efootballrevival.bootstrap.PlayerSearchUi')


@dataclass(frozen=True)
class Ticket:
    connection: object
    binding: str
    sequence: int


def _binding(logic):
    previous = getattr(logic, '_inventory_publication_connection', None)
    if previous is None or previous[0] is not logic.conn:
        previous = (logic.conn, uuid.uuid4().hex)
        logic._inventory_publication_connection = previous
    return previous


def begin(logic):
    """Arm content triggers before the first command, preserving caller txns."""
    connection, binding = _binding(logic)
    sequence = -1
    try:
        sequence = int(_java().beginInventoryWork(binding))
    except Exception:
        # A fresh/absent bootstrap class has no valid native cache. Missing
        # Android plumbing must never make a gameplay operation fail.
        try:
            _java().invalidateInventoryVersion()
        except Exception:
            pass
    try:
        inventory_revision.refresh(connection)
    except Exception:
        pass
    return Ticket(connection, binding, sequence)


def finish(logic, ticket):
    if not isinstance(ticket, Ticket):
        return
    try:
        current = _binding(logic)
        same = current[0] is ticket.connection and current[1] == ticket.binding
        snapshot = (inventory_revision.refresh(ticket.connection) if same else
                    {'cacheable': False, 'scope': '', 'revision': 0})
    except Exception:
        snapshot = {'cacheable': False, 'scope': '', 'revision': 0}
    if ticket.sequence <= 0:
        return
    try:
        _java().finishInventoryWork(ticket.sequence, ticket.binding,
                                    str(snapshot.get('scope') or ''),
                                    int(snapshot.get('revision') or 0),
                                    snapshot.get('cacheable') is True)
    except Exception:
        # An unfinished ticket leaves Java current() unavailable, so native
        # falls back to the original refresh rather than accepting stale UI.
        pass
