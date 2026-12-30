import unittest
from unittest.mock import AsyncMock, patch
import test_transfer_accounts as fixtures


class SubscriptionStartTests(unittest.TestCase):
    setUp = fixtures.TransferAccountTests.setUp
    account = fixtures.TransferAccountTests.account

    def create(self, start=1, **extra):
        a = self.account()
        body = dict(title='Test', media_type='tv', category='tv', save_dir='/Series/Test',
                    bound_share_url='https://pan.quark.cn/s/test', enabled=False,
                    account_id=a['account_id'], account_token=a['account_token'], start_episode=start)
        body.update(extra)
        r = self.c.post('/api/subscriptions', headers=self.auth, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()['item']

    def run_sub(self, sub, names, *, dispatch=None):
        files = [dict(fid=str(i), file_name=name, share_fid_token='token-' + str(i)) for i, name in enumerate(names)]
        with patch.object(fixtures.FakeQuark, 'collect_save_candidates', new=AsyncMock(return_value=('0', files))), \
             patch('app.services.scheduler_service.search_quark_resources', new=AsyncMock(return_value=[])):
            if dispatch is not None:
                with patch('app.services.scheduler_service.after_transfer', new=dispatch):
                    r = self.c.post(f"/api/subscriptions/{sub['id']}/run", headers=self.auth)
            else:
                r = self.c.post(f"/api/subscriptions/{sub['id']}/run", headers=self.auth)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def read(self, sub):
        rows = self.c.get('/api/subscriptions', headers=self.auth).json()['items']
        return next(row for row in rows if row['id'] == sub['id'])

    def saves(self):
        return [call[2] for call in fixtures.FakeQuark.calls if call[1] == 'save']

    def test_start_is_inclusive_numeric_names_are_tracked_and_versions_not_duplicated(self):
        sub = self.create(10)
        names = ['01.mkv', '09.mkv', '10.mkv', 'Test.S01E10.1080p.mp4', '11.ass', '11.mkv', 'unknown.mp4']
        result = self.run_sub(sub, names)
        self.assertTrue(result['updated'], result)
        self.assertEqual(self.saves()[0]['fid_list'], ['2', '4', '5'])
        self.assertEqual(self.read(sub)['saved_episodes'], [10, 11])
        self.assertEqual(self.read(sub)['start_episode'], 10)
        self.assertFalse(self.run_sub(sub, names)['updated'])
        self.assertEqual(len(self.saves()), 1)

    def test_edits_preserve_history_and_lowering_start_only_fills_unrecorded_episodes(self):
        sub = self.create(10)
        self.run_sub(sub, ['10.mkv'])
        before = self.read(sub)
        r = self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth, json={'start_episode': 8})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['item']['saved_episodes'], [10])
        self.assertEqual(r.json()['item']['saved_files'], before['saved_files'])
        self.run_sub(sub, ['07.mkv', '08.mkv', '09.mkv', '10.mkv'])
        self.assertEqual(self.saves()[-1]['fid_list'], ['1', '2'])
        self.assertEqual(self.read(sub)['saved_episodes'], [8, 9, 10])

    def test_unknown_episode_names_are_saved_once_even_when_share_fids_change(self):
        sub = self.create()
        self.assertTrue(self.run_sub(sub, ['feature.mp4'])['updated'])
        self.assertEqual(self.read(sub)['saved_episodes'], [])
        self.assertEqual(self.read(sub)['saved_files'], ['file:feature.mp4'])
        self.assertFalse(self.run_sub(sub, ['ignored.txt', 'feature.mp4'])['updated'])
        self.assertEqual(len(self.saves()), 1)

    def test_subtitle_only_does_not_mark_episode_complete_before_video_arrives(self):
        sub = self.create(10)
        self.run_sub(sub, ['10.ass'])
        self.assertEqual(self.read(sub)['saved_episodes'], [])
        self.run_sub(sub, ['10.ass', '10.mkv'])
        self.assertEqual(self.saves()[-1]['fid_list'], ['1'])
        self.assertEqual(self.read(sub)['saved_episodes'], [10])

    def test_numbered_history_does_not_fall_back_to_unnumbered_compilations(self):
        sub = self.create()
        self.assertTrue(self.run_sub(sub, ['01.mkv'])['updated'])
        self.assertFalse(self.run_sub(sub, ['complete-series.mp4'])['updated'])
        self.assertEqual(len(self.saves()), 1)

    def test_strm_failure_after_transfer_keeps_progress_and_does_not_retransfer(self):
        sub = self.create(10)
        result = self.run_sub(sub, ['10.mkv'], dispatch=AsyncMock(side_effect=RuntimeError('synthetic dispatch error')))
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['strm']['ok'])
        self.assertEqual(self.read(sub)['saved_episodes'], [10])
        self.assertFalse(self.run_sub(sub, ['10.mkv'])['updated'])
        self.assertEqual(len(self.saves()), 1)

    def test_invalid_start_and_running_edits_are_rejected(self):
        sub = self.create()
        for value in [0, -1, 10000, 1.5, 'bad']:
            r = self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth, json={'start_episode': value})
            self.assertEqual(r.status_code, 422, r.text)
        with patch('app.routers.subscriptions.subscription_is_running', return_value=True):
            r = self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth, json={'start_episode': 10})
            self.assertEqual(r.status_code, 409)
        self.assertEqual(self.read(sub)['start_episode'], 1)

    def test_unsuccessful_transfer_does_not_advance_progress(self):
        sub = self.create(10)
        with patch.object(fixtures.FakeQuark, 'save_share_files', new=AsyncMock(return_value={'ok': False, 'message': 'synthetic rejection'})):
            result = self.run_sub(sub, ['10.mkv'])
        self.assertFalse(result['ok'])
        self.assertEqual(self.read(sub)['saved_episodes'], [])
        self.assertEqual(self.read(sub)['saved_files'], [])
        self.assertTrue(self.run_sub(sub, ['10.mkv'])['updated'])

    def test_movie_has_no_episode_threshold_and_is_not_repeated(self):
        sub = self.create(10, media_type='movie', category='movie')
        self.assertEqual(sub['start_episode'], 1)
        self.assertTrue(self.run_sub(sub, ['Movie.mkv'])['updated'])
        self.assertFalse(self.run_sub(sub, ['Movie.mkv'])['updated'])
        self.assertEqual(self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth,
                                     json={'start_episode': 10}).status_code, 400)

    def test_target_rebind_resets_dedup_but_preserves_start_episode(self):
        sub = self.create(10)
        self.run_sub(sub, ['10.mkv'])
        target = self.account(self.other)
        r = self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth,
                         json={'account_id': self.other, 'account_token': target['account_token'], 'save_dir': '/New'})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['item']['saved_episodes'], [])
        self.assertEqual(r.json()['item']['saved_files'], [])
        self.assertEqual(r.json()['item']['start_episode'], 10)

    def test_upgrade_backs_up_existing_data_and_preserves_old_episode_history(self):
        from app.database import get_conn, init_db, DB_PATH
        sub = self.create()
        with get_conn() as conn:
            conn.execute("UPDATE subscriptions SET saved_episodes='[1,2]' WHERE id=?", (sub['id'],))
            conn.execute('ALTER TABLE subscriptions DROP COLUMN start_episode')
            conn.execute('ALTER TABLE subscriptions DROP COLUMN saved_files')
        init_db()
        current = self.read(sub)
        self.assertEqual(current['saved_episodes'], [1, 2])
        self.assertEqual(current['start_episode'], 1)
        self.assertEqual(current['saved_files'], [])
        self.assertTrue(list(DB_PATH.parent.glob(DB_PATH.name + '.bak.302-*')))

    def test_subscription_responses_do_not_expose_account_token(self):
        sub = self.create()
        self.assertNotIn('account_token', sub)
        listed = self.read(sub)
        self.assertNotIn('account_token', listed)
        self.assertEqual(listed['account_id'], sub['account_id'])
        self.assertIn('account_name', listed)
        r = self.c.patch(f"/api/subscriptions/{sub['id']}", headers=self.auth, json={'enabled': False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn('account_token', r.json()['item'])


class EpisodeParsingTests(unittest.TestCase):
    def test_plain_episode_names_and_explicit_four_digit_episodes(self):
        from app.services.quark_service import extract_episode_number
        for name, value in [('01.mkv', 1), ('009.mp4', 9), ('10.ass', 10), ('S01E1000.mkv', 1000), ('第10集.mp4', 10)]:
            self.assertEqual(extract_episode_number(name), value, name)
        for name in ['2026.mkv', 'Title.[2026].mkv', '4K.mp4', '1080p.mkv', 'S01E12345.mkv', 'feature.mkv']:
            self.assertIsNone(extract_episode_number(name), name)
