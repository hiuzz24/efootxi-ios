"""Idempotent embedded-gateway startup; never reset or replace a live club."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

import club_store as store
import player_identity
import player_migration
import player_parameters
import player_affiliations
import player_catalog
import player_registry
import project_info
import inventory_policy
import inventory_supplement
import inventory_cleanup

MARKER = 'release_seed_defaults_20261016_v2'
INHERITED_GAME_ID = 1792089875562211
PROJECT_MARKER = 'efootxi_identity_v1'
BACKUP_LOCK_TIMEOUT = 5.0


class StartupError(RuntimeError):
    """A named startup phase failed; the original save remains in place."""


def _lock_backup_file(stream, *, unlock=False):
    if os.name == 'nt':
        import msvcrt
        # _locking permits a range past EOF, so an empty lock file is enough.
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK if unlock else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN if unlock else fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _backup_lock(backup, *, timeout=None):
    """Serialize publication across processes, without Android-forbidden links.

    Keep the lock file: unlinking it permits a new opener to lock another inode
    while a waiting process still owns the old one. OS locks die with a process.
    """
    timeout = BACKUP_LOCK_TIMEOUT if timeout is None else timeout
    with backup.with_name(backup.name + '.lock').open('a+b') as stream:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _lock_backup_file(stream)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('migration backup is busy; retry startup') from exc
                time.sleep(min(0.05, remaining))
        try:
            yield
        finally:
            _lock_backup_file(stream, unlock=True)


def _check_backup(path):
    # SQLite treats a zero-byte file as a valid empty database. It is not a
    # completed snapshot and must not authorize a migration of the real save.
    with path.open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\0':
            raise ValueError('migration backup failed integrity check')
    check = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        if check.execute('pragma quick_check').fetchall() != [('ok',)]:
            raise ValueError('migration backup failed integrity check')
    finally:
        check.close()


def _sync_backup_directory(directory):
    # Windows does not expose a directory fd usable by os.fsync. Its file data
    # is synced below; the same-directory rename is still atomic there.
    if os.name != 'nt':
        descriptor = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _backup_state(conn):
    # total_changes covers our DML and data_version covers other connections.
    # Our own DDL/header updates do not change either of those counters.
    return (conn, conn.total_changes,
            *(conn.execute('pragma ' + name).fetchone()[0]
              for name in ('data_version', 'schema_version', 'user_version')))


def _backup_before_migration(conn, *, revision='1200', snapshot_cache=None):
    """Snapshot committed SQLite state including WAL before changing a save.

    This intentionally does not copy the database file: committed changes may
    still live in its WAL. A completed backup is published atomically and is
    never overwritten by subsequent attempts or concurrent first starts.

    Consecutive startup phases may share a snapshot created during this call
    chain, provided neither this connection nor another writer has changed the
    committed save. An existing snapshot from an older startup is never cached.
    The cache check's writer reservation ends before returning; subsequent
    migration phases retain the same concurrency boundary as a fresh backup.
    """
    location = next((row[2] for row in conn.execute('pragma database_list') if row[1] == 'main'), '')
    if not location:  # In-memory fixtures have no persistent save to protect.
        return None
    source = Path(location)
    backup = source.with_name(source.stem + '.before-efootxi-' + revision + source.suffix)
    with _backup_lock(backup):
        if backup.exists() or backup.is_symlink():
            # Check under the same lock as rename. Never overwrite the first
            # completed snapshot, or silently replace a damaged older backup.
            _check_backup(backup)
            _sync_backup_directory(backup.parent)
            return str(backup)
        stamp = None
        if snapshot_cache is not None:
            stamp = _backup_state(conn)
            shared = snapshot_cache.get('snapshot')
            if shared is not None and shared[1] == stamp and not conn.in_transaction:
                shared_path, _, file_stamp = shared
                # A data_version read alone leaves a window for another WAL
                # writer to commit before the cached file is accepted. Hold a
                # short writer reservation while checking both facts again.
                # Never run SQLite.backup from inside this write transaction.
                conn.execute('BEGIN IMMEDIATE')
                try:
                    if _backup_state(conn) == stamp:
                        try:
                            stat = Path(shared_path).stat()
                        except OSError:
                            stat = None
                        if stat is not None and (stat.st_size, stat.st_mtime_ns, stat.st_ino) == file_stamp:
                            return shared_path
                finally:
                    conn.rollback()
            snapshot_cache.clear()
        if conn.in_transaction:
            raise ValueError('migration backup requires committed state; pending changes were not committed')
        descriptor, temporary_name = tempfile.mkstemp(prefix=backup.name + '.', suffix='.tmp', dir=backup.parent)
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            target = sqlite3.connect(temporary)
            try:
                conn.backup(target)
                if target.execute('pragma journal_mode=delete').fetchone()[0] != 'delete':
                    raise ValueError('migration backup still requires a journal')
            finally:
                target.close()
            _check_backup(temporary)
            with temporary.open('r+b') as stream:
                stream.flush()
                os.fsync(stream.fileno())
            _sync_backup_directory(backup.parent)
            # Android apps cannot create hard links. All publishers take the
            # above process lock, so this atomic rename cannot replace a winner.
            os.rename(temporary, backup)
            _sync_backup_directory(backup.parent)
            if snapshot_cache is not None:
                after = _backup_state(conn)
                if after == stamp:
                    stat = backup.stat()
                    snapshot_cache['snapshot'] = (str(backup), after,
                        (stat.st_size, stat.st_mtime_ns, stat.st_ino))
            return str(backup)
        finally:
            temporary.unlink(missing_ok=True)


def reset_pools(conn):
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    for table in ('managed_consumed', 'managed_draw_receipts', 'draw_receipts'):
        if table in tables:
            conn.execute('delete from "' + table + '"')
    for table in ('agents', 'managed_agents'):
        if not conn.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
            continue
        columns = {r[1] for r in conn.execute('pragma table_info("' + table + '")')}
        if 'json' not in columns:
            continue
        for agent_id, raw in list(conn.execute('select agent_id,json from "' + table + '"')):
            agent = json.loads(raw)
            for key, value in (('use_count', 0), ('acquired_list', [])):
                if key in agent:
                    agent[key] = value
            conn.execute('update "' + table + '" set json=? where agent_id=?', (json.dumps(agent), agent_id))


def _migrate_legacy(conn):
    """Repair presentation defaults once, preserving live acquisition receipts."""
    if store.get_meta(conn, MARKER, '') == '1':
        return False
    conn.execute('BEGIN IMMEDIATE')
    try:
        # Recheck after the writer lock so concurrent first starts cannot reset twice.
        if store.get_meta(conn, MARKER, '') == '1':
            conn.rollback()
            return False
        # Pool/receipt cleanup belongs to a staged seed, never a live boot.
        if store.club_team_id(conn) == 101 and store.stored_uniforms(conn) == store.default_uniforms(50):
            store.set_uniforms(conn, store.default_uniforms(101))
        active = json.loads(store.get_meta(conn, 'ai_division_active_match', 'null'))
        if active and active.get('game_id') == INHERITED_GAME_ID:
            store.set_meta(conn, 'ai_division_active_match', 'null')
        store.set_meta(conn, MARKER, '1')
        store.log_event(conn, 'release_defaults_repaired', {'version': 2})
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def migrate(conn, policy=None, *, gift_policy=None):
    """Entry point called by the existing embedded_gateway.initialize bridge.

    Each phase commits its own marker in the same transaction as its changes.
    If a later phase fails, a second boot resumes it without replaying earlier
    gifts or identity migration. Never infer a new save from an empty roster.
    """
    if conn.in_transaction:
        raise StartupError('startup requires a clean connection; pending changes were not committed')
    stage = 'card policy'
    try:
        document = player_parameters.validate_policy(
            player_parameters.core_card_policy() if policy is None else policy)
        eligibility = (inventory_policy.load_data() if gift_policy is None
                       else inventory_policy.validate_data(gift_policy))
        gifts_pending = inventory_policy.pending(conn, eligibility)
        supplement_pending = policy is None and inventory_supplement.pending(conn)
        if not document['cards']:
            raise ValueError('efootxi card policy is missing or empty')
        stage = 'base registry policy'
        registry_document = player_registry.load_data() if policy is None else None
        registry_pending = registry_document is not None and player_registry.pending(conn, registry_document)
        if policy is None:
            import special_pools
            document = player_registry.effective_policy(document, registry_document)
            document = player_parameters.validate_policy(special_pools.effective_policy(conn,document))
        repair_owned = True
        if policy is None:
            # Completing one missing definition must not re-apply old facts to
            # every trained/edited copy. Compare the complete previous policy,
            # including labels and quarantine, rather than guessing by count.
            prior = player_catalog.extend_policy(player_parameters.base_policy())
            prior = player_registry.effective_policy(prior, registry_document)
            prior = special_pools.effective_policy(conn, prior)
            applied = store.get_meta(conn, player_migration.MARKER, '')
            if applied in (player_migration._signature(prior), player_migration._signature(document)):
                repair_owned = False
            document = player_parameters.with_reviewed_level_caps(document)
        # Explicit fixture policies stay self-contained. Production startup
        # installs the packaged insert-only definitions before granting cards.
        stage = 'catalog policy'
        catalog_document = player_catalog.load_data() if policy is None else None
        catalog_pending = catalog_document is not None and player_catalog.pending(conn, catalog_document)
        import diy_cards
        diy_pending = policy is None and diy_cards.pending(conn)
        import argentina_2022
        argentina_pending = policy is None and argentina_2022.pending(conn)
        import diy_nov08
        november_pending = policy is None and diy_nov08.pending(conn)
        import diy_ferguson
        ferguson_pending = policy is None and diy_ferguson.pending(conn)
        import diy_author_cards
        authors_pending = policy is None and diy_author_cards.pending(conn)
        import diy_combined
        combined_pending = policy is None and diy_combined.pending(conn)
        import selected_weekly
        selected_pending = policy is None and selected_weekly.pending(conn)
        import weekly_card_catalog
        weekly_pending = policy is None and weekly_card_catalog.pending(conn)
        signature = player_migration._signature(document)
        placement_pending = not player_migration.placement_applied(conn)
        legacy_pending = (not player_identity.enabled(conn)
                   or store.get_meta(conn, MARKER, '') != '1'
                   or store.get_meta(conn, PROJECT_MARKER, '') != '1'
                   or store.get_meta(conn, player_migration.MARKER, '') != signature
                   or placement_pending)
        stage = 'affiliation policy'
        affiliation_document = player_affiliations.policy()
        affiliation_pending = player_affiliations.pending(conn, affiliation_document)
        pending = legacy_pending or affiliation_pending or gifts_pending or supplement_pending
        stage = 'save backup'
        # These snapshots all precede the first migration write. Reuse only a
        # fresh snapshot of this unchanged connection, rather than copying the
        # same 66 MB factory/live save once per pending catalogue phase.
        snapshots = {}
        registry_backup = (_backup_before_migration(conn, revision=player_registry.BACKUP_REVISION,
                                                   snapshot_cache=snapshots)
                           if registry_pending else None)
        catalog_backup = (_backup_before_migration(conn, revision=player_catalog.BACKUP_REVISION,
                                                  snapshot_cache=snapshots)
                          if catalog_pending else None)
        # Existing test saves may have trained/played for days since the old
        # 1200 snapshot. Preserve a fresh snapshot of that progress before
        # moving the original gift copies, without overwriting the old backup.
        revision = (inventory_policy.BACKUP_REVISION if gifts_pending and not legacy_pending else
                    'main-list-v1' if placement_pending
                    and store.get_meta(conn, player_migration.MARKER, '')
                    else player_affiliations.BACKUP_REVISION if affiliation_pending and not legacy_pending else '1200')
        backup = _backup_before_migration(conn, revision=revision, snapshot_cache=snapshots) if pending else None
        diy_backup = (_backup_before_migration(conn, revision=diy_cards.BACKUP_REVISION, snapshot_cache=snapshots)
                      if diy_pending else None)
        argentina_backup = (_backup_before_migration(conn, revision=argentina_2022.BACKUP_REVISION,
                                                     snapshot_cache=snapshots)
                            if argentina_pending else None)
        november_backup = (_backup_before_migration(conn, revision=diy_nov08.BACKUP_REVISION,
                                                    snapshot_cache=snapshots)
                           if november_pending else None)
        ferguson_backup = (_backup_before_migration(conn, revision=diy_ferguson.BACKUP_REVISION,
                                                    snapshot_cache=snapshots)
                           if ferguson_pending else None)
        authors_backup = (_backup_before_migration(conn, revision=diy_author_cards.BACKUP_REVISION,
                                                    snapshot_cache=snapshots)
                          if authors_pending else None)
        combined_backup = (_backup_before_migration(conn, revision=diy_combined.BACKUP_REVISION,
                                                    snapshot_cache=snapshots)
                           if combined_pending else None)
        selected_backup = (_backup_before_migration(conn, revision=selected_weekly.BACKUP_REVISION,
                                                   snapshot_cache=snapshots)
                           if selected_pending else None)
        weekly_backup = (_backup_before_migration(conn, revision=weekly_card_catalog.BACKUP_REVISION,
                                                 snapshot_cache=snapshots)
                         if weekly_pending else None)
        stage = 'base card registry'
        # load_data() above already validated the immutable packaged document.
        # Passing it as an external override makes migrate() validate every
        # definition again, including on an otherwise unchanged restart.
        registry = (player_registry.migrate(conn) if registry_document is not None
                    else {'already_applied': True, 'inserted': 0, 'fixture_policy': True})
        stage = 'owned identities'
        identities = player_identity.migrate(conn)
        stage = 'inherited defaults'
        legacy = _migrate_legacy(conn)
        stage = 'project presentation'
        project_info.migrate(conn)
        stage = 'card catalog'
        catalog = (player_catalog.migrate(conn) if catalog_document is not None
                   else {'already_applied': True, 'inserted': 0, 'fixture_policy': True})
        stage = 'verified supplemental definitions'
        supplement = (inventory_supplement.install_definitions(conn) if policy is None
                      else {'already_applied': True, 'fixture_policy': True})
        stage = 'player migration'
        players = player_migration.migrate(conn, document, gift_policy=eligibility,
                                           repair_owned=repair_owned)
        stage = 'editor booster layout'
        import player_boosters
        editor_boosters = player_boosters.migrate_editor_layouts(conn)
        stage = 'explicit person live-condition rule'
        import live_condition_policy
        live_condition = live_condition_policy.install(conn)
        import native_live_condition
        live_condition['native_applied'] = native_live_condition.synchronize(conn)
        stage = 'card affiliations'
        affiliations = player_affiliations.migrate(conn, affiliation_document)
        stage = 'weekly coach catalogue'
        if policy is None:
            import coach_catalog
            coaches = coach_catalog.install(conn)
            stage = 'classified finite card pools'
            import special_pools
            pools = special_pools.install(conn)
            stage = 'DIY card pack'
            diy = diy_cards.install(conn)
            stage = 'Argentina 2022 exact card and coach pack'
            argentina = argentina_2022.install(conn)
            stage = 'November reviewed DIY cards and Wenger'
            november = diy_nov08.install(conn)
            stage = 'Ferguson authored players and coach'
            ferguson = diy_ferguson.install(conn)
            stage = 'reviewed DIY author cards'
            authors = diy_author_cards.install(conn)
            stage = 'combined DIY card pool'
            combined = diy_combined.install(conn)
            stage = 'reviewed selected weekly cards'
            selected = selected_weekly.install(conn)
            stage = 'reviewed weekly card catalogue'
            weekly = weekly_card_catalog.install(conn)
            stage = 'retired gift cards'
            import reviewed_card_cleanup
            retired = reviewed_card_cleanup.install(conn)
            stage = 'Argentina default playing style'
            import starter_team
            starter_style = starter_team.migrate_default_style(conn)
        else:
            coaches = {'already_applied':True,'fixture_policy':True}
            pools = {'already_applied':True,'fixture_policy':True}
            diy = {'already_applied':True,'fixture_policy':True}
            argentina = {'already_applied':True,'fixture_policy':True}
            november = {'already_applied':True,'fixture_policy':True}
            ferguson = {'already_applied':True,'fixture_policy':True}
            authors = {'already_applied':True,'fixture_policy':True}
            combined = {'already_applied':True,'fixture_policy':True}
            selected = {'already_applied':True,'fixture_policy':True}
            weekly = {'already_applied':True,'fixture_policy':True}
            retired = {'retired':0,'fixture_policy':True}
            starter_style = {'already_applied':True,'fixture_policy':True}
        if conn.in_transaction:
            raise ValueError('startup migration left a pending transaction')
        # One-off cleanup is separate from gifting/definition migrations. Take
        # a fresh WAL-aware snapshot of the current committed account, then let
        # the cleanup verify that exact snapshot before any deletion. Never
        # re-run against cards bought after the marker was committed.
        stage = 'inventory cleanup backup'
        inventory_backup = None
        cleanup = {'already_applied': True, 'deleted': 0, 'fixture_policy': policy is not None}
        if policy is None and not store.get_meta(conn, inventory_cleanup.MARKER, ''):
            inventory_backup = _backup_before_migration(
                conn, revision=inventory_cleanup.backup_revision(conn))
            stage = 'inventory cleanup'
            cleanup = inventory_cleanup.migrate(conn, backup_path=inventory_backup,
                                                document=eligibility)
        stage = 'local gateway addresses'
        import gateway_runtime
        gateway_runtime.install()
        return {'backup': registry_backup or catalog_backup or backup, 'catalog_backup': catalog_backup,
                'registry_backup': registry_backup, 'registry': registry,
                'identities': identities, 'legacy': legacy, 'players': players,
                'editor_boosters':editor_boosters,
                'live_condition':live_condition,
                'catalog': catalog, 'affiliations': affiliations, 'coaches':coaches, 'pools':pools,
                'starter_style':starter_style, 'supplement':supplement,
                'diy':diy, 'diy_backup':diy_backup,
                'argentina_2022':argentina, 'argentina_backup':argentina_backup,
                'diy_nov08':november,'diy_nov08_backup':november_backup,
                'diy_ferguson':ferguson,'diy_ferguson_backup':ferguson_backup,
                'diy_author_cards':authors,'diy_author_cards_backup':authors_backup,
                'diy_combined':combined,'diy_combined_backup':combined_backup,
                'selected_weekly':selected, 'retired_gifts':retired, 'selected_backup':selected_backup,
                'weekly_cards':weekly, 'weekly_cards_backup':weekly_backup,
                'inventory_backup':inventory_backup, 'inventory_cleanup':cleanup}
    except Exception as exc:
        if conn.in_transaction:
            conn.rollback()
        raise StartupError('efootxi startup [' + stage + ']: ' + str(exc)) from exc


def clean_seed(conn, *, new_test_seed=False):
    """Run only on a staged release copy, never on a production save."""
    if not new_test_seed:
        raise ValueError('seed cleanup requires an explicit staged test copy')
    if conn.in_transaction:
        raise ValueError('finish transaction before seed cleanup')
    reset_pools(conn)
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    for table in tables:
        if table == 'events' or table.endswith('_receipts'):
            conn.execute('delete from "' + table + '"')
    for (key,) in list(conn.execute('select key from meta')):
        if key.startswith(('ai_division_', 'pack_')) and (key.startswith('ai_division_') or key.endswith('_purchased')):
            conn.execute('delete from meta where key=?', (key,))
    squad = next((s for s in store.squads(conn)
                  if s.get('squad_id') == store.main_squad_id(conn)), {})
    team = store.base_team_id_of(squad.get('base_team'))
    if team:
        store.set_uniforms(conn, store.default_uniforms(team))
        base = squad['base_team']
        store.set_meta(conn, 'base_team', json.dumps(base[0] if isinstance(base, list) else base))
        store.set_meta(conn, 'base_team_id', str(team))
    store.set_meta(conn, MARKER, '1')
    conn.commit()
