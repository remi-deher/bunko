"""Erreurs des sites typées (`bunko.http`) : le téléchargement décide sur le type, jamais sur le texte du message."""

import io
import os
import re
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from bunko import http
from bunko.download.pages import save_pages


def refused(code):
    class Opener:
        def open(self, request, timeout=0):
            raise HTTPError(request.full_url, code, 'refus', Message(), io.BytesIO())

    return Opener()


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


if __name__ == '__main__':
    unittest.main()
