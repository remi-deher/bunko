"""Moteur de téléchargement : sélection, livres, progression structurée, et un téléchargement complet hors réseau."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from PIL import Image
from bunko import sources
from bunko import db, http
from bunko.download import cli, tracking
from bunko.download.progress import apply_event
from bunko.download.selection import chapter_label, grouped_name, label_number, parse_selection
from bunko.sources.web import HttpSource

BASE = 'https://demo-dl.example'


def png(color):
    out = io.BytesIO()
    Image.new('RGB', (8, 12), color).save(out, 'PNG')
    return out.getvalue()


class Demo(HttpSource):
    id = 'demo-dl'
    name = 'DemoDL'
    hosts = ('demo-dl.example',)
    slug_prefix = 'demodl:'
    order = 90

    def parse_url(self, parsed):
        return (BASE + '/s/x', 'demodl:x') if parsed.path.rstrip('/') == '/s/x' else None

    def discover(self, series_url, pause=0, progress=None, stop=None):
        return {Decimal(n): f'{BASE}/c/{n}' for n in ('1', '2', '10.5')}

    def discover_volumes(self, series_url, pause=0, progress=None):
        return {}  # pas de volumes : `discover` est simulé, la page de la série n'est pas lue

    def chapter_image_urls(self, page, content):
        return [f'{page}/img{i}.png' for i in (1, 2, 3)]


class Selection(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(chapter_label(Decimal('10.5')), 'chapitre-010-5')
        self.assertEqual(label_number('chapitre-010-5'), '10.5')
        self.assertEqual(label_number('chapitre-000'), '0')
        self.assertEqual(label_number(chapter_label(Decimal('7'))), '7')

    def test_parse_selection(self):
        found = {Decimal(x) for x in ('1', '2', '3', '10.5')}
        self.assertEqual(parse_selection('1-2, 10.5', found), [Decimal(1), Decimal(2), Decimal('10.5')])
        for bad in ('x', '3-1', '9', '20-30'):
            with self.assertRaises(ValueError):
                parse_selection(bad, found)

    def test_grouped_name_is_stable_and_distinguishes_selections(self):
        a, b = [Decimal(1), Decimal(2)], [Decimal(1), Decimal(3)]
        self.assertEqual(grouped_name(a), grouped_name(list(a)))
        self.assertNotEqual(grouped_name(a), grouped_name(b))
        self.assertTrue(grouped_name(a).startswith('livre-chapitres-001-a-002-'))

    def test_apply_event(self):
        state = {}
        apply_event(state, {'event': 'chapter', 'chapter': '10.5'})
        apply_event(state, {'event': 'image', 'image': 2, 'images': 5})
        self.assertEqual(state, {'chapter': '10.5', 'started': 1, 'image': 2, 'images': 5})
        apply_event(state, {'event': 'chapter', 'chapter': '11'})
        self.assertEqual((state['started'], state['image'], state['images']), (2, None, None))
        apply_event(state, {'event': 'inconnu'})  # ignoré
        self.assertEqual(state['chapter'], '11')


class FullRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.images, self.books = root / 'images', root / 'livres'
        self.old_fetch = http.fetch
        with db.connect() as c:
            db.ensure_schema(c)
            c.execute("DELETE FROM tracked_chapters WHERE slug='demodl:x'")
            c.execute("DELETE FROM tracked_books WHERE slug='demodl:x'")
        self.fetched = []

        def fake_fetch(url, referer=None, retries=3):
            self.fetched.append(url)
            return (b'<html></html>', 'text/html') if '/img' not in url else (png('red'), 'image/png')

        http.fetch = fake_fetch
        sources.register(Demo())

    def tearDown(self):
        http.fetch = self.old_fetch
        sources._registry.pop('demo-dl', None)
        self.tmp.cleanup()

    def run_cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        argv = [BASE + '/s/x', '--pause', '0', '--dossier', str(self.images), '--destination', str(self.books), *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_one_book_per_chapter_with_progress_events(self):
        code, out, err = self.run_cli('--selection', '1-2', '--format', 'les-deux', '--progress-json')
        self.assertEqual(code, 0, err)
        events = [json.loads(x[9:]) for x in out.splitlines() if x.startswith('PROGRESS:')]
        self.assertEqual([e['chapter'] for e in events if e['event'] == 'chapter'], ['1', '2'])
        self.assertEqual([(e['image'], e['images']) for e in events if e['event'] == 'image'], [(1, 3), (2, 3), (3, 3)] * 2)
        for name in ('chapitre-001', 'chapitre-002'):
            self.assertTrue((self.books / f'{name}.cbz').is_file() and (self.books / f'{name}.pdf').is_file())
        with zipfile.ZipFile(self.books / 'chapitre-001.cbz') as z:
            self.assertEqual(sorted(z.namelist()), ['0001.png', '0002.png', '0003.png', 'ComicInfo.xml'])
        self.assertTrue((self.books / 'chapitre-001.pdf').read_bytes().startswith(b'%PDF-1.4'))
        done = tracking.load_library('demodl:x')['demodl:x']['completed']
        self.assertEqual(sorted(done), ['1', '2'])
        self.assertEqual(done['1']['formats'], ['cbz', 'pdf'])

    def test_no_events_without_flag_and_resume_skips_downloaded_images(self):
        code, out, _ = self.run_cli('--selection', '1', '--format', 'cbz')
        self.assertEqual(code, 0)
        self.assertNotIn('PROGRESS:', out)
        first = len(self.fetched)
        code, out, _ = self.run_cli('--selection', '1', '--format', 'cbz', '--remplacer')
        self.assertEqual(code, 0)
        self.assertEqual(out.count('déjà présente'), 3)
        self.assertEqual(len(self.fetched) - first, 1)  # seule la page du chapitre est relue

    def test_grouped_books_with_bookmarks(self):
        code, out, err = self.run_cli(
            '--selection', '1-2,10.5', '--format', 'cbz', '--regroupement', 'ensemble', '--lecture', 'manga'
        )
        self.assertEqual(code, 0, err)
        book = next(self.books.glob('livre-chapitres-*.cbz'))
        with zipfile.ZipFile(book) as z:
            info = z.read('ComicInfo.xml').decode()
        self.assertIn('YesAndRightToLeft', info)
        self.assertIn('Bookmark="Chapitre 10.5"', info)
        entry = tracking.load_library('demodl:x')['demodl:x']['books']
        self.assertEqual(list(entry.values())[0]['chapters'], ['1', '2', '10.5'])

    def test_invalid_selection_fails_cleanly(self):
        code, _, err = self.run_cli('--selection', '99')
        self.assertEqual(code, 1)
        self.assertIn('introuvable', err)


if __name__ == '__main__':
    unittest.main()
