"""Point only the seven first-login agreement documents at shipped local HTML."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

REFERENCE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-legal-pages.json'
KINDS = frozenset(('EULA_PES', 'EULA_MYCLUB', 'EULA_PRIVACY_NOTICE',
                   'EULA_PES_JAPAN', 'EULA_MYCLUB_JAPAN',
                   'EULA_FUND_LAW_JAPAN', 'EULA_COMMERCIAL_LAW_JAPAN'))
FILE = re.compile(r'efootxi-legal-(?:pes|myclub|privacy|pes-japan|myclub-japan|fund-law-japan|commercial-law-japan)-zh-cn\.html')


@lru_cache(maxsize=1)
def pages():
    value = json.loads(REFERENCE.read_text(encoding='utf-8'))
    if value.get('schema') != 1 or set(value.get('entries', {})) != KINDS:
        raise RuntimeError('offline agreement inventory is incomplete')
    if any(not FILE.fullmatch(row.get('file', '')) for row in value['entries'].values()):
        raise RuntimeError('invalid offline agreement path')
    return value


def rewrite(env, port):
    """Input is already a response copy. This never reads/writes consent."""
    if env.get('msgid') != 'CMD_GET_SERVER_ENV':
        return env
    metadata = pages()
    if (env.get('eula_version_info') != metadata['eula_version_info']
            or env.get('server_eula_season') != metadata['server_eula_season']):
        raise RuntimeError('offline agreement documents do not match the server environment')
    rows = env.get('ulist')
    if not isinstance(rows, list):
        raise RuntimeError('agreement URL list is missing')
    found = [row.get('type') for row in rows if isinstance(row, dict) and row.get('type') in KINDS]
    if len(found) != len(KINDS) or set(found) != KINDS:
        raise RuntimeError('agreement URL list is incomplete or duplicated')
    for row in rows:
        if isinstance(row, dict) and row.get('type') in KINDS:
            row['url'] = 'http://127.0.0.1:' + str(port) + '/livedata/' + metadata['entries'][row['type']]['file']
    return env
