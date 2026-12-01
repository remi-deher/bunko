"""Recréer un livre : nombre de planches d'un CBZ, option `replace` des tâches et passage de `--remplacer` au script."""

import json
import os
import queue
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import db, sources
from bunko.contracts import JobIn
from bunko.errors import InvalidInputError
from bunko.services import jobs, library

URL = 'https://mangas-origines.fr/oeuvre/demo/'


def write_cbz(path: Path, names: list[str]) -> None:
    with zipfile.ZipFile(path, 'w') as z:
        for name in names:
            z.writestr(name, b'x')


class RecreateBooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved_db = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved_db)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        env = patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(Path(self.tmp.name) / 'lib')})
        env.start()
        self.addCleanup(env.stop)
        db.init()
        # Le démarrage de l'application (autre test) lance un thread qui vide la file globale : il volerait nos tâches.
        queue_patch = patch.object(jobs, 'QUEUE', queue.Queue())
        queue_patch.start()
        self.addCleanup(queue_patch.stop)
        library._scan_book_files.cache_clear()
        with db.connect() as c:
            db.save_chapters(c, URL, 'demo', 'Demo', ['1', '2', '3', '4'], None, None)
        self.books = sources.for_slug('demo').books_dir('demo')
        self.books.mkdir(parents=True)

    def by_name(self):
        return {b['name']: b for b in library.list_books(URL)}

    def test_chapter_books_report_their_page_count(self):
        write_cbz(self.books / 'chapitre-001.cbz', ['001.jpg'])
        write_cbz(self.books / 'chapitre-002.cbz', ['001.jpg', '002.webp', '003.png'])
        write_cbz(self.books / 'chapitre-003.cbz', ['ComicInfo.xml', '001.jpg', 'dossier/'])
        (self.books / 'chapitre-004.cbz').write_bytes(b'pas un zip')
        (self.books / 'chapitre-005.pdf').write_bytes(b'%PDF')
        books = self.by_name()
        self.assertEqual(books['chapitre-001']['pages'], 1)
        self.assertEqual(books['chapitre-002']['pages'], 3)
        self.assertEqual(books['chapitre-003']['pages'], 1)  # ni ComicInfo.xml ni dossier
        self.assertIsNone(books['chapitre-004']['pages'])  # illisible
        self.assertNotIn('pages', books['chapitre-005'])  # PDF seul : pas de décompte

    def test_page_count_follows_a_rewritten_file(self):
        path = self.books / 'chapitre-001.cbz'
        write_cbz(path, ['001.jpg'])
        self.assertEqual(self.by_name()['chapitre-001']['pages'], 1)
        write_cbz(path, [f'{i:03d}.jpg' for i in range(1, 54)])
        os.utime(path, ns=(1, 2_000_000_000_000_000_000))  # mtime différent même sur un système de fichiers à gros pas
        library._scan_book_files.cache_clear()
        self.assertEqual(self.by_name()['chapitre-001']['pages'], 53)

    def run_job(self, **options):
        argv_file = Path(self.tmp.name) / 'argv.json'
        script = Path(self.tmp.name) / 'fake.py'
        script.write_text(f'#!/usr/bin/env python3\nimport json, sys\njson.dump(sys.argv[1:], open({str(argv_file)!r}, "w"))\n')
        script.chmod(0o755)
        job = jobs.create_job(JobIn(url=URL, chapters=['1'], **options))['id']
        with patch.dict(os.environ, {'MANGA_SCRIPT': str(script)}):
            jobs._run(job)
        return job, json.loads(argv_file.read_text())

    def test_replace_job_passes_remplacer_to_the_script(self):
        job, argv = self.run_job(replace=True)
        self.assertIn('--remplacer', argv)
        with db.connect() as c:
            self.assertEqual(db.get_job(c, job)['replace'], 1)

    def test_ordinary_job_never_replaces(self):
        job, argv = self.run_job()
        self.assertNotIn('--remplacer', argv)
        with db.connect() as c:
            self.assertEqual(db.get_job(c, job)['replace'], 0)

    def test_retry_keeps_the_replace_option(self):
        job, _ = self.run_job(replace=True)
        with db.connect() as c:
            c.execute("UPDATE jobs SET status='erreur' WHERE id=?", (job,))
        again = jobs.retry_job(job)['id']
        with db.connect() as c:
            self.assertEqual(db.get_job(c, again)['replace'], 1)

    def test_replace_is_refused_for_groups(self):
        with self.assertRaises(InvalidInputError):
            jobs.create_job(JobIn(group=1, chapters=['1'], replace=True))


if __name__ == '__main__':
    unittest.main()
