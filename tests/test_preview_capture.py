"""Aperçu d'un chapitre EpsilonSoft : planches capturées par le navigateur, gardées en cache temporaire."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.mkdtemp()
os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', str(Path(TMP) / 'data'))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from PIL import Image

from bunko import db
from bunko.errors import SourceUnavailableError
from bunko.services import reader
from bunko.browser import pool

URL = 'https://epsilonsoft.to/serie/overgeared'
PAGE = URL + '/chapter/12'


def png() -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (4, 6), 'white').save(buf, 'PNG')
    return buf.getvalue()


class FakeWorker:
    """Remplace le navigateur persistant : écrit des planches dans le dossier demandé."""

    def __init__(self, pages=3):
        self.pages, self.calls = pages, []

    def call(self, cmd, q='', timeout=150):
        args = json.loads(q)
        self.calls.append((cmd, args['page']))
        folder = Path(args['folder'])
        folder.mkdir(parents=True)
        for i in range(1, self.pages + 1):
            (folder / f'{i:03d}.png').write_bytes(png())
        return [{'pages': self.pages}]


class PreviewCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        with db.connect() as c:
            db.save_chapters(c, URL, 'epsilonsoft:overgeared', 'Overgeared', ['12'], None, {'12': PAGE})

    def setUp(self):
        reader.PREVIEW.clear()
        reader.PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        for d in reader.PREVIEW_DIR.iterdir():
            __import__('shutil').rmtree(d, ignore_errors=True)

    def test_capture_once_then_serve_pages_from_the_cache(self):
        worker = FakeWorker()
        with patch.dict(pool.WORKERS, {'epsilonsoft': worker}):
            info = reader.reader_info(URL, 'preview', '12')
            self.assertEqual((info['pages'], info['source_url']), (3, PAGE))
            data, ext = reader.preview_page(URL, '12', 1)
            self.assertEqual(ext, '.png')
            self.assertEqual(data, png())
            reader.PREVIEW.clear()  # même sans le cache mémoire, le dossier évite une seconde capture
            self.assertEqual(reader.reader_info(URL, 'preview', '12')['pages'], 3)
        self.assertEqual(worker.calls, [('capture', PAGE)])

    def test_empty_capture_is_reported_and_leaves_no_folder(self):
        with patch.dict(pool.WORKERS, {'epsilonsoft': FakeWorker(pages=0)}):
            with self.assertRaises(SourceUnavailableError):
                reader.preview_pages(URL, '12')
        self.assertEqual(list(reader.PREVIEW_DIR.iterdir()), [])

    def test_old_captures_are_pruned(self):
        for n in range(reader.PREVIEW_KEEP + 3):
            (reader.PREVIEW_DIR / f'old{n}').mkdir()
            os.utime(reader.PREVIEW_DIR / f'old{n}', (1000 + n, 1000 + n))
        with patch.dict(pool.WORKERS, {'epsilonsoft': FakeWorker()}):
            reader.preview_pages(URL, '12')
        self.assertLessEqual(len(list(reader.PREVIEW_DIR.iterdir())), reader.PREVIEW_KEEP)


if __name__ == '__main__':
    unittest.main()
