"""Suivi automatique : détection des chapitres ajoutés à l'enregistrement d'une série."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp()
os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', str(Path(TMP) / 'data'))
os.environ.setdefault('MANGA_IMPORT_LIBRARY', str(Path(TMP) / 'none.json'))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from fastapi.testclient import TestClient

from bunko import db
from bunko.api.app import create_app
from bunko.contracts import EventType, NewChaptersEventOut
from bunko.errors import ConflictError, CooldownError
from bunko.events import bus
from bunko.contracts import RefreshStatus
from bunko.services import follow, library
from bunko.services import lookup as lookup_service

URL = 'https://mangas-origines.fr/oeuvre/suivi-demo/'


class NewChapters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    def new_events(self, since):
        return [e for e in bus.replay_since(since) if e.event == EventType.SERIES_NEW_CHAPTERS]

    def test_added_chapters_event_and_timestamp(self):
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'marker'})
        # Première découverte : tout est « nouveau » pour la base, mais rien n'est signalé.
        self.assertEqual(library.save_series(URL, 'suivi-demo', 'Suivi', {'chapters': ['1', '2']}), [])
        self.assertEqual(self.new_events(marker.id), [])
        with db.connect() as c:
            self.assertIsNone(db.get_series(c, URL)['last_new'])
        # Même liste : rien d'ajouté.
        self.assertEqual(library.save_series(URL, 'suivi-demo', None, {'chapters': ['1', '2']}), [])
        self.assertEqual(self.new_events(marker.id), [])
        # Deux chapitres de plus, dans l'ordre de la source.
        self.assertEqual(library.save_series(URL, 'suivi-demo', None, {'chapters': ['1', '2', '3', '4']}), ['3', '4'])
        events = self.new_events(marker.id)
        self.assertEqual(len(events), 1)
        payload = NewChaptersEventOut(**events[0].data)
        self.assertEqual((payload.url, payload.title, payload.chapters), (URL, 'Suivi', ['3', '4']))
        with db.connect() as c:
            self.assertIsNotNone(db.get_series(c, URL)['last_new'])

    def test_rejected_list_signals_nothing(self):
        url = URL + 'incomplete/'
        library.save_series(url, 'incomplete', 'Inc', {'chapters': [str(i) for i in range(1, 21)]})
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'marker'})
        with self.assertRaises(ConflictError):
            library.save_series(url, 'incomplete', None, {'chapters': ['1', '2', '21']})
        self.assertEqual(self.new_events(marker.id), [])


class Quiet(unittest.TestCase):
    def test_parse_and_wrap_around_midnight(self):
        self.assertEqual(follow.parse_quiet('23-7'), (23, 7))
        for bad in (None, '', 'x', '8', '8-8', '25-3', '1-2-3'):
            self.assertIsNone(follow.parse_quiet(bad))
        night, day = (23, 7), (9, 17)
        self.assertTrue(all(follow.in_quiet(h, night) for h in (23, 0, 6)))
        self.assertFalse(any(follow.in_quiet(h, night) for h in (7, 12, 22)))
        self.assertTrue(follow.in_quiet(9, day))
        self.assertFalse(follow.in_quiet(17, day))
        self.assertFalse(follow.in_quiet(3, None))


class Schedule(unittest.TestCase):
    URLS = [f'https://mangas-origines.fr/oeuvre/planning-{i}/' for i in 'abc']
    HOUR = 3600.0

    @classmethod
    def setUpClass(cls):
        db.init()

    def setUp(self):
        with db.connect() as c:
            c.execute('UPDATE series SET follow=0')
            c.execute("DELETE FROM settings WHERE key LIKE 'follow_%'")
            for i, url in enumerate(self.URLS):
                db.save_chapters(c, url, f'planning-{i}', f'Planning {i}', ['1'], None, None)
                c.execute('UPDATE series SET last_check=NULL WHERE url=?', (url,))
        self.sched = follow.Scheduler(tick=60, startup_delay=0, spacing=0, poll=0)
        self.now = 1_000_000.0 + 12 * self.HOUR  # midi : hors heures calmes

    def follow_urls(self, *urls):
        with db.connect() as c:
            for u in urls:
                db.set_follow(c, u, True)

    def last_check(self, url):
        with db.connect() as c:
            return db.get_series(c, url)['last_check']

    def run_with(self, status, now=None, start=None):
        with (
            patch.object(follow.refresh_service, 'start_refresh', start or (lambda url, title: {'id': 1})) as started,
            patch.object(follow.refresh_service, 'refresh_state', lambda rid: {'status': status}),
        ):
            t = self.now if now is None else now
            self.sched.clock = lambda: t
            return self.sched.run_once(t), started

    def test_nothing_followed_nothing_checked(self):
        url, started = self.run_with(RefreshStatus.DONE)
        self.assertIsNone(url)

    def test_never_checked_first_then_interval_respected(self):
        a, b, _ = self.URLS
        self.follow_urls(a, b)
        with db.connect() as c:
            db.mark_checked(c, b, self.now - 7 * self.HOUR)  # vérifiée il y a 7 h : due (intervalle de 6 h)
        self.assertEqual(self.run_with(RefreshStatus.DONE)[0], a)  # jamais vérifiée : en premier
        self.assertIsNotNone(self.last_check(a))
        self.assertEqual(self.run_with(RefreshStatus.DONE)[0], b)
        with db.connect() as c:
            db.mark_checked(c, a, self.now - self.HOUR)
            db.mark_checked(c, b, self.now - self.HOUR)
        self.assertIsNone(self.run_with(RefreshStatus.DONE)[0])  # rien n'est dû

    def test_disabled_and_quiet_hours(self):
        self.follow_urls(self.URLS[0])
        with db.connect() as c:
            db.save_setting(c, 'follow_enabled', '0')
        self.assertIsNone(self.run_with(RefreshStatus.DONE)[0])
        with db.connect() as c:
            db.save_setting(c, 'follow_enabled', '1')
            db.save_setting(c, 'follow_quiet', '0-23')
        self.assertIsNone(self.run_with(RefreshStatus.DONE)[0])  # midi est dans 0-23
        with db.connect() as c:
            db.save_setting(c, 'follow_quiet', 'n’importe quoi')
        self.assertEqual(self.run_with(RefreshStatus.DONE)[0], self.URLS[0])

    def test_interval_setting_is_clamped(self):
        with db.connect() as c:
            db.save_setting(c, 'follow_interval', '0.01')
        self.assertEqual(follow.load_config().interval, 3600)
        with db.connect() as c:
            db.save_setting(c, 'follow_interval', 'abc')
        self.assertEqual(follow.load_config().interval, 6 * 3600)

    def test_busy_or_cooldown_is_not_a_failure(self):
        a = self.URLS[0]
        self.follow_urls(a)
        for exc in (ConflictError('occupé'), CooldownError('patientez')):

            def refuse(url, title, exc=exc):
                raise exc

            self.assertEqual(self.run_with(RefreshStatus.DONE, start=refuse)[0], a)
            self.assertIsNone(self.last_check(a))
            self.assertNotIn(a, self.sched.failures)
            self.assertIsNone(self.run_with(RefreshStatus.DONE, now=self.now + 10)[0])  # reporté d'un tick
            self.sched.retry_at.clear()

    def test_failures_back_off_then_give_up_for_the_cycle(self):
        a = self.URLS[0]
        self.follow_urls(a)
        self.run_with(RefreshStatus.ERROR)
        self.assertEqual(self.sched.failures[a], 1)
        self.assertIsNone(self.last_check(a))
        self.assertIsNone(self.run_with(RefreshStatus.ERROR, now=self.now + 10)[0])  # délai de réessai
        self.sched.retry_at.clear()
        self.run_with(RefreshStatus.ERROR)
        self.assertEqual(self.sched.failures[a], 2)
        self.sched.retry_at.clear()
        self.run_with(RefreshStatus.ERROR)  # troisième échec : abandon jusqu'au prochain cycle
        self.assertNotIn(a, self.sched.failures)
        self.assertIsNotNone(self.last_check(a))

    def run_failing_cycle(self, error='Cloudflare'):
        """Trois échecs de suite : le cycle est abandonné."""
        for _ in range(follow.MAX_FAILURES):
            self.sched.retry_at.clear()
            with (
                patch.object(follow.refresh_service, 'start_refresh', lambda url, title: {'id': 1}),
                patch.object(
                    follow.refresh_service, 'refresh_state', lambda rid: {'status': RefreshStatus.ERROR, 'error': error}
                ),
            ):
                self.sched.clock = lambda: self.now
                self.sched.run_once(self.now)

    def test_alert_after_several_abandoned_cycles_then_cleared(self):
        a = self.URLS[0]
        self.follow_urls(a)
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'marker'})
        self.run_failing_cycle()
        self.assertNotIn(a, self.sched.alerts)  # un seul cycle abandonné : pas encore d'alerte
        self.assertEqual(self.sched.abandoned[a], 1)
        with db.connect() as c:
            db.mark_checked(c, a, self.now - 7 * self.HOUR)  # de nouveau due
        self.run_failing_cycle('Cloudflare')
        self.assertIn('depuis 2 cycles (6 tentatives) : Cloudflare', self.sched.alerts[a])
        notes = [e.data for e in bus.replay_since(marker.id) if e.event == EventType.FOLLOW_NOTE]
        self.assertEqual([n['url'] for n in notes], [a])
        with patch.object(follow, 'scheduler', self.sched):
            series = follow.status()['series']
        self.assertEqual([x['alert'] for x in series if x['url'] == a], [self.sched.alerts[a]])
        # Un succès efface l'alerte et le compteur, et le dit.
        with db.connect() as c:
            db.mark_checked(c, a, self.now - 7 * self.HOUR)
        self.sched.next_at = 0
        self.run_with(RefreshStatus.DONE)
        self.assertNotIn(a, self.sched.alerts)
        self.assertNotIn(a, self.sched.abandoned)
        notes = [e.data for e in bus.replay_since(marker.id) if e.event == EventType.FOLLOW_NOTE]
        self.assertEqual(notes[-1]['message'], 'La vérification fonctionne de nouveau.')

    def test_unfollowing_clears_alert_state(self):
        a = self.URLS[0]
        self.sched.alerts[a] = 'x'
        self.sched.abandoned[a] = 5
        follow.scheduler.alerts[a] = 'x'
        follow.scheduler.abandoned[a] = 5
        follow.set_follow(follow.FollowIn(url=a, follow=False))
        self.assertNotIn(a, follow.scheduler.alerts)
        self.assertNotIn(a, follow.scheduler.abandoned)

    def test_cancelled_refresh_is_retried_later(self):
        a = self.URLS[0]
        self.follow_urls(a)
        self.run_with(RefreshStatus.CANCELLED)
        self.assertIsNone(self.last_check(a))
        self.assertNotIn(a, self.sched.failures)
        self.assertGreater(self.sched.retry_at[a], 0)

    def test_spacing_between_two_checks(self):
        a, b, _ = self.URLS
        self.follow_urls(a, b)
        self.sched.spacing = 120
        self.assertEqual(self.run_with(RefreshStatus.DONE)[0], a)
        self.assertIsNone(self.run_with(RefreshStatus.DONE)[0])  # trop tôt pour la suivante

    def test_scheduler_thread_stops_promptly(self):
        sched = follow.Scheduler(startup_delay=60)
        sched.start()
        started = time.time()
        sched.stop()
        self.assertLess(time.time() - started, 2)
        self.assertFalse(sched.thread)


class FollowApi(unittest.TestCase):
    URL = 'https://mangas-origines.fr/oeuvre/api-suivi/'

    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        library.save_series(cls.URL, 'api-suivi', 'API suivi', {'chapters': ['1', '2']})

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        with db.connect() as c:
            c.execute('UPDATE series SET follow=0,auto_download=0')
            c.execute("DELETE FROM settings WHERE key LIKE 'follow_%'")
        follow.scheduler.forced = False

    def put_follow(self, **body):
        return self.c.put('/api/series/follow', json={'url': self.URL, **body})

    def test_follow_a_series_and_see_it_in_its_detail(self):
        r = self.put_follow(follow=True, auto_download=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'ok': True, 'url': self.URL, 'follow': True, 'auto_download': True})
        detail = self.c.get('/api/series/detail', params={'url': self.URL}).json()
        self.assertEqual((detail['follow'], detail['auto_download']), (True, True))
        self.assertEqual([x['url'] for x in self.c.get('/api/follow').json()['series']], [self.URL])
        # Ne plus suivre coupe aussi le téléchargement automatique, même demandé.
        r = self.put_follow(follow=False, auto_download=True)
        self.assertEqual((r.json()['follow'], r.json()['auto_download']), (False, False))
        self.assertEqual(self.c.get('/api/follow').json()['series'], [])

    def test_follow_unknown_series_is_404(self):
        r = self.c.put('/api/series/follow', json={'url': 'https://mangas-origines.fr/oeuvre/inconnue/', 'follow': True})
        self.assertEqual(r.status_code, 404)

    def test_status_shape_and_next_check(self):
        self.put_follow(follow=True)
        d = self.c.get('/api/follow').json()
        self.assertEqual(d['settings'], {'enabled': True, 'interval_hours': 6.0, 'quiet': '', 'max_chapters': 20})
        self.assertTrue(d['running'])
        self.assertIsNone(d['next_check'])  # jamais vérifiée : à vérifier dès que possible
        with db.connect() as c:
            db.mark_checked(c, self.URL, 1000.0)
        d = self.c.get('/api/follow').json()
        self.assertEqual(d['series'][0]['next_check'], 1000.0 + 6 * 3600)
        self.assertEqual(d['next_check'], 1000.0 + 6 * 3600)

    def test_settings_partial_update_and_validation(self):
        r = self.c.put('/api/follow/settings', json={'interval_hours': 12, 'quiet': '23-7'})
        self.assertEqual(r.json(), {'enabled': True, 'interval_hours': 12.0, 'quiet': '23-7', 'max_chapters': 20})
        r = self.c.put('/api/follow/settings', json={'enabled': False})  # le reste est conservé
        self.assertEqual(r.json(), {'enabled': False, 'interval_hours': 12.0, 'quiet': '23-7', 'max_chapters': 20})
        self.assertFalse(self.c.get('/api/follow').json()['running'])
        r = self.c.put('/api/follow/settings', json={'quiet': ''})
        self.assertEqual(r.json()['quiet'], '')
        self.assertEqual(self.c.put('/api/follow/settings', json={'quiet': '8-8'}).status_code, 400)
        self.assertEqual(self.c.put('/api/follow/settings', json={'quiet': 'abc'}).status_code, 400)
        self.assertEqual(self.c.put('/api/follow/settings', json={'interval_hours': 0.5}).status_code, 422)
        self.assertEqual(self.c.put('/api/follow/settings', json={'interval_hours': 500}).status_code, 422)
        self.assertEqual(self.c.get('/api/follow').json()['settings']['interval_hours'], 12.0)  # rien n'a été écrit

    def test_run_now_marks_everything_due(self):
        self.put_follow(follow=True)
        with db.connect() as c:
            db.mark_checked(c, self.URL, time.time())
        self.c.put('/api/follow/settings', json={'enabled': False})
        self.assertEqual(self.c.post('/api/follow/run').status_code, 409)
        self.c.put('/api/follow/settings', json={'enabled': True})
        r = self.c.post('/api/follow/run')
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()['series'][0]['last_check'])
        self.assertTrue(follow.scheduler.forced)

    def test_forced_run_ignores_quiet_hours(self):
        sched = follow.Scheduler(startup_delay=0, spacing=0, poll=0)
        with db.connect() as c:
            db.set_follow(c, self.URL, True)
            db.save_setting(c, 'follow_quiet', '0-23')
        noon = 1_000_000.0 + 12 * 3600
        with (
            patch.object(follow.refresh_service, 'start_refresh', lambda url, title: {'id': 1}),
            patch.object(follow.refresh_service, 'refresh_state', lambda rid: {'status': RefreshStatus.DONE}),
        ):
            self.assertIsNone(sched.run_once(noon))
            sched.forced = True
            sched.clock = lambda: noon
            self.assertEqual(sched.run_once(noon), self.URL)
            self.assertIsNone(sched.run_once(noon))  # plus rien de dû : le mode forcé s'éteint
            self.assertFalse(sched.forced)


class AutoDownload(unittest.TestCase):
    URL = 'https://mangas-origines.fr/oeuvre/auto-dl/'

    @classmethod
    def setUpClass(cls):
        db.init()

    def setUp(self):
        with db.connect() as c:
            db.save_chapters(c, self.URL, 'auto-dl', 'Auto DL', ['1', '2', '3'], None, None)
            c.execute('UPDATE series SET follow=0,auto_download=0,group_id=NULL WHERE url=?', (self.URL,))
            c.execute("DELETE FROM prefs WHERE url IN (?, '*')", (self.URL,))
        follow.NOTES.clear()

    def enable(self, auto=True):
        with db.connect() as c:
            db.set_follow(c, self.URL, True, auto_download=auto)

    def run_hook(self, added, create=None):
        calls = []

        def fake(body):
            calls.append(body)
            if create:
                raise create
            return {'id': 1}

        with patch.object(follow.jobs_service, 'create_job', fake):
            follow.auto_download(self.URL, added)
        return calls

    def test_hook_is_registered_on_refresh(self):
        self.assertIn(follow.auto_download, follow.refresh_service.after_save)

    def test_nothing_when_not_followed_or_not_automatic_or_nothing_new(self):
        self.assertEqual(self.run_hook(['4']), [])
        self.enable(auto=False)
        self.assertEqual(self.run_hook(['4']), [])
        self.enable()
        self.assertEqual(self.run_hook([]), [])
        self.assertEqual(follow.NOTES, {})

    def test_new_chapters_use_default_then_saved_preferences(self):
        self.enable()
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'marker'})
        (call,) = self.run_hook(['4', '5'])
        self.assertEqual((call.url, call.group, call.chapters), (self.URL, None, ['4', '5']))
        self.assertEqual((call.format, call.lecture, call.grouping), ('cbz', 'webtoon', 'chapitre'))
        self.assertIn('2 nouveaux chapitres envoyés', follow.NOTES[self.URL])
        notes = [e for e in bus.replay_since(marker.id) if e.event == EventType.FOLLOW_NOTE]
        self.assertEqual(len(notes), 1)
        with db.connect() as c:
            db.save_prefs(c, '*', 'manga', 'pdf', 'lots', 5)
        (call,) = self.run_hook(['6'])
        self.assertEqual((call.format, call.lecture, call.grouping, call.size), ('pdf', 'manga', 'lots', 5))
        with db.connect() as c:
            db.save_prefs(c, self.URL, 'webtoon', 'cbz', 'chapitre', 10)  # la série prime sur le dernier choix
        (call,) = self.run_hook(['7'])
        self.assertEqual((call.format, call.lecture), ('cbz', 'webtoon'))

    def test_too_many_chapters_download_nothing(self):
        self.enable()
        many = [str(i) for i in range(10, 10 + follow.DEFAULT_MAX_CHAPTERS + 1)]
        self.assertEqual(self.run_hook(many), [])
        self.assertIn('trop pour un téléchargement automatique', follow.NOTES[self.URL])
        self.assertEqual(len(self.run_hook(many[:-1])), 1)  # pile à la limite : accepté

    def test_cap_is_a_setting_and_is_clamped(self):
        self.enable()
        with db.connect() as c:
            db.save_setting(c, 'follow_max_chapters', '3')
        self.assertEqual(self.run_hook(['4', '5', '6', '7']), [])
        self.assertIn('limite 3', follow.NOTES[self.URL])
        self.assertEqual(len(self.run_hook(['4', '5', '6'])), 1)
        for raw, expected in (('0', 1), ('9999', 200), ('abc', 20)):
            with db.connect() as c:
                db.save_setting(c, 'follow_max_chapters', raw)
            self.assertEqual(follow.load_config().max_chapters, expected)
        with db.connect() as c:
            c.execute("DELETE FROM settings WHERE key='follow_max_chapters'")

    def test_series_in_a_group_goes_through_the_group(self):
        self.enable()
        with db.connect() as c:
            c.execute('UPDATE series SET group_id=7 WHERE url=?', (self.URL,))
        (call,) = self.run_hook(['4'])
        self.assertEqual((call.group, call.url), (7, None))

    def test_refused_job_becomes_a_note(self):
        self.enable()
        self.run_hook(['4'], create=ConflictError('Rien à télécharger : déjà dans une tâche active.'))
        self.assertIn('Téléchargement automatique ignoré : Rien à télécharger', follow.NOTES[self.URL])

    def test_note_is_in_the_status(self):
        self.enable()
        follow.NOTES[self.URL] = 'bonjour'
        self.assertEqual([x['note'] for x in follow.status()['series'] if x['url'] == self.URL], ['bonjour'])


class AutoDownloadEndToEnd(unittest.TestCase):
    """Actualisation réelle (faux lookup) d'une série suivie : les chapitres ajoutés partent en téléchargement."""

    URL = 'https://mangas-origines.fr/oeuvre/auto-bout-en-bout/'

    @classmethod
    def setUpClass(cls):
        cls.old_lookup = lookup_service.LOOKUP
        cls.old_script = os.environ.get('MANGA_SCRIPT')
        fakes = Path(__file__).parent / 'fakes'
        lookup_service.LOOKUP = fakes / 'fake_lookup.py'
        os.environ['MANGA_SCRIPT'] = str(fakes / 'fake_script.py')
        os.environ['FAKE_MODE'] = 'ok'
        os.environ['FAKE_LOOKUP'] = 'ok'
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        lookup_service.LOOKUP = cls.old_lookup
        if cls.old_script is None:
            os.environ.pop('MANGA_SCRIPT', None)
        else:
            os.environ['MANGA_SCRIPT'] = cls.old_script

    def refresh_and_wait(self):
        follow.refresh_service.FAILS.clear()
        rid = self.c.post('/api/series/refresh', json={'url': self.URL}).json()['id']
        end = time.time() + 10
        while time.time() < end:
            if self.c.get(f'/api/series/refresh/{rid}').json()['status'] != RefreshStatus.RUNNING:
                break
            time.sleep(0.05)
        return self.c.get(f'/api/series/refresh/{rid}').json()['status']

    def jobs(self):
        return [j for j in self.c.get('/api/jobs').json() if j['url'] == self.URL]

    def test_refresh_of_an_automatic_series_downloads_only_the_new_chapters(self):
        library.save_series(self.URL, 'auto-bout-en-bout', 'Bout en bout', {'chapters': [str(i) for i in range(1, 16)]})
        # Suivie sans téléchargement automatique : le même diff ne déclenche rien.
        self.c.put('/api/series/follow', json={'url': self.URL, 'follow': True, 'auto_download': False})
        self.assertEqual(self.refresh_and_wait(), RefreshStatus.DONE)
        self.assertEqual(self.jobs(), [])
        # Retour à 15 chapitres, téléchargement automatique activé : 16 à 20 sont pris.
        with db.connect() as c:
            c.execute('UPDATE series SET chapters=? WHERE url=?', (json.dumps([str(i) for i in range(1, 16)]), self.URL))
        self.c.put('/api/series/follow', json={'url': self.URL, 'follow': True, 'auto_download': True})
        self.assertEqual(self.refresh_and_wait(), RefreshStatus.DONE)
        (job,) = self.jobs()
        self.assertEqual(job['selection'], '16,17,18,19,20')
        # Une actualisation sans nouveauté ne crée pas de seconde tâche.
        self.assertEqual(self.refresh_and_wait(), RefreshStatus.DONE)
        self.assertEqual(len(self.jobs()), 1)


if __name__ == '__main__':
    unittest.main()
