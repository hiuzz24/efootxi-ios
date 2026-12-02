"""iOS port (01 Nov): card IDs that the iOS build ships itself (Legends / V17-V18 extra cards).

efootxi 1.5 reviewed datasets (DIY, selected weekly) reuse some of the same IDs. On iOS the existing
definition is kept because its portraits live in the iOS packs; the efootxi dataset skips that card.
"""
from __future__ import annotations
import functools
import json
from pathlib import Path

DATA_FILE = Path(__file__).with_name('ios-owned-card-ids.json')


@functools.lru_cache(maxsize=1)
def ids():
    try:
        return frozenset(str(x) for x in json.loads(DATA_FILE.read_text(encoding='utf-8'))['ids'])
    except Exception:
        return frozenset()


def keep_existing(conn, cid):
    """True when cid is an iOS-shipped card that already has a definition in this save."""
    cid = str(cid)
    return cid in ids() and conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?', (cid,)).fetchone() is not None
