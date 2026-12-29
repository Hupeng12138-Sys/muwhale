"""Write targets must remain account-scoped through preview, save, jobs and STRM."""
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


class FakeQuark:
    calls = []
    fail_save = False

    def __init__(self, cookie):
        self.cookie = cookie

    async def preview_share(self, *_args, **_kwargs):
        self.calls.append((self.cookie, "preview"))
        return {"files": [{"fid": "video", "file_name": "Test.S01E01.mp4", "share_fid_token": "file-token"}]}

    async def list_dir(self, **kwargs):
        self.calls.append((self.cookie, "dirs", kwargs))
        return [{"fid": "folder-" + self.cookie, "file_name": "Series", "dir": True}]

    async def get_stoken(self, *_args):
        self.calls.append((self.cookie, "token"))
        return "stoken", "Test"

    async def collect_save_candidates(self, *_args):
        return "0", [{"fid": "video", "file_name": "Test.S01E01.mp4", "share_fid_token": "file-token"}]

    async def ensure_path(self, path):
        self.calls.append((self.cookie, "mkdir", path))
        return "target-" + self.cookie, path

    async def save_share_files(self, **kwargs):
        self.calls.append((self.cookie, "save", kwargs))
        if self.fail_save:
            raise TimeoutError("ambiguous submit")
        return {"ok": True, "count": 1}


class TransferAccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.patches = []
        def start(p):
            p.start(); self.addCleanup(p.stop)
        start(patch.dict(os.environ, DATA_DIR=temp.name, ADMIN_USER="test", ADMIN_PASS="local-test-password",
                         Q302_BIND="127.0.0.1", Q302_EMBY_PORT=str(port), Q302_STRM_DIR=str(self.folder / "strm")))
        import app.database as db
        import app.quark302.runtime as rt
        start(patch.object(db, "DATA_DIR", self.folder))
        start(patch.object(db, "DB_PATH", self.folder / "quarkpilot.db"))
        start(patch.object(rt, "DATA_DIR", self.folder))
        from app.main import app
        self.c = TestClient(app).__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        token = self.c.post('/api/auth/login', json={"username": "test", "password": "local-test-password"}).json()['token']
        self.auth = {"Authorization": "Bearer " + token}
        self.c.put('/api/settings', headers=self.auth, json={"quark": {"cookie": "uid=primary"}, "smartstrm": {"enabled": False}}).raise_for_status()
        self.aid = self.c.post('/api/quark302/cookie-storages', headers=self.auth, json={"name": "Secondary", "cookie": "uid=secondary"}).json()['aid']
        self.other = self.c.post('/api/quark302/cookie-storages', headers=self.auth, json={"name": "Other", "cookie": "uid=other"}).json()['aid']
        FakeQuark.calls = []; FakeQuark.fail_save = False
        start(patch('app.routers.pansou.QuarkClient', FakeQuark))
        start(patch('app.routers.quark.QuarkClient', FakeQuark))
        start(patch('app.services.scheduler_service.QuarkClient', FakeQuark))
        start(patch('app.routers.pansou.send_notification', new_callable=AsyncMock))
        start(patch('app.services.scheduler_service.send_notification', new_callable=AsyncMock))

    def account(self, aid=None):
        aid = aid or self.aid
        rows = self.c.get('/api/quark/accounts', headers=self.auth).json()['items']
        return next(row for row in rows if row['account_id'] == aid)

    def payload(self, aid=None):
        a = self.account(aid)
        return {"title": "Test", "share_url": "https://pan.quark.cn/s/test", "save_dir": "/Series/Test",
                "account_id": a['account_id'], "account_token": a['account_token'],
                "fid_list": ["video"], "fid_token_list": ["file-token"]}

    def test_list_is_authenticated_and_never_exposes_credentials(self):
        self.assertEqual(self.c.get('/api/quark/accounts').status_code, 401)
        r = self.c.get('/api/quark/accounts', headers=self.auth)
        self.assertEqual(len(r.json()['items']), 3)
        self.assertNotIn('uid=', r.text)
        self.assertEqual(len(self.account()['account_token']), 64)

    def test_preview_directory_and_manual_save_all_use_selected_cookie(self):
        body = self.payload()
        r = self.c.post('/api/pansou/preview', headers=self.auth, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.c.get('/api/quark/dirs', headers=self.auth, params={"account_id": self.aid, "account_token": body['account_token'], "page": 2})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.c.post('/api/pansou/save', headers=self.auth, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['account_id'], self.aid)
        self.assertTrue(all(c[0] == 'uid=secondary' for c in FakeQuark.calls))
        saved = next(c[2] for c in FakeQuark.calls if c[1] == 'save')
        self.assertEqual(saved['to_pdir_fid'], 'target-uid=secondary')
        from app.database import list_logs
        self.assertEqual(list_logs()[0]['account_id'], self.aid)

    def test_two_accounts_keep_same_path_isolated(self):
        for aid in (self.aid, self.other):
            r = self.c.post('/api/pansou/save', headers=self.auth, json=self.payload(aid))
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([c[0] for c in FakeQuark.calls if c[1] == 'save'], ['uid=secondary', 'uid=other'])

    def test_missing_disabled_and_changed_accounts_do_not_fallback(self):
        body = self.payload()
        self.c.put(f'/api/quark302/cookie-storages/{self.aid}', headers=self.auth, json={"cookie": "uid=new-account"}).raise_for_status()
        self.assertEqual(self.c.post('/api/pansou/save', headers=self.auth, json=body).status_code, 400)
        body = self.payload()
        self.c.put(f'/api/quark302/cookie-storages/{self.aid}', headers=self.auth, json={"enabled": False}).raise_for_status()
        self.assertEqual(self.c.post('/api/pansou/save', headers=self.auth, json=body).status_code, 400)
        body['account_id'] = 'ck_' + 'f' * 16
        self.assertEqual(self.c.post('/api/pansou/save', headers=self.auth, json=body).status_code, 400)
        self.assertFalse(FakeQuark.calls)

    def test_empty_or_misaligned_selection_is_rejected_before_writes(self):
        for patch_data in ({"fid_list": []}, {"fid_token_list": []}, {"fid_token_list": ["a", "b"]}):
            body = {**self.payload(), **patch_data}
            r = self.c.post('/api/pansou/save', headers=self.auth, json=body)
            self.assertEqual(r.status_code, 400)
        self.assertFalse(any(c[1] in ('save', 'mkdir') for c in FakeQuark.calls))

    def test_legacy_manual_request_stays_on_primary(self):
        body = self.payload(); body.pop('account_id'); body.pop('account_token')
        r = self.c.post('/api/pansou/save', headers=self.auth, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(all(c[0] == 'uid=primary' for c in FakeQuark.calls))

    def test_auto_best_uses_target_and_never_retries_ambiguous_submit(self):
        resources = [{"url": "https://pan.quark.cn/s/one", "title": "Test"}, {"url": "https://pan.quark.cn/s/two", "title": "Test"}]
        with patch('app.routers.pansou.search_quark_resources', new=AsyncMock(return_value=resources)):
            r = self.c.post('/api/pansou/auto-best', headers=self.auth, json=self.payload())
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['account_id'], self.aid)
            FakeQuark.calls = []; FakeQuark.fail_save = True
            r = self.c.post('/api/pansou/auto-best', headers=self.auth, json=self.payload())
            self.assertEqual(r.status_code, 400, r.text)
            self.assertEqual(len([c for c in FakeQuark.calls if c[1] == 'save']), 1)

    def test_subscription_binding_and_dedup_are_account_scoped(self):
        ids = []
        for aid in (self.aid, self.other):
            r = self.c.post('/api/subscriptions', headers=self.auth, json={**self.payload(aid), "douban_id": "same", "bound_share_url": "https://pan.quark.cn/s/test", "run_immediately": False})
            self.assertEqual(r.status_code, 200, r.text)
            ids.append(r.json()['item']['id'])
        duplicate = self.c.post('/api/subscriptions', headers=self.auth, json={**self.payload(), "douban_id": "same"})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.c.get('/api/subscriptions/conflicts', headers=self.auth).json()['has_conflicts'], False)
        self.assertEqual(self.c.delete(f'/api/quark302/cookie-storages/{self.aid}', headers=self.auth).status_code, 400)
        for subid, cookie in zip(ids, ['uid=secondary', 'uid=other']):
            FakeQuark.calls = []
            r = self.c.post(f'/api/subscriptions/{subid}/run', headers=self.auth)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(r.json()['updated'], r.text)
            self.assertTrue(all(c[0] == cookie for c in FakeQuark.calls))

    def test_account_change_stops_subscription_until_explicit_rebind(self):
        r = self.c.post('/api/subscriptions', headers=self.auth, json={**self.payload(), "bound_share_url": "https://pan.quark.cn/s/test"})
        subid = r.json()['item']['id']
        self.c.put(f'/api/quark302/cookie-storages/{self.aid}', headers=self.auth, json={"cookie": "uid=rebound"}).raise_for_status()
        r = self.c.post(f'/api/subscriptions/{subid}/run', headers=self.auth)
        self.assertFalse(r.json()['ok']); self.assertFalse(FakeQuark.calls)
        r = self.c.patch(f'/api/subscriptions/{subid}', headers=self.auth, json={"account_id": self.aid, "account_token": self.account()['account_token']})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.c.post(f'/api/subscriptions/{subid}/run', headers=self.auth)
        self.assertTrue(r.json()['updated'], r.text)
        self.assertTrue(all(c[0] == 'uid=rebound' for c in FakeQuark.calls))

    def test_nonprimary_strm_never_uses_primary_queue_or_webhook(self):
        from app.quark302.runtime import runtime
        from app.services.settings_service import get_settings
        from app.services.strm_service import after_transfer
        async def check():
            with patch.object(runtime.lib, 'enqueue') as primary, patch('app.services.strm_service.trigger_smartstrm', new_callable=AsyncMock) as webhook:
                result = await after_transfer(get_settings(), '/Series/Test', 'tv', 'fid', {}, account_id=self.aid, account_cookie='uid=secondary')
                self.assertFalse(result['ok']); primary.assert_not_called(); webhook.assert_not_called()
        self.c.portal.call(check)

    def test_strm_queue_targets_only_selected_account_with_same_remote_path(self):
        from app.quark302.runtime import runtime
        from app.services.settings_service import get_settings
        from app.services.strm_service import after_transfer
        async def check():
            lib = runtime.lib
            lib.config['enabled'] = True
            lib.refresh(get_settings().quark.cookie)
            for task_id, aid in [('primary-task', 'cineflow'), ('secondary-task', self.aid)]:
                lib.db.execute("INSERT INTO tv_tasks(id,name,aid,remote,target,daily,enabled,next_due) VALUES(?,?,?,?,?,?,1,9999999999)",
                               (task_id, task_id, aid, '/Series', task_id, '23:59'))
            lib.db.commit()
            result = await after_transfer(get_settings(), '/Series/Test', 'tv', 'fid', {'pending': True}, account_id=self.aid, account_cookie='uid=secondary')
            self.assertTrue(result['queued'], result)
            tasks = dict(lib.db.execute('SELECT id,requested FROM tv_tasks'))
            self.assertEqual(tasks, {'primary-task': 0, 'secondary-task': 1})
        self.c.portal.call(check)

    def test_cookie_changed_during_preview_blocks_before_directory_write(self):
        from app.quark302.runtime import runtime
        body = self.payload()
        async def change_credential(_client, *_args):
            runtime.lib.cookie_stores.update(self.aid, cookie='uid=changed-during-preview')
            return 'stoken', 'Test'
        with patch.object(FakeQuark, 'get_stoken', change_credential):
            r = self.c.post('/api/pansou/save', headers=self.auth, json=body)
        self.assertEqual(r.status_code, 400, r.text)
        self.assertFalse(any(c[1] in ('save', 'mkdir') for c in FakeQuark.calls))


