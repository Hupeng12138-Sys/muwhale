import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient


class UsersAndPermissionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
        def start(p):
            p.start(); self.addCleanup(p.stop)
        start(patch.dict(os.environ, DATA_DIR=temp.name, ADMIN_USER='owner', ADMIN_PASS='Owner-test-password',
                         Q302_BIND='127.0.0.1', Q302_EMBY_PORT=str(port), Q302_STRM_DIR=str(self.folder / 'strm')))
        import app.database as db
        import app.quark302.runtime as rt
        start(patch.object(db, 'DATA_DIR', self.folder)); start(patch.object(db, 'DB_PATH', self.folder / 'quarkpilot.db'))
        start(patch.object(rt, 'DATA_DIR', self.folder))
        from app.main import app
        self.c = TestClient(app).__enter__(); self.addCleanup(self.c.__exit__, None, None, None)
        result = self.c.post('/api/auth/login', json={'username': 'owner', 'password': 'Owner-test-password'})
        self.assertEqual(result.status_code, 200, result.text)
        self.owner_token = result.json()['token']; self.owner = {'Authorization': 'Bearer ' + self.owner_token}

    def create(self, username='customer', permissions=None, role='user'):
        body = {'username': username, 'password': 'Customer-password-123', 'role': role}
        if permissions is not None: body['permissions'] = permissions
        r = self.c.post('/api/auth/users', headers=self.owner, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()['item']

    def login(self, username='customer', password='Customer-password-123'):
        r = self.c.post('/api/auth/login', json={'username': username, 'password': password})
        self.assertEqual(r.status_code, 200, r.text)
        return {'Authorization': 'Bearer ' + r.json()['token']}

    def test_new_customer_only_has_discovery_and_cannot_call_management_apis(self):
        user = self.create(); headers = self.login()
        self.assertEqual(user['permissions'], ['discover'])
        with patch('app.routers.discover.fetch_douban_list', new=AsyncMock(return_value=[])):
            self.assertEqual(self.c.get('/api/discover/boards', headers=headers).status_code, 200)
        for method, path, body in [
            ('GET', '/api/settings', None), ('GET', '/api/subscriptions', None),
            ('GET', '/api/subscriptions/logs/all', None), ('GET', '/api/quark/accounts', None),
            ('GET', '/api/quark302/status', None), ('GET', '/api/auth/users', None),
            ('POST', '/api/pansou/save', {'title': 'x', 'share_url': 'https://pan.quark.cn/s/x'}),
            ('POST', '/api/subscriptions', {'title': 'x'}),
            ('POST', '/api/auth/users', {'username': 'attacker', 'password': 'password-123', 'role': 'admin'}),
        ]:
            r = self.c.request(method, path, headers=headers, json=body)
            self.assertEqual(r.status_code, 403, (path, r.text))

    def test_permission_changes_apply_to_existing_tokens_immediately(self):
        user = self.create(); headers = self.login()
        r = self.c.patch('/api/auth/users/' + user['id'], headers=self.owner,
                         json={'username': user['username'], 'role': 'user', 'enabled': True, 'permissions': ['logs']})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get('/api/subscriptions/logs/all', headers=headers).status_code, 200)
        self.assertEqual(self.c.get('/api/subscriptions', headers=headers).status_code, 403)
        self.c.patch('/api/auth/users/' + user['id'], headers=self.owner, json={'permissions': []}).raise_for_status()
        self.assertEqual(self.c.get('/api/subscriptions/logs/all', headers=headers).status_code, 403)
        self.assertEqual(self.c.get('/api/auth/status', headers=headers).json()['permissions'], ['discover'])

    def test_real_username_changes_invalidate_old_sessions(self):
        user = self.create(); headers = self.login()
        result = self.c.patch('/api/auth/users/' + user['id'], headers=self.owner, json={'username': 'renamed'})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])
        headers = self.login(username='renamed')
        self.assertTrue(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])

    def test_settings_permission_does_not_grant_user_management_or_playback(self):
        self.create(permissions=['settings']); headers = self.login()
        self.assertEqual(self.c.get('/api/settings', headers=headers).status_code, 200)
        self.assertEqual(self.c.get('/api/auth/users', headers=headers).status_code, 403)
        self.assertEqual(self.c.get('/api/quark302/status', headers=headers).status_code, 403)

    def test_playback_permission_is_read_only_for_quark302_management(self):
        self.create(permissions=['playback']); headers = self.login()
        for path in ['/api/quark302/status', '/api/quark302/files', '/api/quark302/tasks',
                     '/api/quark302/storages']:
            self.assertEqual(self.c.get(path, headers=headers).status_code, 200, path)
        # tv/status may 502 without a configured TV account; it must not 403.
        self.assertNotEqual(self.c.get('/api/quark302/tv/status', headers=headers).status_code, 403)
        # Probe only resolves a link; unknown file must not be a permission error.
        self.assertNotEqual(self.c.post('/api/quark302/probe/nope', headers=headers, json={}).status_code, 403)
        task = {'name': 't', 'aid': 'x', 'remote': '/r', 'target': '/t'}
        for method, path, body in [
            ('PUT', '/api/quark302/config', {'enabled': False}),
            ('PUT', '/api/quark302/playback-config', {'enabled': False}),
            ('PUT', '/api/quark302/integration-config', {}),
            ('POST', '/api/quark302/sync', {'path': '/x'}),
            ('POST', '/api/quark302/tv/start', {}),
            ('POST', '/api/quark302/tv/confirm', {}),
            ('POST', '/api/quark302/tv/reset', {}),
            ('POST', '/api/quark302/tv/sync', {'path': '/x'}),
            ('POST', '/api/quark302/cookie-storages', {'name': 'evil', 'cookie': 'x'}),
            ('PUT', '/api/quark302/cookie-storages/x', {'name': 'evil'}),
            ('DELETE', '/api/quark302/cookie-storages/x', None),
            ('POST', '/api/quark302/cookie-storages/x/test', {}),
            ('POST', '/api/quark302/storages', {'name': 'evil'}),
            ('PUT', '/api/quark302/storages/x', {'name': 'evil'}),
            ('POST', '/api/quark302/storages/x/auth/start', {}),
            ('POST', '/api/quark302/tasks', task),
            ('PUT', '/api/quark302/tasks/x', task),
            ('POST', '/api/quark302/tasks/run-all', {}),
            ('POST', '/api/quark302/tasks/x/run', {}),
            ('DELETE', '/api/quark302/tasks/x', None),
            ('POST', '/api/quark302/check/emby', {}),
            ('POST', '/api/quark302/emby/scan/check', {}),
            ('POST', '/api/quark302/emby/scan/refresh', {}),
            ('POST', '/api/quark302/clear', {}),
        ]:
            r = self.c.request(method, path, headers=headers, json=body)
            self.assertEqual(r.status_code, 403, (method, path, r.text))

    def test_settings_or_admin_can_write_quark302_and_log_clear_stays_separate(self):
        user = self.create(permissions=['playback', 'settings']); headers = self.login()
        self.assertEqual(self.c.post('/api/quark302/clear', headers=headers, json={}).status_code, 200)
        self.assertEqual(self.c.post('/api/quark302/tasks/run-all', headers=headers, json={}).status_code, 200)
        self.assertEqual(self.c.post('/api/quark302/clear', headers=self.owner, json={}).status_code, 200)
        # Playback + clear_logs keeps the pre-existing log-clearing path.
        self.c.patch('/api/auth/users/' + user['id'], headers=self.owner,
                     json={'permissions': ['playback', 'clear_logs']}).raise_for_status()
        r = self.c.post('/api/quark302/logs/clear', headers=headers, json={'confirmed': True})
        self.assertEqual(r.status_code, 200, r.text)

    def test_quark_mkdir_requires_transfer_not_just_subscriptions(self):
        self.create(permissions=['subscriptions']); headers = self.login()
        self.assertEqual(self.c.get('/api/quark/accounts', headers=headers).status_code, 200)
        r = self.c.post('/api/quark/mkdir', headers=headers, json={'path': '/evil'})
        self.assertEqual(r.status_code, 403, r.text)

    def test_disabled_deleted_and_password_reset_users_lose_old_sessions(self):
        user = self.create(); headers = self.login()
        path = '/api/auth/users/' + user['id']
        self.c.patch(path, headers=self.owner, json={'enabled': False}).raise_for_status()
        self.assertEqual(self.c.get('/api/discover/enrich?title=x', headers=headers).status_code, 401)
        self.c.patch(path, headers=self.owner, json={'enabled': True}).raise_for_status()
        self.assertFalse(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])
        headers = self.login()
        self.c.patch(path, headers=self.owner, json={'password': 'Changed-password-456'}).raise_for_status()
        self.assertFalse(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])
        headers = self.login(password='Changed-password-456')
        self.c.request('DELETE', path, headers=self.owner, json={'confirmed': True}).raise_for_status()
        self.assertFalse(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])
        self.assertTrue(self.c.get('/api/auth/status', headers=self.owner).json()['authenticated'])

    def test_customer_changes_own_password_without_touching_owner(self):
        self.create(); headers = self.login()
        r = self.c.post('/api/auth/change-password', headers=headers, json={'current_password': 'Customer-password-123', 'new_password': 'New-customer-password'})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['role'], 'user'); self.assertEqual(r.json()['username'], 'customer')
        self.assertFalse(self.c.get('/api/auth/status', headers=headers).json()['authenticated'])
        self.login(password='New-customer-password')
        self.assertTrue(self.c.get('/api/auth/status', headers=self.owner).json()['authenticated'])
        self.assertEqual(self.c.post('/api/auth/login', json={'username': 'owner', 'password': 'Owner-test-password'}).status_code, 200)

    def test_owner_is_protected_and_created_admin_cannot_lock_itself_out(self):
        self.assertEqual(self.c.patch('/api/auth/users/owner', headers=self.owner, json={'enabled': False}).status_code, 400)
        self.assertEqual(self.c.request('DELETE', '/api/auth/users/owner', headers=self.owner, json={'confirmed': True}).status_code, 400)
        user = self.create(role='admin'); headers = self.login()
        self.assertEqual(self.c.get('/api/auth/users', headers=headers).status_code, 200)
        self.assertEqual(self.c.patch('/api/auth/users/' + user['id'], headers=headers, json={'role': 'user'}).status_code, 400)
        self.assertEqual(self.c.request('DELETE', '/api/auth/users/' + user['id'], headers=headers, json={'confirmed': True}).status_code, 400)

    def test_user_responses_hide_secrets_and_reject_duplicate_names_unknown_permissions(self):
        self.create()
        text = self.c.get('/api/auth/users', headers=self.owner).text
        for secret in ['password_hash', 'token_secret', 'Customer-password-123', 'Owner-test-password']:
            self.assertNotIn(secret, text)
        for name in ['OWNER', 'Customer']:
            r = self.c.post('/api/auth/users', headers=self.owner, json={'username': name, 'password': 'Password-123'})
            self.assertEqual(r.status_code, 409)
        self.assertEqual(self.c.post('/api/auth/users', headers=self.owner, json={'username': 'badperms', 'password': 'Password-123', 'permissions': ['users']}).status_code, 400)

    def test_clear_schedule_logs_requires_permission_confirmation_and_preserves_data(self):
        from app.database import add_log, get_conn
        from app.quark302.runtime import runtime
        add_log(title='test', action='subscribe_check', status='success')
        with get_conn() as conn:
            conn.execute("INSERT INTO subscriptions(title,save_dir,created_at,updated_at,saved_episodes) VALUES('Keep','/Keep','now','now','[1,2]')")
        async def fixture():
            lib = runtime.lib
            lib.output.mkdir(parents=True, exist_ok=True)
            (lib.output / 'keep.strm').write_text('http://localhost/example\n')
            return lib.key, lib.path.parent
        key, folder = self.c.portal.call(fixture)
        user = self.create(permissions=['logs']); headers = self.login()
        self.assertEqual(self.c.post('/api/subscriptions/logs/clear', headers=headers, json={'confirmed': True}).status_code, 403)
        self.c.patch('/api/auth/users/' + user['id'], headers=self.owner, json={'permissions': ['logs', 'clear_logs']}).raise_for_status()
        self.assertEqual(self.c.post('/api/subscriptions/logs/clear', headers=headers, json={}).status_code, 400)
        result = self.c.post('/api/subscriptions/logs/clear', headers=headers, json={'confirmed': True})
        self.assertEqual(result.status_code, 200, result.text); self.assertEqual(result.json()['deleted'], 1)
        with get_conn() as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM transfer_logs').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT saved_episodes FROM subscriptions').fetchone()[0], '[1,2]')
        self.assertEqual((folder / 'signing.key').read_bytes().strip(), key)
        self.assertTrue((self.folder / 'strm' / 'keep.strm').exists())

    def test_playback_log_clear_is_separate_and_filter_scoped(self):
        from app.database import add_log, list_logs
        from app.quark302.runtime import runtime
        add_log(title='keep', action='manual_save', status='success')
        async def seed():
            lib = runtime.lib; lib.events.clear()
            lib.events.extend([{'kind': 'redirect', 'name': 'a'}, {'kind': 'sync', 'name': 'b'}, {'kind': 'error', 'name': 'c'}])
            lib.links['keep-link'] = 'cache'
        self.c.portal.call(seed)
        self.create(permissions=['clear_logs']); headers = self.login()
        self.assertEqual(self.c.post('/api/quark302/logs/clear', headers=headers, json={'confirmed': True}).status_code, 403)
        r = self.c.post('/api/quark302/logs/clear', headers=self.owner, json={'confirmed': True, 'scope': 'playback'})
        self.assertEqual(r.status_code, 200, r.text); self.assertEqual(r.json()['deleted'], 2)
        self.assertEqual(self.c.get('/api/quark302/status', headers=self.owner).json()['events'], [{'kind': 'sync', 'name': 'b'}])
        r = self.c.post('/api/quark302/logs/clear', headers=self.owner, json={'confirmed': True, 'scope': 'all'})
        self.assertEqual(r.json()['deleted'], 1); self.assertEqual(len(list_logs()), 1)
        self.assertEqual(self.c.portal.call(lambda: runtime.lib.links['keep-link']), 'cache')

    def test_image_cookie_is_scoped_and_cannot_authenticate_management(self):
        self.create()
        r = self.c.post('/api/auth/login', json={'username': 'customer', 'password': 'Customer-password-123'})
        cookie = r.headers.get('set-cookie', '')
        self.assertIn('HttpOnly', cookie); self.assertIn('Path=/api/discover/image', cookie)
        self.assertEqual(self.c.get('/api/settings').status_code, 401)
        r = self.c.get('/api/discover/image', params={'url': 'http://127.0.0.1/private'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.c.get('/api/discover/image?url=https://image.tmdb.org/test', headers={'Authorization': 'Bearer invalid'}).status_code, 401)
        self.assertEqual(self.c.get('/api/discover/image', params={'url': 'https://image.tmdb.org:invalid/test'}).status_code, 400)
        result = self.c.post('/api/auth/logout', headers=self.login())
        self.assertEqual(result.status_code, 200)
        self.assertIn('Max-Age=0', result.headers.get('set-cookie', ''))
        self.assertEqual(self.c.get('/api/discover/image?url=https://image.tmdb.org/test').status_code, 401)

    def test_legacy_owner_token_and_config_are_preserved_on_upgrade(self):
        from app.services.auth_service import get_auth_config, _save_auth_config, verify_token
        from app.database import init_db
        cfg = get_auth_config(); old_hash, old_secret = cfg['password_hash'], cfg['secret']
        cfg['enabled'] = False; _save_auth_config(cfg); init_db()
        self.assertEqual(verify_token(self.owner_token), 'owner')
        new_cfg = get_auth_config()
        self.assertEqual(new_cfg['password_hash'], old_hash); self.assertEqual(new_cfg['secret'], old_secret)
        self.assertTrue(new_cfg['enabled'])
        self.assertEqual(self.c.get('/api/settings').status_code, 401)
