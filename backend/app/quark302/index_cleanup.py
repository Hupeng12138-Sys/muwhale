"""Reconcile derived file indexes with local STRM files; never delete media."""
import asyncio
from contextlib import closing
import os
from pathlib import PurePosixPath
import secrets
import sqlite3
import stat
import time
from urllib.parse import urlsplit


class IndexCleanup:
    interval = 30
    batch_size = 128

    def __init__(self, lib):
        self.lib = lib
        self.identity = None
        self.backup = None
        self.running = False
        self.last_checked = 0
        self.last_removed = 0
        self.total_removed = 0
        self.reason = ''
        self.root_ready()

    def root_ready(self):
        root = self.lib.output
        try:
            if root.is_symlink() or root.resolve() != root:
                self.reason = 'STRM 根目录路径已变化，暂停索引清理'
                return False
            info = root.stat()
            if not stat.S_ISDIR(info.st_mode):
                self.reason = 'STRM 根目录不是文件夹，暂停索引清理'
                return False
            with os.scandir(root) as entries:
                next(entries, None)  # Verify directory access, not just stat access.
            identity = (info.st_dev, info.st_ino)
            if self.identity is not None and identity != self.identity:
                self.reason = 'STRM 根目录挂载已变化，暂停索引清理；请恢复原挂载或重启后再检查'
                return False
            self.identity = identity
            self.reason = ''
            return True
        except OSError:
            self.reason = 'STRM 根目录不可访问，暂停索引清理'
            return False

    def missing(self, rel):
        if (not isinstance(rel, str) or not rel.lower().endswith('.strm') or '\\' in rel or ':' in rel
                or any(ord(c) < 32 for c in rel)
                or PurePosixPath(rel).is_absolute() or any(p in ('', '.', '..') for p in rel.split('/'))):
            return False
        path = self.lib.output
        for part in rel.split('/'):
            path = path / part
            try:
                if stat.S_ISLNK(path.lstat().st_mode):
                    return False  # Broken links and linked directories are not deletions.
            except FileNotFoundError:
                return True
            except OSError:
                return False  # Permissions, network errors and non-directory parents.
        return False

    def ensure_backup(self):
        if self.backup is not None:
            return
        source = self.lib.path.parent / 'index.db'
        target = source.with_name(source.name + '.bak.cleanup-' + time.strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(4))
        os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        try:
            # A separate reader can snapshot committed rows even during a sync's
            # uncommitted writes; backing up the writer itself would block.
            with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as reader, closing(sqlite3.connect(target)) as dest:
                reader.backup(dest)
                if dest.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise RuntimeError('索引清理前备份校验失败')
            self.backup = target
        except Exception:
            target.unlink(missing_ok=True)
            raise

    def prune_rows(self, rows):
        removed = 0
        for aid, fid, rel in rows:
            if not self.root_ready():
                break
            if not self.missing(rel):
                continue
            self.ensure_backup()
            if not self.root_ready() or not self.missing(rel):
                continue
            count = self.lib.db.execute('DELETE FROM files WHERE aid=? AND fid=? AND path=?', (aid, fid, rel)).rowcount
            if count:
                self.lib.links.pop((aid, fid), None)
                # Source entries refer to signed routes; discard those for this file.
                for key, (_, route) in list(self.lib.sources.items()):
                    if isinstance(route, str) and urlsplit(route).path.startswith(f'/q302/play/{aid}/{fid}/'):
                        self.lib.sources.pop(key, None)
                removed += count
        self.total_removed += removed
        return removed

    async def reconcile(self):
        lib = self.lib
        if self.running or lib.job['busy'] or lib.db.in_transaction:
            return 0
        self.running = True
        removed, cursor = 0, 0
        try:
            while self.root_ready() and not lib.job['busy'] and not lib.db.in_transaction:
                rows = lib.db.execute('SELECT rowid,aid,fid,path FROM files WHERE rowid>? ORDER BY rowid LIMIT ?',
                                      (cursor, self.batch_size)).fetchall()
                if not rows:
                    break
                with lib.db:
                    removed += self.prune_rows([row[1:] for row in rows])
                cursor = rows[-1][0]
                await asyncio.sleep(0)
            self.last_checked = int(time.time())
            self.last_removed = removed
            if removed:
                lib.event('sync', 'STRM 索引清理', f'已移除 {removed} 条本地文件已不存在的索引')
            return removed
        finally:
            self.running = False

    def snapshot(self):
        return dict(interval=self.interval, running=self.running, last_checked=self.last_checked,
                    last_removed=self.last_removed, total_removed=self.total_removed, reason=self.reason)
