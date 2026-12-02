"""Volumes : contrat des sources, clés de volume, fusion par le registre, noms de fichiers, livres et groupes."""

import os
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import db, sources
from bunko.download.selection import chapter_label, label_number
from bunko.naming import VOLUME_BASE, is_volume, unit_title, volume_key, volume_number
from bunko.services import groups, library
from bunko.sources.base import Source
from bunko.sources.contracts import VolumeCapableSource

URL = 'https://mangas-origines.fr/oeuvre/vol-demo/'


class FakeSource(Source):
    id, name, hosts = 'fake-volumes', 'Fake', ('fake.example',)

    def __init__(self, chapters, volumes):
        self.chapters, self.volumes = chapters, volumes

    def discover(self, series_url, pause=0, progress=None, stop=None):
        return self.chapters

    def discover_volumes(self, series_url, pause=0, progress=None):
        return self.volumes


class PlainSource(Source):
    id, name, hosts = 'fake-plain', 'Plain', ('plain.example',)

    def discover(self, series_url, pause=0, progress=None, stop=None):
        return {Decimal(1): 'https://plain.example/1'}


class VolumeKeys(unittest.TestCase):
    def test_a_volume_key_never_meets_a_chapter_number(self):
        self.assertEqual(volume_key(3), Decimal(10003))
        self.assertEqual(volume_key(Decimal('2.5')), Decimal('10002.5'))
        self.assertTrue(is_volume(volume_key(1)) and not is_volume(Decimal('9999.5')))
        self.assertEqual(volume_number(volume_key(Decimal('2.5'))), Decimal('2.5'))

    def test_unit_title(self):
        self.assertEqual(unit_title('12'), 'Chapitre 12')
        self.assertEqual(unit_title(Decimal('12.50')), 'Chapitre 12.5')
        self.assertEqual(unit_title('10003'), 'Volume 3')
        self.assertEqual(unit_title('10002.5'), 'Volume 2.5')

    def test_file_labels_round_trip(self):
        for key, label in (
            ('5', 'chapitre-005'),
            ('10.5', 'chapitre-010-5'),
            ('10003', 'volume-003'),
            ('10002.5', 'volume-002-5'),
        ):
            self.assertEqual(chapter_label(Decimal(key)), label)
            self.assertEqual(label_number(label), key)

    def test_book_names_give_their_key_or_none(self):
        from bunko.download.selection import label_key

        for stem, key in (('chapitre-010-5', '10.5'), ('volume-003', '10003'), ('chapitre-000', '0')):
            self.assertEqual(label_key(stem), key)
        for stem in ('livre-chapitres-001-a-003-abcdef1234', 'chapitre-x', 'volume-3-extra-1'):
            self.assertIsNone(label_key(stem), stem)

    def test_frontend_uses_the_same_base(self):
        text = (Path(__file__).resolve().parent.parent / 'frontend/src/lib/contracts.js').read_text()
        self.assertIn(f'VOLUME_BASE = {VOLUME_BASE}', text)


class RegistryMerge(unittest.TestCase):
    def discover(self, source, url='https://fake.example/serie'):
        with patch('bunko.sources.for_url', return_value=source):
            return sources.discover(url)

    def test_volumes_are_filed_among_chapters_under_their_key(self):
        found = self.discover(FakeSource({Decimal(1): 'c1', Decimal(2): 'c2'}, {Decimal(1): 'v1', Decimal(2): 'v2'}))
        self.assertEqual(found, {Decimal(1): 'c1', Decimal(2): 'c2', Decimal(10001): 'v1', Decimal(10002): 'v2'})

    def test_a_volume_only_series_is_discovered(self):
        self.assertEqual(self.discover(FakeSource({}, {Decimal(1): 'v1'})), {Decimal(10001): 'v1'})

    def test_a_chapter_number_cannot_enter_the_volume_range(self):
        found = self.discover(FakeSource({Decimal(5): 'c5', Decimal(10001): 'intrus'}, {Decimal(1): 'v1'}))
        self.assertEqual(found, {Decimal(5): 'c5', Decimal(10001): 'v1'})

    def test_nothing_at_all_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.discover(FakeSource({}, {}))

    def test_a_source_without_the_contract_is_left_alone(self):
        self.assertEqual(self.discover(PlainSource()), {Decimal(1): 'https://plain.example/1'})

    def test_which_sources_expose_volumes(self):
        exposed = {s.id for s in sources.all() if isinstance(s, VolumeCapableSource)}
        self.assertEqual(exposed, {'sushiscan', 'mangas-origines'})


class VolumesInTheLibrary(unittest.TestCase):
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
        library._scan_book_files.cache_clear()

    def test_volume_books_are_listed_as_units_with_their_key(self):
        with db.connect() as c:
            db.save_chapters(c, URL, 'vol-demo', 'Demo', ['1', '10001', '10002.5'], None, None)
        books = sources.for_slug('vol-demo').books_dir('vol-demo')
        books.mkdir(parents=True)
        for name in ('chapitre-001.cbz', 'volume-001.cbz', 'volume-002-5.cbz'):
            with zipfile.ZipFile(books / name, 'w') as z:
                z.writestr('001.jpg', b'x')
        listed = {b['name']: (b['kind'].value, b['chapters']) for b in library.list_books(URL)}
        self.assertEqual(
            listed,
            {
                'chapitre-001': ('chapitre', ['1']),
                'volume-001': ('chapitre', ['10001']),
                'volume-002-5': ('chapitre', ['10002.5']),
            },
        )

    def test_two_sources_exposing_the_same_volume_are_one_entry_in_a_group(self):
        a, b = URL, 'https://sushiscan.net/catalogue/vol-demo/'
        with db.connect() as c:
            db.save_chapters(c, a, 'vol-demo', 'Demo', ['10001', '10002'], None, None)
            db.save_chapters(c, b, 'sushiscan:vol-demo', 'Demo', ['10002', '10003'], None, None)
            gid = db.create_group(c, 'Demo', a)
            db.assign_group(c, gid, [a, b])
        d = groups.group_detail(gid)
        self.assertEqual(d['chapters'], ['10001', '10002', '10003'])
        self.assertEqual(set(d['by_source']['10002']), {'Mangas Origines', 'Sushi-Scan'})


if __name__ == '__main__':
    unittest.main()
