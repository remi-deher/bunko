"""Bibliothèques : amorçage de la bibliothèque par défaut, résolution des dossiers d'une série, dossiers passés au téléchargeur."""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko import db, sources
from bunko.errors import InvalidInputError
from bunko.services import jobs, libraries, library

URL = 'https://mangas-origines.fr/oeuvre/ma-serie/'


class DefaultLibrary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        env = patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(Path(self.tmp.name) / 'lib')})
        env.start()
        self.addCleanup(env.stop)

    def test_legacy_database_gets_default_library_and_series_are_attached(self):
        legacy = sqlite3.connect(db.DB_PATH)
        legacy.execute(
            'CREATE TABLE series(url TEXT PRIMARY KEY,slug TEXT NOT NULL,title TEXT NOT NULL,chapters TEXT NOT NULL DEFAULT "[]",updated REAL NOT NULL)'
        )
        legacy.execute("INSERT INTO series(url,slug,title,updated) VALUES('https://x/a','a','A',0)")
        legacy.commit()
        legacy.close()
        db.init()
        with db.connect() as c:
            default = db.default_library(c)
            self.assertEqual((default['name'], default['path']), ('Bibliothèque', os.environ['MANGA_LIBRARY_DIR']))
            self.assertEqual(db.get_series(c, 'https://x/a')['library_id'], default['id'])

    def test_init_twice_keeps_a_single_library(self):
        db.init()
        db.init()
        with db.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM libraries').fetchone()[0], 1)

    def test_default_library_follows_manga_library_dir(self):
        db.init()
        other = str(Path(self.tmp.name) / 'ailleurs')
        with patch.dict(os.environ, {'MANGA_LIBRARY_DIR': other}), db.connect() as c:
            db.ensure_schema(c)
            self.assertEqual(db.default_library(c)['path'], other)

    def test_new_series_join_default_library(self):
        db.init()
        with db.connect() as c:
            db.add_series_stub(c, 'https://x/b', 'b', 'B')
            db.save_chapters(c, 'https://x/c', 'c', 'C', ['1'], None, None)
            default = db.default_library(c)['id']
            self.assertEqual([db.get_series(c, u)['library_id'] for u in ('https://x/b', 'https://x/c')], [default, default])


class SeriesFolders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        self.lib = Path(self.tmp.name) / 'lib'
        env = patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(self.lib)})
        env.start()
        self.addCleanup(env.stop)
        db.init()
        with db.connect() as c:
            db.add_series_stub(c, URL, 'ma-serie', 'Ma série')

    def _move_to_second_library(self):
        second = Path(self.tmp.name) / 'seconde'
        with db.connect() as c:
            lid = c.execute("INSERT INTO libraries(name,path,created) VALUES('Seconde',?,0)", (str(second),)).lastrowid
            c.execute('UPDATE series SET library_id=? WHERE url=?', (lid, URL))
        return second

    def test_series_in_default_library_keeps_historical_layout(self):
        self.assertEqual(libraries.root_for_series(URL), self.lib)
        self.assertEqual(library.book_dir(URL), self.lib / 'ma-serie' / 'livres')

    def test_series_in_other_library_uses_its_folder(self):
        second = self._move_to_second_library()
        self.assertEqual(libraries.root_for_series(URL), second)
        self.assertEqual(library.book_dir(URL), second / 'ma-serie' / 'livres')

    def test_unknown_series_falls_back_to_default_library(self):
        self.assertEqual(libraries.root_for_series('https://inconnue/'), self.lib)

    def test_per_series_override_beats_library(self):
        second = self._move_to_second_library()
        with patch.dict(os.environ, {'MANGA_BOOKS_DIR_MA_SERIE': '/srv/anciens-livres'}):
            self.assertEqual(library.book_dir(URL), Path('/srv/anciens-livres'))
            owner = sources.for_slug('ma-serie')
            self.assertEqual(owner.images_dir('ma-serie', second), second / 'ma-serie' / 'images')

    def test_series_paths_gathers_root_images_and_books(self):
        paths = libraries.series_paths(URL)
        self.assertEqual(
            (paths.root, paths.images, paths.books),
            (self.lib, self.lib / 'ma-serie' / 'images', self.lib / 'ma-serie' / 'livres'),
        )
        self.assertEqual(paths.folders, (paths.books, paths.images))
        second = self._move_to_second_library()
        self.assertEqual(libraries.series_paths(URL).books, second / 'ma-serie' / 'livres')
        self.assertEqual(libraries.series_paths(URL, root=self.lib).root, self.lib)  # racine imposée (ligne déjà jointe)
        with self.assertRaises(InvalidInputError):
            libraries.series_paths('https://inconnue.example/x')

    def test_downloader_receives_folders_of_the_series_library(self):
        self.assertEqual(
            jobs._folder_args(URL),
            ['--dossier', str(self.lib / 'ma-serie' / 'images'), '--destination', str(self.lib / 'ma-serie' / 'livres')],
        )
        second = self._move_to_second_library()
        self.assertEqual(
            jobs._folder_args(URL),
            ['--dossier', str(second / 'ma-serie' / 'images'), '--destination', str(second / 'ma-serie' / 'livres')],
        )


if __name__ == '__main__':
    unittest.main()
