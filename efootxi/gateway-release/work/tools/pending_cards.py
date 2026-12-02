"""Acquisition quarantine for definitions whose review is still incomplete.

A correctly shaped payload is not evidence of a complete playable card.
Quarantine wins over registry, catalog and live-data lookups. Existing owned
instances and their receipts remain untouched.
"""
from __future__ import annotations

import copy
import json

# These three 11-player variants were imported with a placeholder cap of one.
# The official and r1615 asset directories contain none of their exact card art.
# The list is keyed by full card IDs so legitimate fixed-level cards stay visible.
UNREVIEWED_LEGACY_CARDS = frozenset('''
90138210258002 90138210259180 90138210259184 90138210259191 90138210259211 90138210263185
90138210263302 90138210263452 90138210263497 90138210263571 90138210263973 90138478693458
90138478694636 90138478694640 90138478694647 90138478694667 90138478698641 90138478698758
90138478698908 90138478698953 90138478699027 90138478699429 90138747128914 90138747130092
90138747130096 90138747130103 90138747130123 90138747134097 90138747134214 90138747134364
90138747134409 90138747134483 90138747134885
'''.split())


def _payload(registry_row):
    if not isinstance(registry_row, str):
        return None
    try:
        row = json.loads(registry_row)
    except ValueError:
        return None
    payload = None
    if isinstance(row, dict):
        record = row.get('catalog_record')
        if isinstance(record, dict):
            payload = record.get('payload')
    elif isinstance(row, list) and len(row) >= 3 and isinstance(row[2], str):
        # Older rows store [card_id, fingerprint, payload_json, ...].
        try:
            payload = json.loads(row[2])
        except ValueError:
            return None
    if (not isinstance(payload, dict)
            or not isinstance(payload.get('parameters'), list)
            or len(payload['parameters']) != 147
            or not isinstance(payload.get('gameplayer_id'), dict)):
        return None
    return payload


def ids(conn) -> set[str]:
    """Exact explicitly pending IDs; never infer completeness from level 1."""
    import special_pools
    import selected_weekly
    data = selected_weekly.load_data()
    # Packaged review evidence also protects older saves which have not yet
    # copied newly pending IDs into their local staging table. An explicit
    # reviewed completion may supersede that original quarantine.
    result = (set(special_pools.pending_definitions()) | UNREVIEWED_LEGACY_CARDS) - set((data or {}).get('cards', {}))
    for table in ('efootxi_pending_cards', 'efootxi_selected_pending'):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (table,)).fetchone():
            result.update(str(row[0]) for row in conn.execute('SELECT card_id FROM ' + table))
    if data:
        result.update(data.get('pending', {}))
    import weekly_card_catalog
    for weekly in weekly_card_catalog.documents():
        result.update(weekly['staging'])
        result.difference_update(weekly['acquisition_ids'])
        result.difference_update(weekly_card_catalog.resolved_existing_ids(conn,weekly))
    return result


def library(conn) -> dict[str, dict]:
    """Pending is staging only and supplies no acquirable definitions."""
    return {}


def card(conn, card_id):
    """Compatibility entry point: staging can never authorize a purchase."""
    return None
