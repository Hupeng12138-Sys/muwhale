import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from app.quark302.library import ACCOUNT, Library, Problem


class IndexCleanupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'strm'
        self.output.mkdir()
        self.lib = Library(self.root / 'data', self.output, None, '')
        self.addCleanup(self.lib.db.close)
        self.lib.config['base'] = 'http://localhost:8099'
        self.lib.clients[ACCOUNT] = object()
        self.lib.clients['second'] = object()

    def write(self, fid='old', path='Series/01.mkv', aid=ACCOUNT):
        self.lib.write(aid, fid, Path(path))
        self.lib.db.commit()
        return self.output / (path + '.strm')

    def rows(self):
        return self.lib.db.execute('SELECT aid,fid,path FROM files ORDER BY path').fetchall()

    async def test_deleted_files_and_directories_prune_only_missing_rows_with_backup(self):
        deleted = self.write()
        live = self.write('keep', 'Other/02.mp4', 'second')
        self.lib.db.execute("INSERT INTO tv_tasks(id,name,aid,remote,target,daily,enabled,next_due) VALUES('keep','keep',?,'/Other','Other','01:00',1,0)", (ACCOUNT,))
        self.lib.db.commit()
        key = self.lib.key
        deleted.unlink(); deleted.parent.rmdir()
        count = await self.lib.index_cleanup.reconcile()
        self.assertEqual(count, 1)
        self.assertEqual(self.rows(), [('second', 'keep', 'Other/02.mp4.strm')])
        self.assertTrue(live.exists())
        self.assertEqual(self.lib.key, key)
        self.assertEqual(self.lib.db.execute('SELECT count(*) FROM tv_tasks').fetchone()[0], 1)
        with closing(sqlite3.connect(self.lib.index_cleanup.backup)) as backup:
            self.assertEqual(backup.execute('SELECT count(*) FROM files').fetchone()[0], 2)
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)

    async def test_missing_path_accepts_replaced_cloud_fid_and_invalidates_old_route(self):
        old = self.write()
        old_route = self.lib.config['base'] + self.lib.route(ACCOUNT, 'old', '.mkv')
        self.lib.links[(ACCOUNT, 'old')] = (99999999, 'old-cdn')
        self.lib.sources[('user', 'item', 'source')] = (99999999, old_route)
        self.lib.links[('second', 'keep')] = (99999999, 'keep-cdn')
        old.unlink()
        self.write('replacement')
        self.assertEqual(self.rows(), [(ACCOUNT, 'replacement', 'Series/01.mkv.strm')])
        self.assertIn('/replacement/', old.read_text())
        self.assertIsNone(self.lib.match(old_route))
        self.assertNotIn((ACCOUNT, 'old'), self.lib.links)
        self.assertEqual(self.lib.sources, {})
        self.assertIn(('second', 'keep'), self.lib.links)

    async def test_missing_old_filename_allows_same_fid_at_renamed_path(self):
        old = self.write()
        old.unlink()
        new = self.write('old', 'Series/renamed.mkv')
        self.assertTrue(new.exists())
        self.assertEqual(self.rows(), [(ACCOUNT, 'old', 'Series/renamed.mkv.strm')])

    async def test_live_conflicts_and_unmanaged_files_are_never_overwritten(self):
        live = self.write()
        body = live.read_bytes()
        for fid, path, aid in [('new', 'Series/01.mkv', ACCOUNT), ('old', 'Elsewhere/01.mkv', ACCOUNT), ('new', 'Series/01.mkv', 'second')]:
            with self.assertRaises(Problem):
                self.write(fid, path, aid)
        self.assertEqual(live.read_bytes(), body)
        unmanaged = self.output / 'private.mp4.strm'
        unmanaged.write_text('user content')
        with self.assertRaises(Problem):
            self.write('private', 'private.mp4')
        self.assertEqual(unmanaged.read_text(), 'user content')

    async def test_missing_or_changed_root_does_not_empty_the_index(self):
        self.write()
        moved = self.root / 'disconnected'
        self.output.rename(moved)
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.output.mkdir()  # Empty replacement mount must not be treated as mass deletion.
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.assertEqual(len(self.rows()), 1)
        self.assertIn('挂载已变化', self.lib.index_cleanup.reason)
        self.output.rmdir(); moved.rename(self.output)
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)

    async def test_access_errors_do_not_mean_deleted(self):
        file = self.write()
        file.unlink()
        original = Path.lstat
        def denied(path, *args, **kwargs):
            if path == file:
                raise PermissionError('synthetic permission error')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'lstat', denied):
            self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.assertEqual(len(self.rows()), 1)

    async def test_unsafe_rows_and_broken_symlinks_are_retained(self):
        outside = self.root / 'outside.strm'
        outside.write_text('keep')
        unsafe = ['../outside.strm', '/absolute.strm', 'C:relative.strm', 'invalid\x00.strm']
        for i, path in enumerate(unsafe):
            self.lib.db.execute('INSERT INTO files VALUES(?,?,?)', (ACCOUNT, 'unsafe' + str(i), path))
        self.lib.db.commit()
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.assertEqual(outside.read_text(), 'keep')
        try:
            link = self.output / 'linked.strm'
            link.symlink_to(self.root / 'missing-target')
        except (OSError, NotImplementedError):
            return  # Windows may disallow symlink creation; Linux CI covers it.
        self.lib.db.execute('INSERT INTO files VALUES(?,?,?)', (ACCOUNT, 'link', 'linked.strm'))
        self.lib.db.commit()
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.assertEqual(len(self.rows()), len(unsafe) + 1)

    async def test_busy_and_uncommitted_scans_skip_background_cleanup(self):
        self.write().unlink()
        self.lib.job['busy'] = True
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.lib.job['busy'] = False
        self.lib.db.execute("UPDATE files SET fid='uncommitted'")
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.lib.db.rollback()
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 1)

    async def test_targeted_cleanup_works_inside_an_existing_sync_transaction(self):
        deleted = self.write()
        deleted.unlink()
        self.lib.write(ACCOUNT, 'other', Path('Other/02.mkv'))
        self.assertTrue(self.lib.db.in_transaction)
        self.lib.write(ACCOUNT, 'new', Path('Series/01.mkv'))
        self.lib.db.commit()
        self.assertEqual(len(self.rows()), 2)
        self.assertNotIn('old', [row[1] for row in self.rows()])

    async def test_backup_failure_blocks_cleanup(self):
        deleted = self.write()
        deleted.unlink()
        with patch.object(self.lib.index_cleanup, 'ensure_backup', side_effect=OSError('backup denied')):
            with self.assertRaises(OSError):
                await self.lib.index_cleanup.reconcile()
        self.assertEqual(len(self.rows()), 1)

    async def test_missing_backup_source_is_not_recreated_as_empty_database(self):
        self.write().unlink()
        other = self.root / 'unavailable-data'
        other.mkdir()
        self.lib.path = other / 'settings.json'
        with self.assertRaises(sqlite3.OperationalError):
            await self.lib.index_cleanup.reconcile()
        self.assertFalse((other / 'index.db').exists())
        self.assertEqual(len(self.rows()), 1)

    async def test_background_timer_runs_even_without_playback_listeners(self):
        from app.quark302.runtime import Runtime
        self.write().unlink()
        runtime = Runtime(); runtime.lib = self.lib
        self.lib.index_cleanup.interval = .01
        task = asyncio.create_task(runtime.maintain_index())
        try:
            for _ in range(50):
                if not self.rows():
                    break
                await asyncio.sleep(.01)
            self.assertEqual(self.rows(), [])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_multiple_batches_and_other_accounts_remain_consistent(self):
        self.lib.index_cleanup.batch_size = 3
        files = [self.write(str(i), f'Series/{i}.mp4', ACCOUNT if i % 2 else 'second') for i in range(10)]
        for file in files[:7]:
            file.unlink()
        self.assertEqual(await self.lib.index_cleanup.reconcile(), 7)
        self.assertEqual(len(self.rows()), 3)
        self.assertTrue(all(file.exists() for file in files[7:]))

    async def test_file_restored_during_backup_is_not_pruned(self):
        deleted = self.write()
        deleted.unlink()
        original = self.lib.index_cleanup.ensure_backup
        def restore():
            original()
            deleted.write_text('restored')
        with patch.object(self.lib.index_cleanup, 'ensure_backup', restore):
            self.assertEqual(await self.lib.index_cleanup.reconcile(), 0)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(deleted.read_text(), 'restored')
