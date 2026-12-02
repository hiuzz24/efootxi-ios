"""Read coherent official weekly inputs without changing owned definitions.

These are packaged, reviewed data files, not an arbitrary network importer.
Weekly grade is distinct from player stability and match-day condition.
"""
from __future__ import annotations

from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import sqlite3

import live_condition_policy

DATA = Path(__file__).resolve().parents[2] / 'outputs/reference'
LIVE_GRADES = 'ai-live-conditions.json.gz'
MAX_BYTES = 64 * 1024**2
FIXED_B_KINDS = frozenset(('epic', 'legendary', 'bt', 'bigtime'))


class WeeklyDataError(ValueError):
    pass


@lru_cache(maxsize=8)
def _read(path, inode, modified, size):
    if size > 16 * 1024**2:
        raise WeeklyDataError('weekly_compressed_limit')
    with (gzip.open(path, 'rb') if path.endswith('.gz') else open(path, 'rb')) as stream:
        raw = stream.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise WeeklyDataError('weekly_expanded_limit')
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get('schema') != 1:
        raise WeeklyDataError('weekly_source_schema')
    return document


def document(name):
    path = DATA / name
    try:
        stat = path.stat()
        return _read(str(path), stat.st_ino, stat.st_mtime_ns, stat.st_size)
    except (OSError, TypeError, ValueError) as error:
        if isinstance(error, WeeklyDataError):
            raise
        raise WeeklyDataError('weekly_source_unavailable:'+name) from error


def rosters():
    source = document('ai-official-rosters.json.gz')
    flags = source.get('verification', {})
    if (flags.get('roster_parameters_complete') is not True
            or flags.get('weekly_enum_mapping_recovered') is not True
            or flags.get('parameter_count') != 147
            or not re.fullmatch('[0-9a-f]{64}', source.get('source', {}).get('cpk_sha256', ''))
            or not isinstance(source.get('teams'), dict)
            or not isinstance(source.get('base_players'), dict)):
        raise WeeklyDataError('weekly_official_parameters_not_reviewed')
    return source


@lru_cache(maxsize=4)
def _live_version(path, inode, mtime, size):
    template = json.loads(path.read_bytes())
    version = json.loads(template['version_file'])
    return version['version'], version['dt870Hash']


def _ios_runtime():
    try:
        from java import jclass  # noqa: F401
        return False
    except Exception:
        return True


def grades():
    """Use the same weekly conditions for simulated and native matches."""
    if (DATA / LIVE_GRADES).is_file():
        live = document(LIVE_GRADES)
        source = live.get('source', {})
        template = DATA.parents[1] / 'work/templates/CMD_LOGIN_LIVEDATA.json'
        try:
            stat = template.stat()
            actual = _live_version(template, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        except (OSError, TypeError, KeyError, ValueError) as error:
            raise WeeklyDataError('weekly_live_conditions_version_unavailable') from error
        if (not isinstance(source, dict)
                or actual != (source.get('native_version'), source.get('candidate_cpk_sha256'))):
            # iOS (x36): the phone's live data is the iOS build (its own dt870 with the 1.8.1 players merged in),
            # never the Android 1.8.1 live data these grades were reviewed against, so the pair cannot match.
            # Use the packaged 1.8.1 grades there; Android keeps the strict check.
            if not (isinstance(source, dict) and _ios_runtime()):
                raise WeeklyDataError('weekly_live_conditions_version_mismatch')
        result = live.get('player_weekly_grades')
    else:
        result = rosters().get('player_weekly_grades')
    if not isinstance(result, dict):
        raise WeeklyDataError('weekly_grades_missing')
    return result


def effective_grade(card_id, *, kind=None, weekly=None, conn=None):
    person = live_condition_policy.person_id(card_id)
    cid = str(card_id)
    values = grades() if weekly is None else weekly
    if not isinstance(values, dict):
        raise WeeklyDataError('weekly_grade_mapping')
    grade = values.get(cid, values.get(str(person)))
    if grade is not None and (type(grade) is not int or not 0 <= grade <= 4):
        raise WeeklyDataError('weekly_grade_enum')
    normalized = ''.join(c for c in str(kind).lower() if c.isalnum())
    if normalized in FIXED_B_KINDS or int(card_id) in live_condition_policy.FIXED_B_CARD_IDS:
        grade = live_condition_policy.GRADES['B']
    if person == live_condition_policy.DEAN_HUIJSEN:
        return live_condition_policy.GRADES['E']
    if conn is not None:
        # Projections need only the grade, including older two-column rule
        # tables. Do not migrate/save a rule merely to read a CPU profile.
        try:
            rule = conn.execute('SELECT grade FROM live_condition_rules WHERE person_id=?',(person,)).fetchone()
        except sqlite3.OperationalError as error:
            if 'no such table' not in str(error):
                raise
            rule = None
        if rule is not None:
            if type(rule[0]) is not int or not 0 <= rule[0] <= 4:
                raise WeeklyDataError('saved_weekly_grade_enum')
            return rule[0]
    return live_condition_policy.GRADES['E'] if person in live_condition_policy.DEFAULT_E_PERSON_IDS else grade


def coherent(name):
    source, related = rosters(), document(name)
    if related.get('source', {}).get('cpk_sha256') != source['source']['cpk_sha256']:
        raise WeeklyDataError('weekly_related_source_mismatch:'+name)
    return related
