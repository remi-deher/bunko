"""Retrait d'une série : les services branchés (suivi, actualisation, lecteur) oublient ce qu'ils gardaient pour elle."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import db
from bunko.errors import ConflictError
from bunko.services import follow, library, reader, refresh

URL = 'https://mangas-origines.fr/oeuvre/retrait/'


class SeriesRemoval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    def setUp(self):
        with db.connect() as c:
            db.save_chapters(c, URL, 'retrait', 'Retrait', ['1'], None, None)

    def test_services_are_plugged_in_without_the_library_knowing_them(self):
        self.assertIn(refresh._refuse_if_refreshing, library.removal_checks)
        for hook in (refresh._forget, follow._forget_series, reader._release_files):
            self.assertIn(hook, library.series_removing)

    def test_removal_forgets_follow_and_refresh_state(self):
        follow.NOTES[URL] = 'note'
        follow.scheduler.alerts[URL] = 'alerte'
        follow.scheduler.failures[URL] = 2
        refresh.FAILS[URL] = (3, time.time())
        library.delete_series(URL)
        self.assertNotIn(URL, follow.NOTES)
        self.assertNotIn(URL, follow.scheduler.alerts)
        self.assertNotIn(URL, follow.scheduler.failures)
        self.assertNotIn(URL, refresh.FAILS)

    def test_removal_is_refused_while_refreshing(self):
        rid = max(refresh.REFRESH, default=0) + 1
        refresh.REFRESH[rid] = {'url': URL, 'alive': True, 'cancelled': False}
        try:
            with self.assertRaises(ConflictError):
                library.delete_series(URL)
        finally:
            refresh.REFRESH.pop(rid)
        library.delete_series(URL)  # l'actualisation terminée, le retrait passe


if __name__ == '__main__':
    unittest.main()
