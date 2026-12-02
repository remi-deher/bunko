"""Erreurs des sites typées (`bunko.http`) : le téléchargement décide sur le type, jamais sur le texte du message."""

import io
import os
import re
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from bunko import db as database
from bunko import http
from bunko.download.pages import save_pages


def refused(code):
    class Opener:
        def open(self, request, timeout=0):
            raise HTTPError(request.full_url, code, 'refus', Message(), io.BytesIO())

    return Opener()


def scripted(*steps):
    """Opener qui rejoue `steps` : un code HTTP (avec en-têtes éventuels) lève HTTPError, `bytes` répond normalement."""
    queue = list(steps)
    calls = []

    class Opener:
        def open(self, request, timeout=0):
            calls.append(request.full_url)
            step = queue.pop(0)
            if isinstance(step, bytes):
                response = MagicMock()
                response.__enter__.return_value = response
                response.headers.get.return_value = None
                response.headers.get_content_type.return_value = 'text/html'
                response.read.return_value = step
                return response
            code, *rest = step if isinstance(step, tuple) else (step,)
            headers = Message()
            for key, value in (rest[0] if rest else {}).items():
                headers[key] = value
            raise HTTPError(request.full_url, code, 'err', headers, io.BytesIO())

    opener = Opener()
    opener.calls = calls
    return opener


class FetchErrors(unittest.TestCase):
    def fetch_with(self, code):
        with patch.object(http, 'build_opener', return_value=refused(code)), patch.object(http, '_validate_public_url'):
            http.fetch('https://site.example/x', retries=1)

    def test_status_codes_become_types_and_stay_runtime_errors(self):
        for code, kind in ((403, http.AccessDenied), (404, http.RemoteNotFound), (410, http.FetchError)):
            with self.assertRaises(kind) as ctx:
                self.fetch_with(code)
            self.assertIsInstance(ctx.exception, RuntimeError)  # les appelants qui attrapent RuntimeError restent valables

    def test_caused_by_follows_wrapped_errors(self):
        try:
            try:
                raise http.AccessDenied('refus')
            except RuntimeError as inner:
                raise RuntimeError('page 2/10 : refus') from inner
        except RuntimeError as outer:
            self.assertTrue(http.caused_by(outer, http.AccessDenied))
            self.assertFalse(http.caused_by(outer, http.RemoteNotFound))
        self.assertFalse(http.caused_by(RuntimeError('accès refusé (HTTP 403)'), http.AccessDenied))  # le texte ne suffit pas

    def test_a_refusal_is_never_ignored_but_a_broken_image_can_be(self):
        folder = Path(tempfile.mkdtemp())

        def read(kind):
            def reader(page):
                raise kind('échec')

            return reader

        with self.assertRaises(RuntimeError), patch('sys.stdout', io.StringIO()):
            save_pages(folder / 'a', ['p1'], read(http.AccessDenied), ignore_error=True)
        with patch('sys.stdout', io.StringIO()), patch('sys.stderr', io.StringIO()), self.assertRaises(RuntimeError) as ctx:
            save_pages(folder / 'b', ['p1'], read(http.FetchError), ignore_error=True)
        self.assertIn('aucune image valide', str(ctx.exception))  # ignorée, puis plus aucune image : pas de livre

    def test_no_decision_is_taken_on_the_text_of_an_http_error(self):
        for path in (ROOT / 'src' / 'bunko').rglob('*.py'):
            if path.name == 'http.py':
                continue
            text = path.read_text(encoding='utf-8')
            self.assertIsNone(re.search(r"""['"]HTTP \d{3}['"]\s+(?:not\s+)?in\s""", text), path.name)


class FetchRetries(unittest.TestCase):
    def run_fetch(self, *steps, retries=3):
        opener = scripted(*steps)
        with (
            patch.object(http, 'build_opener', return_value=opener),
            patch.object(http, '_validate_public_url'),
            patch.object(http.time, 'sleep') as sleep,
        ):
            try:
                result = http.fetch('https://site.example/x', retries=retries)
            except http.FetchError as exc:
                result = exc
        return result, opener.calls, [c.args[0] for c in sleep.call_args_list]

    def test_retry_after_seconds_and_dates(self):
        self.assertEqual(http.retry_after_seconds('7'), 7)
        self.assertEqual(http.retry_after_seconds('99999'), http.MAX_RETRY_AFTER)  # plafonné
        self.assertEqual(http.retry_after_seconds('Wed, 21 Oct 2015 07:28:30 GMT', now=1445412510 - 10), 10)
        self.assertEqual(http.retry_after_seconds('Wed, 21 Oct 2015 07:28:00 GMT', now=1445412510 + 100), 0)  # déjà passée
        self.assertIsNone(http.retry_after_seconds('bientôt'))
        self.assertIsNone(http.retry_after_seconds(None))

    def test_retry_after_is_honored_on_429(self):
        result, calls, sleeps = self.run_fetch((429, {'Retry-After': '60'}), b'ok')
        self.assertEqual(result, (b'ok', 'text/html'))
        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(sleeps[0], 60)

    def test_backoff_has_jitter_and_grows(self):
        with patch.object(http.random, 'uniform', side_effect=lambda a, b: b):
            self.assertEqual(http.backoff_delay(0), 2 * 1.25)
        with patch.object(http.random, 'uniform', side_effect=lambda a, b: a):
            self.assertEqual(http.backoff_delay(1), 4 * 0.75)
        delays = {http.backoff_delay(1) for _ in range(20)}
        self.assertGreater(len(delays), 1)
        self.assertTrue(all(3 <= d <= 5 for d in delays))

    def test_a_sporadic_403_is_retried_once(self):
        result, calls, sleeps = self.run_fetch(403, b'ok')
        self.assertEqual(result, (b'ok', 'text/html'))
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(sleeps), 1)

    def test_a_persistent_403_still_aborts_with_access_denied(self):
        result, calls, _ = self.run_fetch(403, 403, b'never')
        self.assertIsInstance(result, http.AccessDenied)
        self.assertEqual(len(calls), 2)  # une seule reprise, pas toute la série d'essais

    def test_404_and_other_client_errors_are_not_retried(self):
        for code, kind in ((404, http.RemoteNotFound), (410, http.FetchError)):
            result, calls, sleeps = self.run_fetch(code, b'ok')
            self.assertIsInstance(result, kind)
            self.assertEqual((len(calls), sleeps), (1, []))


class PersistentCooldown(unittest.TestCase):
    URL = 'https://epsilonsoft.to/serie/persist'

    def setUp(self):
        database.init()
        from bunko.services import refresh

        self.refresh = refresh
        refresh.FAILS.clear()

    def test_failures_live_in_the_database(self):
        import time

        self.refresh.FAILS[self.URL] = (2, time.time())
        with database.connect() as c:  # visible par une autre connexion, donc après un redémarrage
            row = database.get_refresh_failure(c, self.URL)
        self.assertEqual(row['count'], 2)
        self.assertEqual(self.refresh.FAILS.get(self.URL)[0], 2)
        self.assertGreater(self.refresh.cooldown(self.URL), 0)
        self.assertEqual(self.refresh.FAILS.pop(self.URL)[0], 2)
        self.assertNotIn(self.URL, self.refresh.FAILS)
        self.assertEqual(self.refresh.cooldown(self.URL), 0)
        self.assertIsNone(self.refresh.FAILS.pop(self.URL, None))


if __name__ == '__main__':
    unittest.main()
