"""Account-scoped local EULA choices; never infer consent from a capture.

Wire keys follow GET_USER_EULA_INFO/LOGIN captures and the native
CmdSetUserEulaInfo serializer (77c3aa4). The seven EULA context fields live
only in this account's record; global country, age, KID and banner state
belong to their existing handlers and are not rewritten.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import sqlite3

import club_store as store

GET = 'CMD_GET_USER_EULA_INFO'
SET = 'CMD_SET_USER_EULA_INFO'
LOGIN = 'CMD_LOGIN'
COMMANDS = frozenset((GET, SET, LOGIN))
VERSION_FIELDS = ('eula', 'eula_privacy_notice', 'eula_myclub',
                  'eula_japan_version', 'eula_myclub_japan')
INFO_FIELDS = frozenset(('eula_ip_country_a3', 'eula_select_country_a3',
    'eula_ip_state', 'eula_select_state', 'eula_version',
    'eula_country_age_kind', 'eula_privacy_action'))
FLAG_FIELDS = frozenset(('is_select_country', 'is_set_age',
    'is_birthday_input_flow_passed', 'is_eula_agree_flow_passed'))
REQUEST_FIELDS = FLAG_FIELDS | frozenset(('user_eula_season', 'eula_info',
    'age', 'user_age_kind', 'kid_challenge_id'))
KEY_PREFIX = 'offline_eula:v1:'
PRIVACY_ACTIONS = frozenset(('NONE', 'AGREE', 'CONFIRM'))
_VERSION = re.compile(r'[0-9]{1,4}\.[0-9]{2}\Z')
_TOKEN = re.compile(r'[A-Z0-9_]{1,128}\Z')
LOGGER = logging.getLogger(__name__)
REJECTION_CODES = {
    'invalid version fields': 'EULA_VERSION_FIELDS',
    'invalid version value': 'EULA_VERSION_VALUE',
    'missing current agreement profile': 'EULA_PROFILE_MISSING',
    'invalid current agreement season': 'EULA_PROFILE_SEASON',
    'missing local account': 'EULA_ACCOUNT_MISSING',
    'invalid eula_info fields': 'EULA_INFO_FIELDS',
    'invalid agreement string': 'EULA_INFO_STRING',
    'invalid country representation': 'EULA_COUNTRY_FORMAT',
    'invalid country age-kind representation': 'EULA_COUNTRY_AGE_KIND',
    'invalid privacy action': 'EULA_PRIVACY_ACTION',
    'invalid request fields': 'EULA_REQUEST_FIELDS',
    'invalid flow flags': 'EULA_FLOW_FLAGS',
    'invalid age representation': 'EULA_AGE_FORMAT',
    'invalid age-kind representation': 'EULA_AGE_KIND',
    'invalid challenge representation': 'EULA_CHALLENGE_FORMAT',
    'invalid agreement season': 'EULA_REQUEST_SEASON',
    'unconfirmed or stale agreement': 'EULA_UNCONFIRMED_OR_STALE',
    'pending business transaction': 'EULA_TRANSACTION_PENDING',
    'local account changed': 'EULA_ACCOUNT_CHANGED',
    'local agreement changed': 'EULA_AGREEMENT_CHANGED',
}


class EulaError(ValueError):
    pass


def _record_rejection(error):
    # Closed labels only: never log request fields, exception text, account,
    # actual age, SQL details, or the KID challenge. Logging is observational.
    code = ('EULA_STORAGE_ERROR' if isinstance(error, sqlite3.Error) else
            REJECTION_CODES.get(str(error), 'EULA_REJECTED_UNCLASSIFIED'))
    try:
        LOGGER.warning('%s', code)
    except Exception:
        pass
    try:
        import gateway_runtime
        gateway_runtime._feedback('eula_rejected', command=SET,
                                  result='ERR_INVALID_PARAM', error_type=code)
    except Exception:
        pass


def _versions(value):
    if not isinstance(value, dict) or set(value) != set(VERSION_FIELDS):
        raise EulaError('invalid version fields')
    if any(type(value[key]) is not str or not _VERSION.fullmatch(value[key])
           for key in VERSION_FIELDS):
        raise EulaError('invalid version value')
    return {key: value[key] for key in VERSION_FIELDS}


def _profile(server_env):
    if not isinstance(server_env, dict):
        raise EulaError('missing current agreement profile')
    versions = _versions(server_env.get('eula_version_info'))
    season = server_env.get('server_eula_season')
    if type(season) is not str or not re.fullmatch(r'[0-9]{1,16}', season):
        raise EulaError('invalid current agreement season')
    return {'versions': versions, 'season': season}


def _account(conn):
    account = store.get_meta(conn, 'user_id', '')
    if type(account) is not str or not account or len(account) > 128 or account.strip() != account:
        raise EulaError('missing local account')
    return account


def _key(account):
    identity = hashlib.sha256(account.encode('utf-8')).hexdigest()
    return KEY_PREFIX + identity


def _info(value):
    if not isinstance(value, dict) or set(value) != INFO_FIELDS:
        raise EulaError('invalid eula_info fields')
    versions = _versions(value['eula_version'])
    for key in INFO_FIELDS - {'eula_version'}:
        if type(value[key]) is not str or len(value[key]) > 128 or any(ord(char) < 32 for char in value[key]):
            raise EulaError('invalid agreement string')
    for key in ('eula_ip_country_a3', 'eula_select_country_a3'):
        if not re.fullmatch(r'[A-Z]{3}|NONE|NotImplement', value[key]):
            raise EulaError('invalid country representation')
    if not _TOKEN.fullmatch(value['eula_country_age_kind']):
        raise EulaError('invalid country age-kind representation')
    if value['eula_privacy_action'] not in PRIVACY_ACTIONS:
        raise EulaError('invalid privacy action')
    result = dict(value)
    result['eula_version'] = versions
    return result


def _read(conn, account):
    raw = store.get_meta(conn, _key(account), '')
    try:
        saved = json.loads(raw)
        if (not isinstance(saved, dict) or set(saved) != {'account', 'profile', 'accepted', 'info', 'season'}
                or saved['account'] != account or type(saved['accepted']) is not bool
                or not isinstance(saved['profile'], dict)
                or set(saved['profile']) != {'versions', 'season'}):
            return None
        profile = _profile({'eula_version_info': saved['profile']['versions'],
                            'server_eula_season': saved['profile']['season']})
        info = _info(saved['info'])
        if type(saved['season']) is not str or not re.fullmatch(r'[0-9]{1,16}', saved['season']):
            return None
        if saved['accepted'] and (info['eula_privacy_action'] == 'NONE'
                or not re.fullmatch(r'[A-Z]{3}', info['eula_select_country_a3'])
                or saved['season'] != profile['season']):
            return None
    except (TypeError, ValueError):
        return None
    return saved


def _version_number(value):
    # 7e14a9c: atoi(major)*100 + atoi(text after the first dot), not float.
    major, minor = value.split('.', 1)
    return int(major) * 100 + int(minor)


def _next_versions(profile, previous, country):
    # Exact regional update predicates in 7bbab20, before the native SET task.
    # 7bbb12c..7bbb23c also copies the same selected-country source into the
    # SET eula_select_country_a3 string. IP country does not select this branch.
    stored = (previous['info']['eula_version'] if previous and previous['accepted']
              else {key: '0.00' for key in VERSION_FIELDS})
    result = dict(stored)
    japan = country == 'JPN'
    for key in VERSION_FIELDS:
        latest, old = profile['versions'][key], stored[key]
        latest_number, old_number = _version_number(latest), _version_number(old)
        if key == 'eula_privacy_notice':
            update = latest_number != 0 and old_number == 0
        else:
            region_applies = japan if key in ('eula_japan_version', 'eula_myclub_japan') else not japan
            update = latest_number != old_number and (region_applies or old_number == 0)
        if update:
            result[key] = latest
    return result


def _choice(req, account, profile, previous):
    if not isinstance(req, dict) or not REQUEST_FIELDS <= set(req):
        raise EulaError('invalid request fields')
    # 75a1648 supplies additional common request fields. Do not guess its full
    # envelope or use its user_id to select an account; only localmeta owns it.
    # Unrelated top-level common fields are never inspected, recursed or saved.
    if any(type(req[key]) is not str or req[key] not in ('YES', 'NO') for key in FLAG_FIELDS):
        raise EulaError('invalid flow flags')
    # The captured GET returns age="" for an unset age. Native 77c3408
    # copies 7e14d08's string directly into SET+338, including that empty
    # value. is_set_age comes independently from context+2b via 7bba114,
    # so YES does not prove that an age exists. This handler stores neither
    # age nor KID data; consent remains governed by its separate checks below.
    if type(req['age']) is not str or not re.fullmatch(r'|NONE|[0-9]{1,3}', req['age']):
        raise EulaError('invalid age representation')
    if type(req['user_age_kind']) is not str or not _TOKEN.fullmatch(req['user_age_kind']):
        raise EulaError('invalid age-kind representation')
    if type(req['kid_challenge_id']) is not str or len(req['kid_challenge_id']) > 4096:
        raise EulaError('invalid challenge representation')
    info = _info(req['eula_info'])
    versions = info['eula_version']
    accepted = req['is_eula_agree_flow_passed'] == 'YES'
    action = info['eula_privacy_action']
    season = req['user_eula_season']
    if type(season) is not str or not re.fullmatch(r'[0-9]{1,16}', season):
        raise EulaError('invalid agreement season')
    # On first consent, iOS echoes the unaccepted GET season ("0") even after
    # it has loaded the current versions from GET_SERVER_ENV. Store the current
    # season once the user's explicit agreement has passed validation.
    first_acceptance = not (previous and previous['accepted'])
    season_is_current = season == profile['season'] or (first_acceptance and season == '0')
    if accepted and (not re.fullmatch(r'[A-Z]{3}', info['eula_select_country_a3'])
            or versions != _next_versions(profile, previous, info['eula_select_country_a3'])
            or not season_is_current or action == 'NONE'):
        raise EulaError('unconfirmed or stale agreement')
    return {'account': account, 'profile': copy.deepcopy(profile),
            'accepted': accepted, 'info': info,
            'season': profile['season'] if accepted else season}


def _write(conn, account, previous, choice):
    # Do not commit somebody else's pending roster/currency work. The gateway's
    # business executor serializes commands; consent owns a short transaction.
    if conn.in_transaction:
        raise EulaError('pending business transaction')
    conn.execute('begin immediate')
    try:
        if _account(conn) != account:
            raise EulaError('local account changed')
        if _read(conn, account) != previous:
            raise EulaError('local agreement changed')
        store.set_meta(conn, _key(account), json.dumps(choice,
            sort_keys=True, separators=(',', ':')))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _project(resp, choice):
    result = dict(resp)
    info = result.get('user_eula_info')
    info = copy.deepcopy(info) if isinstance(info, dict) else {}
    accepted = bool(choice and choice['accepted'])
    if choice:
        info.update(copy.deepcopy(choice['info']))
    if not accepted:
        info['eula_version'] = {key: '0.00' for key in VERSION_FIELDS}
        # Native initializer760d184..760d298 proves NONE/AGREE/CONFIRM.
        info['eula_privacy_action'] = 'NONE'
    result['user_eula_info'] = info
    if 'user_eula_season' in result:
        result['user_eula_season'] = choice['season'] if accepted else '0'
    if 'select_country_privacy_action' in result:
        if accepted:
            result['select_country_privacy_action'] = choice['info']['eula_privacy_action']
        else:
            result['select_country_privacy_action'] = 'NONE'
    return result


def apply(conn, mid, req, resp, server_env):
    """Return only captured response fields, scoped to local account/version."""
    if mid not in COMMANDS:
        return resp
    try:
        profile = _profile(server_env)
        account = _account(conn)
        previous = _read(conn, account)
        if mid == SET:
            choice = _choice(req, account, profile, previous)
            _write(conn, account, previous, choice)
            return {'msgid': SET, 'rqid': req.get('rqid'), 'result': 'NOERR'}
        choice = previous
    except (EulaError, sqlite3.Error) as error:
        if mid == SET:
            _record_rejection(error)
            return {'msgid': SET, 'rqid': req.get('rqid') if isinstance(req, dict) else None,
                    'result': 'ERR_INVALID_PARAM'}
        # Malformed/missing local metadata must never expose captured consent.
        choice = None
    return _project(resp, choice)
