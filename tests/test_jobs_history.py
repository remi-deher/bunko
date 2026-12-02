"""Historique des téléchargements regroupé par série : ordre, pagination, tâches actives exclues, tâches d'une série."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from fastapi.testclient import TestClient

from bunko import db
from bunko.api.app import app
from bunko.contracts import JobStatus

OLD = 'https://mangas-origines.fr/oeuvre/historique-ancienne/'
NEW = 'https://mangas-origines.fr/oeuvre/historique-recente/'
BUSY = 'https://mangas-origines.fr/oeuvre/historique-en-cours/'


def add_job(c, url, status, selection='1'):
    job = db.insert_job(c, url, selection, 'cbz', 'manga', 'chapitre', 0)
    db.set_job_status(c, job, status)
    return job


class JobHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()
        cls.before = cls.c.get('/api/jobs/history').json()['total']
        with db.connect() as c:
            db.add_series_stub(c, OLD, 'historique-ancienne', 'Ancienne')
            cls.old_first = add_job(c, OLD, JobStatus.DONE)
            add_job(c, NEW, JobStatus.ERROR)
            cls.old_last = add_job(c, OLD, JobStatus.CANCELLED, '2,3')  # OLD redevient la plus récente
            add_job(c, BUSY, JobStatus.RUNNING)  # en cours : pas dans l'historique
            add_job(c, NEW, JobStatus.PENDING)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def test_grouped_by_series_most_recent_first(self):
        d = self.c.get('/api/jobs/history').json()
        self.assertEqual(d['total'], self.before + 2)
        first, second = d['items'][:2]
        self.assertEqual((first['url'], second['url']), (OLD, NEW))
        self.assertEqual(
            (first['title'], first['count'], first['errors'], first['last_status']), ('Ancienne', 2, 0, JobStatus.CANCELLED)
        )
        self.assertEqual((second['title'], second['count'], second['errors']), (NEW, 1, 1))  # sans fiche : l'adresse
        self.assertNotIn(BUSY, [x['url'] for x in d['items']])

    def test_pagination(self):
        page = self.c.get('/api/jobs/history', params={'offset': 1, 'limit': 1}).json()
        self.assertEqual(([x['url'] for x in page['items']], page['offset']), ([NEW], 1))
        self.assertEqual(self.c.get('/api/jobs/history', params={'limit': 0}).status_code, 422)
        self.assertEqual(self.c.get('/api/jobs/history', params={'offset': -1}).status_code, 422)

    def test_jobs_of_one_series_newest_first(self):
        rows = self.c.get('/api/jobs/history/series', params={'url': OLD}).json()
        self.assertEqual([r['id'] for r in rows], [self.old_last, self.old_first])
        self.assertEqual((rows[0]['title'], rows[0]['chapter_count']), ('Ancienne', 2))
        self.assertEqual(self.c.get('/api/jobs/history/series', params={'url': BUSY}).json(), [])


if __name__ == '__main__':
    unittest.main()
