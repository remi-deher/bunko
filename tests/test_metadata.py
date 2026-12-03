"""Métadonnées ComicInfo, rangement pour lecteur externe et report des retouches sur les livres existants."""

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())

from fastapi.testclient import TestClient

from bunko import comicinfo, config, db
from bunko.api.app import create_app
from bunko.auth import AuthConfig
from bunko.contracts import LibraryLayout
from bunko.download.books import make_cbz
from bunko.download.selection import book_stem, grouped_name, is_grouped_stem, stem_key
from bunko.services import jobs, libraries, library, metadata

URL = 'https://mangas-origines.fr/oeuvre/meta-serie/'
OTHER = 'https://mangas-origines.fr/oeuvre/meta-homonyme/'


def info(path: Path) -> ET.Element:
    with zipfile.ZipFile(path) as z:
        return ET.fromstring(z.read('ComicInfo.xml'))


class Naming(unittest.TestCase):
    def test_reader_names_round_trip(self):
        for label, key in (('chapitre-012', '12'), ('chapitre-010-5', '10.5'), ('volume-003', '10003')):
            stem = book_stem(label, 'Ma série - 2')
            self.assertEqual(stem_key(stem, 'Ma série - 2'), key)
            self.assertFalse(is_grouped_stem(stem, 'Ma série - 2'))
        self.assertEqual(book_stem('chapitre-010-5', 'X'), 'X - ch. 010.5')
        self.assertEqual(book_stem('chapitre-012'), 'chapitre-012')

    def test_reader_grouped_names(self):
        for chapters in ([Decimal('1'), Decimal('2.5')], [Decimal(10001), Decimal(10003)]):
            name = grouped_name(chapters, 'X')
            self.assertTrue(is_grouped_stem(name, 'X'), name)
            self.assertIsNone(stem_key(name, 'X'))

    def test_folder_name_is_safe(self):
        self.assertEqual(libraries.folder_name('Re:Zero / "Arc" 1?'), 'Re Zero Arc 1')
        self.assertEqual(libraries.folder_name('...'), 'Série')
        self.assertLessEqual(len(libraries.folder_name('é' * 400).encode()), libraries.MAX_FOLDER_BYTES)


class ComicInfo(unittest.TestCase):
    def test_priority_and_volume(self):
        fields = comicinfo.merge(
            comicinfo.defaults('Titre', ['10003']), {'Writer': 'A', 'Series': 'Autre'}, {'Writer': 'B', 'Title': ''}
        )
        self.assertEqual(fields, {'Series': 'Autre', 'LanguageISO': 'fr', 'Volume': '3', 'Title': 'Volume 3', 'Writer': 'B'})

    def test_only_xml_characters_are_kept(self):
        value = 'a\t\x0b\x1f\ud800\udfff\ufffe\uffffé\ufffd\U0001f600'
        self.assertEqual(comicinfo.clean({'Series': value}, comicinfo.SERIES_FIELDS), {'Series': 'a\té\ufffd\U0001f600'})

    def test_forbidden_characters_are_removed(self):
        root = ET.fromstring(comicinfo.build(comicinfo.clean({'Series': 'a\x00<b>'}, comicinfo.SERIES_FIELDS), 2, 'manga'))
        self.assertEqual(
            (root.findtext('Series'), root.findtext('PageCount'), root.findtext('Manga')), ('a<b>', '2', 'YesAndRightToLeft')
        )


class Metadata(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        patches = [
            mock.patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(self.tmp / 'defaut'), 'BUNKO_LIBRARY_ROOTS': str(self.tmp)}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        db.init()
        self.addCleanup(self._forget)
        self.lib = libraries.create_library('Komga', str(self.tmp / 'komga'), LibraryLayout.READER)
        library.save_series(URL, 'meta-serie', 'Méta : série', {'chapters': ['1', '2']})
        libraries.assign_series(URL, self.lib['id'])

    def _forget(self):
        with db.connect() as c:
            for url, slug in ((URL, 'meta-serie'), (OTHER, 'meta-homonyme')):
                db.delete_series_records(c, url, slug)
            c.execute('DELETE FROM libraries WHERE is_default=0')

    def _book(self) -> Path:
        paths = libraries.series_paths(URL)
        paths.books.mkdir(parents=True, exist_ok=True)
        page = self.tmp / 'page.png'
        page.write_bytes(b'x')
        target = paths.books / f'{book_stem("chapitre-001", paths.prefix)}.cbz'
        make_cbz(target, [page], 'manga', [(0, 'Chapitre 1')])
        return target

    def test_reader_layout_paths_and_job_arguments(self):
        paths = libraries.series_paths(URL)
        self.assertEqual(paths.books, self.tmp / 'komga' / 'Méta série')
        self.assertTrue(paths.images.is_relative_to(config.DATA))
        self.assertIn('--nom-livres', jobs._folder_args(URL))

    def test_same_title_gets_its_own_folder(self):
        library.save_series(OTHER, 'meta-homonyme', 'Méta : série', {'chapters': ['1']})
        libraries.assign_series(OTHER, self.lib['id'])
        self.assertEqual(libraries.series_paths(OTHER).prefix, 'Méta série [Mangas Origines]')

    def test_books_are_listed_edited_and_applied(self):
        target = self._book()
        self.assertEqual(library.list_books(URL)[0]['chapters'], ['1'])
        metadata.save_series(URL, {'Writer': 'Auteur', 'Summary': ''})
        metadata.save_book(URL, target.stem, {'Title': 'Début'})
        self.assertIsNone(info(target).findtext('Writer'))  # enregistrer ne touche pas aux fichiers
        self.assertIn('<Writer>Auteur</Writer>', metadata.preview(URL, target.stem, {'Writer': 'Auteur'}, {})['xml'])
        mode = target.stat().st_mode
        self.assertEqual(metadata.apply(URL), {'updated': 1, 'failed': []})
        root = info(target)
        self.assertEqual(
            [root.findtext(t) for t in ('Series', 'Number', 'Writer', 'Title', 'Manga', 'PageCount')],
            ['Méta : série', '1', 'Auteur', 'Début', 'YesAndRightToLeft', '1'],
        )
        self.assertEqual(root.find('Pages/Page').get('Bookmark'), 'Chapitre 1')
        self.assertEqual(target.stat().st_mode, mode)
        with zipfile.ZipFile(target) as z:
            self.assertEqual(sorted(z.namelist()), ['0001.png', 'ComicInfo.xml'])

    def test_removing_files_keeps_the_library_folder(self):
        self._book()
        library.delete_series(URL, delete_files=True)
        self.assertTrue((self.tmp / 'komga').is_dir())
        self.assertFalse((self.tmp / 'komga' / 'Méta série').exists())

    def test_api_validates_fields(self):
        self._book()
        with TestClient(create_app(AuthConfig(enabled=False))) as client:
            self.assertEqual(client.get('/api/metadata', params={'url': URL}).json()['books'][0]['pages'], 1)
            bad = client.put('/api/metadata/series', json={'url': URL, 'fields': {'LanguageISO': 'français'}})
            self.assertEqual(bad.status_code, 422)
            missing = client.put('/api/metadata/book', json={'url': URL, 'name': 'absent', 'fields': {}})
            self.assertEqual(missing.status_code, 404)


if __name__ == '__main__':
    unittest.main()
