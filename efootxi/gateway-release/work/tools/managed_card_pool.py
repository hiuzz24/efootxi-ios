"""Opt-in explicit card pools; definitions, membership and owned instances differ.

Only agents installed by player_pool_workbench use this module. All writes for
one acquisition are serialized in BEGIN IMMEDIATE and committed together.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import random
import time
from pathlib import Path
import player_affiliations
import player_parameters

logger = logging.getLogger(__name__)
DISPLAY_CONFIG = Path(__file__).resolve().parents[2] / 'outputs/reference/PACK_DISPLAY.json'

_DIY_TITLES = {
    'en':'DIY Card Pack', 'en-US':'DIY Card Pack', 'zh-CN':'DIY卡包', 'zh-TW':'DIY卡包',
    'ja':'DIY選手パック', 'ko':'DIY 카드 팩', 'fr':'Pack de cartes DIY', 'de':'DIY-Kartenpaket',
    'it':'Pacchetto carte DIY', 'es':'Paquete de cartas DIY', 'es-MX':'Paquete de cartas DIY',
    'pt-PT':'Pacote de cartas DIY', 'pt-BR':'Pacote de cartas DIY', 'ru':'Набор карточек DIY',
    'tr':'DIY Kart Paketi', 'id':'Paket Kartu DIY', 'th':'แพ็กการ์ด DIY', 'ar':'حزمة بطاقات DIY',
}


def _display_title(conn, agent_id, stored_name):
    import argentina_2022
    import diy_cards
    import diy_nov08
    import diy_combined
    if agent_id not in (argentina_2022.AGENT_ID, diy_cards.AGENT_ID,diy_nov08.AGENT_ID,
                        diy_combined.agent_id(conn)):return stored_name
    import club_store as store
    from editor_i18n import normalize
    language = store.get_meta(conn, 'game_language', 'en')
    return (argentina_2022.title(language) if agent_id == argentina_2022.AGENT_ID
            else _DIY_TITLES[normalize(language)]+(' · 2026-11'if agent_id==diy_nov08.AGENT_ID else''))

SCHEMA = """
CREATE TABLE IF NOT EXISTS managed_cards(
 card_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
 card_type TEXT NOT NULL, subtype TEXT, evidence TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS managed_agents(
 agent_id INTEGER PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL,
 replacement INTEGER NOT NULL, mode TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS managed_members(
 agent_id INTEGER NOT NULL REFERENCES managed_agents(agent_id),
 card_id TEXT NOT NULL REFERENCES managed_cards(card_id), weight INTEGER NOT NULL,
 PRIMARY KEY(agent_id,card_id));
CREATE TABLE IF NOT EXISTS managed_serials(card_id TEXT PRIMARY KEY,next_serial INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS managed_draw_receipts(
 user_id TEXT NOT NULL, rqid TEXT NOT NULL, fingerprint TEXT NOT NULL,
 players TEXT NOT NULL, PRIMARY KEY(user_id,rqid));
CREATE TABLE IF NOT EXISTS managed_consumed(
 agent_id INTEGER NOT NULL, card_id TEXT NOT NULL,
 PRIMARY KEY(agent_id,card_id));
"""


class PoolError(ValueError):
    pass


def _has_pending_members(conn, agent_id):
    import pending_cards
    blocked = pending_cards.ids(conn)
    return any(str(row[0]) in blocked for row in conn.execute(
        'SELECT card_id FROM managed_members WHERE agent_id=? AND weight>0', (agent_id,)))


def can_reset(conn, agent_id: int) -> bool:
    """Whether a managed, non-replacement pool supports the native reset action."""
    if not is_managed(conn, agent_id):
        return False
    row = conn.execute("SELECT enabled,replacement FROM managed_agents WHERE agent_id=?",
                       (int(agent_id),)).fetchone()
    return bool(row and row[0] and not row[1] and not _has_pending_members(conn, agent_id))


def reset_agent(conn, agent_id: int, *, request=None) -> None:
    """Restore one finite pool to its original membership without touching owned cards."""
    if type(agent_id) is not int or agent_id <= 0:
        raise PoolError("invalid agent id")
    if conn.in_transaction:
        raise PoolError("caller must finish its transaction before resetting")
    request = request or {}
    key = (str(request.get('user_id', 0)), str(request.get('rqid')))
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS managed_reset_receipts("
                     "user_id TEXT NOT NULL,rqid TEXT NOT NULL,agent_id INTEGER NOT NULL,"
                     "PRIMARY KEY(user_id,rqid))")
        if request.get('rqid') is not None:
            receipt = conn.execute("SELECT agent_id FROM managed_reset_receipts WHERE user_id=? AND rqid=?", key).fetchone()
            if receipt:
                if receipt[0] != agent_id:
                    raise PoolError("request id reused for a different reset")
                conn.commit()
                return
        if not can_reset(conn, agent_id):
            raise PoolError("agent does not support reset")
        conn.execute("CREATE TABLE IF NOT EXISTS managed_consumed("
                     "agent_id INTEGER NOT NULL,card_id TEXT NOT NULL,PRIMARY KEY(agent_id,card_id))")
        conn.execute("DELETE FROM managed_consumed WHERE agent_id=?", (int(agent_id),))
        # Retain draw receipts and serial counters: retries of an earlier draw
        # must not grant twice, and a new copy must get a fresh owned identity.
        if request.get('rqid') is not None:
            conn.execute("INSERT INTO managed_reset_receipts VALUES(?,?,?)", (*key, agent_id))
        import club_store as store
        store.log_event(conn, 'managed_pool_reset', {'agent_id': agent_id})
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def is_managed(conn, agent_id):
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_agents'").fetchone()
    return bool(exists and conn.execute("SELECT 1 FROM managed_agents WHERE agent_id=?", (agent_id,)).fetchone())


# --- card library ----------------------------------------------------------
# managed_cards is the project's card registry: pool membership lives in
# managed_members. The 普通球员 (scout) list serves the whole registry, so a card
# stays signable even when it is in no gacha pool.

def project_definition(player):
    """Read-only metadata corrections also cover legacy GP/pool definitions."""
    import diy_behaviors
    from official_player_defaults import apply
    from player_teams import card_base_teams

    player = apply(player_affiliations.apply_known(player))
    club, national = card_base_teams(player)
    if club != player.get('initial_base_team_id', 0) or national != player.get('initial_base_national_team_id', 0):
        player.update(initial_base_team_id=club, initial_base_national_team_id=national)
    identity = player.get('gameplayer_id') or {}
    if 'parameters' in player:
        player['parameters'] = diy_behaviors.apply(identity.get('id'), player['parameters'])
    player_parameters.repair_known_booster_slots(player)
    return player

def _project_definition(payload):
    return project_definition(json.loads(payload))


def library(conn) -> list[dict]:
    """Every registered card definition, in a stable order for paging."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone():
        return []
    return [_project_definition(r[0])
            for r in conn.execute("SELECT payload FROM managed_cards ORDER BY card_id")]


def library_entry(conn, card_id) -> dict | None:
    """One registered card definition, or None when the id is not in the library."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_cards'").fetchone():
        return None
    row = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(card_id),)).fetchone()
    return _project_definition(row[0]) if row else None


def catalogue_additions(conn, registered_ids) -> list[dict]:
    """Reviewed catalogue definitions missing from the local registry."""
    import player_catalog

    cards, known = [], set(registered_ids)
    try:
        data = player_catalog.load_data()
    except (OSError, ValueError, KeyError):
        data = None
    if data:
        for cid, row in data.get('cards', {}).items():
            if cid in known:
                continue
            payload = row.get('payload')
            if not isinstance(payload, dict):
                continue
            cards.append(copy.deepcopy(payload))
            known.add(cid)
    try:
        import live_data
        for payload in live_data.new_cards(known):
            gid = payload.get('gameplayer_id') or {}
            cid = str(gid.get('id')) if isinstance(gid, dict) else ''
            if cid and cid not in known:
                cards.append(payload)
                known.add(cid)
    except Exception:
        logger.exception('weekly live-data cards unavailable')
    try:
        import pending_cards
        for cid, payload in pending_cards.library(conn).items():
            if cid not in known:
                cards.append(payload)
                known.add(cid)
    except Exception:
        logger.exception('pending reviewed cards unavailable')
    try:
        import selected_weekly
        data = selected_weekly.load_data()
        if data:
            for cid, row in data.get('cards', {}).items():
                if cid not in known:
                    cards.append(copy.deepcopy(row['payload']))
                    known.add(cid)
    except Exception:
        logger.exception('selected weekly cards unavailable')
    return cards


def preview(conn, agent_id, *, include_consumed=False):
    config = conn.execute("SELECT enabled,replacement,mode,name FROM managed_agents WHERE agent_id=?", (agent_id,)).fetchone()
    if not config:
        raise PoolError("unknown managed agent")
    name=_display_title(conn, agent_id, config[3])
    # One incomplete member closes the whole pool. Keep published membership
    # and consumed-card receipts intact instead of silently offering a subset.
    if _has_pending_members(conn, agent_id):
        return {"agent_id": agent_id, "enabled": False, "replacement": bool(config[1]),
                "mode": config[2], "name": name, "members": []}
    available = ''
    if not include_consumed and not config[1] and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_consumed'").fetchone():
        available = ' AND NOT EXISTS(SELECT 1 FROM managed_consumed x WHERE x.agent_id=m.agent_id AND x.card_id=m.card_id)'
    members = conn.execute("SELECT c.card_id,m.weight,c.payload,c.card_type,c.subtype FROM managed_members m JOIN managed_cards c ON c.card_id=m.card_id WHERE m.agent_id=? AND m.weight>0" + available + " ORDER BY c.card_id", (agent_id,)).fetchall()
    return {"agent_id": agent_id, "enabled": bool(config[0]), "replacement": bool(config[1]),
            "mode": config[2], "name": name,
            "members": [{"card_id": pid, "weight": weight, "gameplayer": _project_definition(payload),
                         "card_type": kind, "subtype": subtype} for pid, weight, payload, kind, subtype in members]}


def counts(conn, agent_id, *, remaining=True):
    """Return live member counts in the response's five rarity buckets."""
    if _has_pending_members(conn, agent_id):
        return [0] * 5
    available = ''
    config = conn.execute('SELECT replacement FROM managed_agents WHERE agent_id=?', (agent_id,)).fetchone()
    if remaining and config and not config[0] and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_consumed'").fetchone():
        available = ' AND NOT EXISTS(SELECT 1 FROM managed_consumed x WHERE x.agent_id=m.agent_id AND x.card_id=m.card_id)'
    repaired_ids = sorted(player_parameters.KNOWN_FIVE_STAR_REPAIRS)
    slots = ','.join('?' for _ in repaired_ids)
    rows = conn.execute(
        "SELECT CASE WHEN c.card_id IN (" + slots + ") "
        "AND json_type(c.payload, '$.default_rarity')='integer' "
        "AND json_extract(c.payload, '$.default_rarity') BETWEEN 1 AND 5 "
        "THEN 5 ELSE COALESCE(json_extract(c.payload, '$.default_rarity'),1) END,count(*) "
        "FROM managed_members m JOIN managed_cards c ON c.card_id=m.card_id "
        "WHERE m.agent_id=? AND m.weight>0" + available + " GROUP BY 1", (*repaired_ids,agent_id)).fetchall()
    out = [0, 0, 0, 0, 0]
    for rarity, n in rows:
        if 1 <= int(rarity) <= 5:
            out[int(rarity) - 1] = int(n)
    return out


def draw_and_grant(conn, agent_id, count, *, rng=None, request=None):
    """Grant atomically; zero weights excluded; insufficient pools change nothing."""
    import club_store as store
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 100:
        raise PoolError("draw count must be an integer in 1..100")
    if conn.in_transaction:
        raise PoolError("caller must finish its transaction before drawing")
    conn.execute("CREATE TABLE IF NOT EXISTS managed_draw_receipts("
                 "user_id TEXT NOT NULL,rqid TEXT NOT NULL,fingerprint TEXT NOT NULL,"
                 "players TEXT NOT NULL,PRIMARY KEY(user_id,rqid))")
    conn.execute("CREATE TABLE IF NOT EXISTS managed_consumed("
                 "agent_id INTEGER NOT NULL,card_id TEXT NOT NULL,PRIMARY KEY(agent_id,card_id))")
    request = request or {}
    receipt_key = (str(request.get("user_id", 0)), str(request.get("rqid")))
    fingerprint = hashlib.sha256(json.dumps(
        [agent_id, count, request.get("buy_type")], separators=(",", ":")).encode()).hexdigest()
    rng = rng or random.SystemRandom()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if request.get("rqid") is not None:
            row = conn.execute("SELECT fingerprint,players FROM managed_draw_receipts "
                               "WHERE user_id=? AND rqid=?", receipt_key).fetchone()
            if row:
                if row[0] != fingerprint:
                    raise PoolError("request id reused for a different draw")
                import player_release
                saved = store.player_identity.canonical_request(conn, json.loads(row[1]))
                current = []
                for card in saved:
                    pid, serial = store.player_key(card)
                    if player_release.is_released(conn, pid, serial):
                        raise PoolError("draw receipt refers to a released player")
                    owned = store.player_by_key(conn, pid, serial)
                    if owned is None:
                        raise PoolError("draw receipt refers to a missing owned instance")
                    current.append(owned)
                conn.commit()
                return current
        pool = preview(conn, agent_id)
        if not pool["enabled"]:
            raise PoolError("managed agent disabled")
        candidates = list(pool["members"])
        if not candidates:
            raise PoolError("managed pool has no positive-weight members")
        if not pool["replacement"] and count > len(candidates):
            raise PoolError("count exceeds pool size without replacement")
        if pool["mode"] == "LEAGUE_POSITION":
            if count not in (1, 10):
                raise PoolError("league packs support single or ten draws")
            if request.get("buy_type", "BUY_BY_COIN") != "BUY_BY_COIN":
                raise PoolError("unsupported payment type")
            cost = 100 if count == 1 else 900
            balance = int(store.get_meta(conn, "coin", "0"))
            if balance < cost:
                raise PoolError("insufficient coin")
            store.set_meta(conn, "coin", str(balance - cost))
        drawn = []
        for _ in range(count):
            chosen = rng.choices(candidates, weights=[p["weight"] for p in candidates], k=1)[0]
            if not pool["replacement"]:
                candidates.remove(chosen)
            pid = int(chosen["card_id"])
            maximum = conn.execute("SELECT COALESCE(MAX(serial),0) FROM gameplayers WHERE id=?", (pid,)).fetchone()[0]
            next_row = conn.execute("SELECT next_serial FROM managed_serials WHERE card_id=?", (str(pid),)).fetchone()
            serial = (store.player_identity.allocate(conn) if store.player_identity.enabled(conn)
                      else max(maximum + 1, next_row[0] if next_row else 1, 1))
            if serial >= 2147483647:
                raise PoolError("serial range exhausted")
            conn.execute("INSERT INTO managed_serials VALUES(?,?) ON CONFLICT(card_id) DO UPDATE SET next_serial=excluded.next_serial", (str(pid), serial + 1))
            player = copy.deepcopy(chosen["gameplayer"])
            player["gameplayer_id"] = {"id": pid, "serial": serial}
            for field in ("games", "goal", "assist", "red_card"):
                player[field] = 0
            player["acquisition_date"] = int(time.time())
            player["is_lock"] = "NO"
            if not store.add_player(conn, player, f"managed_draw:{agent_id}"):
                raise PoolError("owned instance conflict")
            if not pool['replacement']:
                conn.execute('INSERT INTO managed_consumed VALUES(?,?)', (agent_id, str(pid)))
            # add_player normalizes a persistent copy; return that exact instance.
            drawn.append(store.player_by_key(conn, pid, player["gameplayer_id"]["serial"]))
        store.log_event(conn, "draw", {"agent_id": agent_id, "count": count, "returned": len(drawn),
            "added": len(drawn), "pool": len(pool["members"]), "degraded": False,
            "managed": True, "mode": pool["mode"], "replacement": pool["replacement"]})
        if request.get("rqid") is not None:
            conn.execute("INSERT INTO managed_draw_receipts VALUES(?,?,?,?)",
                         (*receipt_key, fingerprint, json.dumps(drawn, ensure_ascii=False)))
        conn.commit()
        return drawn
    except Exception:
        conn.rollback()
        raise


def decorate_agents(conn, agents):
    """Use the exact positive membership for managed pickup previews."""
    import club_store as store
    display = json.loads(DISPLAY_CONFIG.read_text(encoding='utf8')) if DISPLAY_CONFIG.exists() else {}
    configured = display.get('packs', {})
    result = copy.deepcopy(agents)
    for agent in result:
        agent_id = int(agent.get("agent_id") or 0)
        if is_managed(conn, agent_id):
            import special_pools
            representatives = special_pools.representatives(conn, agent_id)
            if representatives is not None:
                # Published representatives use full-development rankings and
                # remain visible after being drawn. Never parse 300 payloads
                # merely to decorate three cover cards.
                enabled, name = conn.execute('SELECT enabled,name FROM managed_agents WHERE agent_id=?',(agent_id,)).fetchone()
                enabled = bool(enabled) and not _has_pending_members(conn, agent_id)
                pool = {'enabled':bool(enabled),'name':name}
                members = [{'card_id':cid,'gameplayer':library_entry(conn,cid)} for cid in representatives] if enabled else []
                members = [p for p in members if p['gameplayer'] is not None]
            else:
                pool = preview(conn, agent_id)
                members = pool["members"] if pool["enabled"] else []
            buckets = counts(conn, agent_id) if pool["enabled"] else [0] * 5
            ranked = sorted(members, key=lambda p: (
                -(p["gameplayer"].get("_overall") or 0), -int(p["card_id"])))
            by_id = {str(p['card_id']): p for p in members}
            chosen = representatives if representatives is not None else configured.get(str(agent_id), [])
            featured = [by_id[str(pid)] for pid in chosen if str(pid) in by_id][:3]
            featured += [p for p in ranked if p not in featured][:3-len(featured)]
            # The stock agent tile calculates its max-level preview from these inputs.
            agent["pickup_list"] = [store.wire_player(p["gameplayer"], "list") for p in featured]
            agent["banner_a_pickup_list"] = copy.deepcopy(agent["pickup_list"][:3])
            agent["banner_c_pickup_list"] = copy.deepcopy(agent["pickup_list"][:3])
            agent["pickup_cardtype_list"] = []
            base = counts(conn, agent_id, remaining=False)
            agent["player_list_total"] = sum(base)
            agent["remaining_player_count"] = list(buckets)
            agent["base_player_count"] = base
            agent["use_count"] = sum(base) - sum(buckets)
            # Captured acquired_list belongs to the original account. Never
            # retain its stale display rows after a reset (or a fresh save).
            # Actual finite-pool availability is authoritative in consumed.
            agent["acquired_list"] = []
            agent["can_reset"] = "YES" if can_reset(conn, agent_id) else "NO"
            remaining = sum(buckets)
            agent["probability"] = "0" if not remaining else f"{100.0 / remaining:.4f}"
            agent["title"] = _display_title(conn, agent_id, pool["name"])
    return result
