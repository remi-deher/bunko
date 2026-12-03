"""Aperçu d'un chapitre EpsilonSoft : planches capturées par le navigateur, gardées en cache temporaire."""

import io
import json
import os
import sys
import tempfile
import threading
import time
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
from bunko.priority_lock import PriorityLock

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

    def call(self, cmd, q='', timeout=150, priority=None):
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
        reader._CAPTURE_JOBS.clear()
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

    def test_progressive_capture_serves_first_page_before_completion(self):
        first_written = threading.Event()
        finish = threading.Event()

        def capture(_source, _page, folder, timeout, *, height, priority=None):
            folder.mkdir(parents=True)
            (folder / '001.png').write_bytes(png())
            first_written.set()
            if not finish.wait(5):
                raise RuntimeError('test timeout')
            (folder / '002.png').write_bytes(png())
            return None

        with patch.object(pool, 'capture', side_effect=capture):
            try:
                info = reader.reader_info(URL, 'preview', '12', progressive=True)
                self.assertTrue(first_written.is_set())
                self.assertEqual(info['pages'], 1)
                self.assertTrue(info['collecting'])
                self.assertEqual(reader.preview_page(URL, '12', 0), (png(), '.png'))
                finish.set()
                reader._CAPTURE_JOBS[(URL, '12')].done.wait(5)
                info = reader.reader_info(URL, 'preview', '12', progressive=True, progress=True)
                self.assertEqual(info['pages'], 2)
                self.assertFalse(info['collecting'])
                self.assertEqual(reader.preview_page(URL, '12', 1), (png(), '.png'))
            finally:
                finish.set()

    def test_failed_partial_capture_is_not_reused_as_complete(self):
        def capture(_source, _page, folder, timeout, *, height, priority=None):
            folder.mkdir(parents=True)
            (folder / '001.png').write_bytes(png())
            raise RuntimeError('capture interrompue')

        with patch.object(pool, 'capture', side_effect=capture):
            info = reader.reader_info(URL, 'preview', '12', progressive=True)
            job = reader._CAPTURE_JOBS[(URL, '12')]
            self.assertTrue(job.done.wait(5))
            info = reader.reader_info(URL, 'preview', '12', progressive=True, progress=True)
            self.assertEqual(info['pages'], 1)
            self.assertIn('interrompue', info['capture_error'])
            self.assertFalse(info['collecting'])
            self.assertEqual(reader.preview_page(URL, '12', 0), (png(), '.png'))
        with patch.dict(pool.WORKERS, {'epsilonsoft': FakeWorker(pages=2)}):
            info = reader.reader_info(URL, 'preview', '12', progressive=True)
            job = reader._CAPTURE_JOBS[(URL, '12')]
            self.assertTrue(job.done.wait(5))
            info = reader.reader_info(URL, 'preview', '12', progressive=True, progress=True)
            self.assertEqual(info['pages'], 2)
            self.assertIsNone(info['capture_error'])

    def test_interactive_capture_passes_waiting_preload_at_worker(self):
        gate = PriorityLock()
        gate.acquire()
        order = []

        def capture(_source, page, folder, timeout, *, height, priority=None):
            with gate.hold(priority):
                order.append(page)
                folder.mkdir(parents=True)
                (folder / '001.png').write_bytes(png())
                return None

        def wait_for_queue(count):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with gate._condition:
                    if len(gate._waiting) == count:
                        return
                time.sleep(0.005)
            self.fail('la capture ne se trouve pas dans la file du navigateur')

        source = reader.source_of(URL)
        with patch.object(pool, 'capture', side_effect=capture):
            try:
                low = reader._capture_job(source, URL, '13', PAGE + '/13', restart=True, background=True)
                wait_for_queue(1)
                high = reader._capture_job(source, URL, '14', PAGE + '/14', restart=True)
                wait_for_queue(2)
            finally:
                gate.release()
            self.assertTrue(high.done.wait(3))
            self.assertTrue(low.done.wait(3))
            self.assertEqual(order, [PAGE + '/14', PAGE + '/13'])


if __name__ == '__main__':
    unittest.main()