class LegacyAccountMigrationTests(unittest.TestCase):
    def test_old_indexes_and_rows_migrate_without_losing_progress(self):
        import app.database as db
        with tempfile.TemporaryDirectory() as temp, patch.object(db, 'DB_PATH', Path(temp) / 'legacy.db'):
            with db.get_conn() as conn:
                conn.executescript("""
                    CREATE TABLE subscriptions (id INTEGER PRIMARY KEY, title TEXT, media_type TEXT, tmdb_id INTEGER, douban_id TEXT, season INTEGER, save_dir TEXT, saved_episodes TEXT);
                    CREATE UNIQUE INDEX uq_sub_tmdb ON subscriptions(media_type,tmdb_id,season);
                    CREATE UNIQUE INDEX uq_sub_douban ON subscriptions(media_type,douban_id,season) WHERE douban_id!='';
                    CREATE UNIQUE INDEX uq_sub_savedir ON subscriptions(media_type,save_dir,season);
                    INSERT INTO subscriptions VALUES(1,'Legacy','tv',NULL,'',1,'/Series','[1,2]');
                """)
            db.init_db(); db.init_db()
            with db.get_conn() as conn:
                row = conn.execute('SELECT * FROM subscriptions').fetchone()
                self.assertEqual(row['account_id'], 'cineflow'); self.assertEqual(json.loads(row['saved_episodes']), [1, 2])
                self.assertIn('account_id', [r[2] for r in conn.execute('PRAGMA index_info(uq_sub_savedir)')])
            self.assertTrue(list(Path(temp).glob('legacy.db.bak.*')))
