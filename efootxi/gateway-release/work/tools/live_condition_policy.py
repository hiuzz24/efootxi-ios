"""User-owned live-condition rules, separate from weekly data and stability.

Native EPlayerConditionType is E=0, D=1, C=2, B=3, A=4. Player parameter 41
is the unrelated two-bit stability field and must never be changed here.
Rules match the native low-18-bit person identity, not display-name substrings.
"""
from __future__ import annotations

import sqlite3

import diy_henry

KYLIAN_MBAPPE = 110718
DEAN_HUIJSEN = 159586
DEFAULT_E_PERSON_IDS = frozenset((KYLIAN_MBAPPE, DEAN_HUIJSEN))
PERSON_MASK = (1 << 18) - 1
INSTALL_REQUEST = 'user-20261030-kylian-all-versions-E-v1'
GRADES = {'E': 0, 'D': 1, 'C': 2, 'B': 3, 'A': 4}
FIXED_B_CARD_IDS = frozenset((int(diy_henry.CARD_ID), int(diy_henry.LEGACY_ID)))


def person_id(card_id):
    if isinstance(card_id, str) and card_id.isascii() and card_id.isdigit():
        card_id = int(card_id)
    if type(card_id) is not int or not 0 < card_id < (1 << 63):
        raise ValueError('invalid exact card identity')
    return card_id & PERSON_MASK


def _schema(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS live_condition_rules(
        person_id INTEGER PRIMARY KEY CHECK(person_id BETWEEN 1 AND 262143),
        grade INTEGER NOT NULL CHECK(grade BETWEEN 0 AND 4),
        authority TEXT NOT NULL CHECK(authority IN ('user-install','user-manual')),
        request_id TEXT NOT NULL UNIQUE,
        generation INTEGER NOT NULL CHECK(generation>0))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS live_condition_requests(
        request_id TEXT PRIMARY KEY, person_id INTEGER NOT NULL,
        grade INTEGER NOT NULL CHECK(grade BETWEEN 0 AND 4),
        generation INTEGER NOT NULL CHECK(generation>0))''')


def install(conn):
    """Install this explicit instruction once; never reset a later manual rule.

    Own only this transaction. No gameplayers, squads, training or gift/draw
    ledger row is rewritten, even on the first installation.
    """
    if conn.in_transaction:
        raise ValueError('live condition installation requires a clean connection')
    try:
        conn.execute('BEGIN IMMEDIATE')
        _schema(conn)
        done = conn.execute('SELECT 1 FROM live_condition_requests WHERE request_id=?',
                            (INSTALL_REQUEST,)).fetchone()
        if not done:
            row = conn.execute('SELECT generation FROM live_condition_rules WHERE person_id=?',
                               (KYLIAN_MBAPPE,)).fetchone()
            generation = int(row[0]) + 1 if row else 1
            conn.execute('INSERT OR REPLACE INTO live_condition_rules VALUES(?,?,?,?,?)',
                         (KYLIAN_MBAPPE, GRADES['E'], 'user-install', INSTALL_REQUEST, generation))
            conn.execute('INSERT INTO live_condition_requests VALUES(?,?,?,?)',
                         (INSTALL_REQUEST, KYLIAN_MBAPPE, GRADES['E'], generation))
        rule = get_rule(conn, KYLIAN_MBAPPE)
        conn.commit()
        return {'already_applied': bool(done), 'person_id': KYLIAN_MBAPPE, **rule}
    except Exception:
        conn.rollback()
        raise


def get_rule(conn, person):
    if type(person) is not int or not 0 < person <= PERSON_MASK:
        raise ValueError('invalid person identity')
    try:
        row = conn.execute('SELECT grade,authority,request_id,generation '
                           'FROM live_condition_rules WHERE person_id=?', (person,)).fetchone()
    except sqlite3.OperationalError as exc:
        if 'no such table' not in str(exc):
            raise
        return None
    return (dict(grade=row[0], authority=row[1], request_id=row[2], generation=row[3])
            if row else None)


def resolve(conn, card_id, weekly_grade):
    """Return a rule over any weekly grade, including future same-person cards."""
    person = person_id(card_id)
    if int(card_id) in FIXED_B_CARD_IDS:
        return GRADES['B']
    if person == DEAN_HUIJSEN:
        return GRADES['E']
    rule = get_rule(conn, person)
    if rule is not None:
        return rule['grade']
    return GRADES['E'] if person in DEFAULT_E_PERSON_IDS else weekly_grade


def set_manual(conn, *, person, grade, request_id):
    """Explicit user-command API; never called from weekly refresh or projection.

    Replayed command IDs are idempotent and conflicting reuse is rejected.
    The current native bridge is intentionally scoped to the user's one named
    person; do not silently promise support for unbridged additional people.
    """
    if person != KYLIAN_MBAPPE or type(person) is not int:
        raise ValueError('unsupported explicit live-condition person')
    if not isinstance(grade, str) or grade not in GRADES:
        raise ValueError('explicit grade must be A, B, C, D or E')
    if (not isinstance(request_id, str) or not request_id.strip()
            or len(request_id) > 160 or request_id == INSTALL_REQUEST):
        raise ValueError('explicit manual request identity is required')
    if conn.in_transaction:
        raise ValueError('manual live condition requires a clean connection')
    # Initialization precedes any manual command, so a subsequent restart
    # cannot mistake that manual choice for a rule still awaiting installation.
    install(conn)
    value = GRADES[grade]
    try:
        conn.execute('BEGIN IMMEDIATE')
        old = conn.execute('SELECT person_id,grade,generation FROM live_condition_requests '
                           'WHERE request_id=?', (request_id,)).fetchone()
        if old:
            if tuple(old[:2]) != (person, value):
                raise ValueError('manual request identity was reused with different content')
        else:
            generation = get_rule(conn, person)['generation'] + 1
            conn.execute('UPDATE live_condition_rules SET grade=?,authority=?,request_id=?,generation=? '
                         'WHERE person_id=?', (value, 'user-manual', request_id, generation, person))
            conn.execute('INSERT INTO live_condition_requests VALUES(?,?,?,?)',
                         (request_id, person, value, generation))
        current = get_rule(conn, person)
        conn.commit()
        return {'replayed': bool(old), **current}
    except Exception:
        conn.rollback()
        raise
