"""Tests du chantier 2 : découplage du contrat `Source`, protocole IPC `processes.py`, `TTLCache` et moteur factorisé."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from PIL import Image

from bunko import sources
from bunko.cache import TTLCache
from bunko.config import SRC
from bunko.download import chapters as dl_chapters
from bunko import http
from bunko.download import engine
from bunko.processes import PROGRESS_PREFIX, RESULT_PREFIX, parse_ipc_line, run_json_worker
from bunko.sources.base import Source
from bunko.sources.contracts import CapturePreviewSource, ChapterImagesSource, CustomChapterDownloader
from bunko.sources.web import HttpSource


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (6, 6), 'blue').save(buf, 'PNG')
    return buf.getvalue()


class SourceContractDecoupling(unittest.TestCase):
    def test_sources_base_does_not_import_download_package(self):
        env = {**os.environ, 'PYTHONPATH': str(SRC)}
        code = "import sys, bunko.sources.base; assert not any(m.startswith('bunko.download') for m in sys.modules)"
        r = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_builtin_sources_match_capability_protocols(self):
        mo = sources.by_id('mangas-origines')
        eps = sources.by_id('epsilonsoft')
        md = sources.by_id('mangadex')
        for listed in (mo, md):  # adresses des planches : téléchargement et aperçu par le même contrat
            self.assertIsInstance(listed, ChapterImagesSource)
            self.assertNotIsInstance(listed, CustomChapterDownloader)
            self.assertTrue(listed.can_preview)
        self.assertIsInstance(eps, CustomChapterDownloader)
        self.assertIsInstance(eps, CapturePreviewSource)
        self.assertNotIsInstance(eps, ChapterImagesSource)  # ses images ne s'obtiennent pas par leur adresse
        self.assertTrue(eps.can_preview and eps.needs_browser)

    def test_capabilities_are_derived_from_the_protocols_not_declared_twice(self):
        class Bare(Source):
            id = 'bare'

        self.assertFalse(Bare().can_preview)
        self.assertFalse(any('can_preview' in vars(type(s)) for s in sources.all()))

    def test_library_dir_respects_manga_library_dir_env(self):
        mo = sources.by_id('mangas-origines')
        eps = sources.by_id('epsilonsoft')
        assert mo is not None and eps is not None
        with patch.dict(os.environ, {'MANGA_LIBRARY_DIR': '/tmp/custom-mangas'}):
            self.assertEqual(mo.books_dir('solo-leveling'), Path('/tmp/custom-mangas/solo-leveling/livres'))
            self.assertEqual(eps.books_dir('epsilonsoft:demo'), Path('/tmp/custom-mangas/epsilonsoft/demo/livres'))

    def test_source_without_download_capability_raises_clear_error(self):
        class Minimal(Source):
            id = 'minimal'
            name = 'Minimal'
            hosts = ('minimal.example',)

        sources.register(Minimal())
        try:
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(NotImplementedError):
                dl_chapters.download_chapter('chapitre-001', 'https://minimal.example/c/1', Path('/tmp'), 0)
        finally:
            sources._registry.pop('minimal', None)


class SubprocessIpcAndCache(unittest.TestCase):
    def test_parse_ipc_line(self):
        self.assertEqual(parse_ipc_line(PROGRESS_PREFIX + '{"phase":"open"}\n'), ('PROGRESS', {'phase': 'open'}))
        self.assertEqual(parse_ipc_line(RESULT_PREFIX + '{"ok":true}'), ('RESULT', {'ok': True}))
        self.assertEqual(parse_ipc_line(PROGRESS_PREFIX + '{invalide'), ('PROGRESS', None))
        self.assertEqual(parse_ipc_line('ligne ordinaire'), (None, None))

    def test_run_json_worker_progress_stderr_and_timeout(self):
        seen: list[dict] = []
        script_ok = (
            'import sys; '
            'print("PROGRESS:{\\"step\\":1}", flush=True); '
            'print("trace stderr", file=sys.stderr, flush=True); '
            'print("RESULT:{\\"items\\":[42]}", flush=True)'
        )
        run = run_json_worker([sys.executable, '-c', script_ok], timeout=5, on_progress=seen.append)
        self.assertFalse(run.timed_out)
        self.assertEqual(seen, [{'step': 1}])
        self.assertEqual(run.result, {'items': [42]})
        self.assertEqual(run.stderr, ['trace stderr'])

        run_slow = run_json_worker([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=0.2)
        self.assertTrue(run_slow.timed_out)
        self.assertIsNone(run_slow.result)

    def test_ttl_cache_expiration_and_eviction(self):
        cache: TTLCache[str, int] = TTLCache(ttl=0.08, maxsize=2)
        cache.set('a', 1)
        cache.set('b', 2)
        cache.set('c', 3)
        self.assertIsNone(cache.get('a'))  # évincé (plus ancien)
        self.assertEqual(cache.get('b'), 2)
        time.sleep(0.1)
        self.assertIsNone(cache.get('b'))  # expiré


class EngineFactorization(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.images = self.root / 'images'
        self.books = self.root / 'livres'

        class EngineDemo(HttpSource):
            id = 'eng-demo'
            name = 'EngDemo'
            hosts = ('eng.example',)
            slug_prefix = 'eng:'

            def chapter_image_urls(self, page: str, content: bytes) -> list[str]:
                return [f'{page}/1.png', f'{page}/2.png']

        sources.register(EngineDemo())

    def tearDown(self):
        sources._registry.pop('eng-demo', None)
        self.tmp.cleanup()

    def _args(self, **overrides):
        defaults = {
            'lecture': 'webtoon',
            'format': 'cbz',
            'regroupement': 'chapitre',
            'taille_lot': None,
            'pause': 0,
            'remplacer': False,
            'ignore_error': False,
        }
        defaults.update(overrides)
        return types.SimpleNamespace(**defaults)

    def test_format_merge_and_preserve_existing_in_per_chapter(self):
        png = _png_bytes()
        found = {Decimal(1): 'https://eng.example/c/1'}
        library: dict = {}
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(
                http, 'fetch', side_effect=lambda u, **k: (png, 'image/png') if u.endswith('.png') else (b'<html/>', 'text/html')
            ),
            patch('bunko.download.engine.save_library'),
        ):
            self.assertEqual(
                engine.run_per_chapter(
                    self._args(format='cbz'),
                    [Decimal(1)],
                    found,
                    self.images,
                    self.books,
                    'eng:x',
                    'https://eng.example/s/x',
                    library,
                ),
                0,
            )
            self.assertEqual(
                engine.run_per_chapter(
                    self._args(format='pdf'),
                    [Decimal(1)],
                    found,
                    self.images,
                    self.books,
                    'eng:x',
                    'https://eng.example/s/x',
                    library,
                ),
                0,
            )
        self.assertEqual(library['eng:x']['completed']['1']['formats'], ['cbz', 'pdf'])

    def test_http_403_aborts_remaining_chapters(self):
        found = {Decimal(1): 'https://eng.example/c/1', Decimal(2): 'https://eng.example/c/2'}
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
            patch.object(http, 'fetch', side_effect=RuntimeError('accès refusé (HTTP 403)')),
            patch('bunko.download.engine.save_library'),
        ):
            code = engine.run_per_chapter(
                self._args(), [Decimal(1), Decimal(2)], found, self.images, self.books, 'eng:x', 'https://eng.example/s/x', {}
            )
        self.assertEqual(code, 1)
        self.assertIn('Non traités : 1', out.getvalue())

    def test_incomplete_grouped_replacement_drops_stale_format_from_tracking(self):
        png = _png_bytes()
        found = {Decimal(1): 'https://eng.example/c/1'}
        library: dict = {}

        def partial_fetch(url: str, **kw):
            if url.endswith('2.png'):
                raise RuntimeError('image cassée')
            return (png, 'image/png') if url.endswith('.png') else (b'<html/>', 'text/html')

        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
            patch('bunko.download.engine.save_library'),
        ):
            with patch.object(
                http, 'fetch', side_effect=lambda u, **k: (png, 'image/png') if u.endswith('.png') else (b'<html/>', 'text/html')
            ):
                self.assertEqual(
                    engine.run_grouped(
                        self._args(regroupement='ensemble', format='cbz'),
                        [Decimal(1)],
                        found,
                        self.images,
                        self.books,
                        'eng:x',
                        'https://eng.example/s/x',
                        library,
                    ),
                    0,
                )
            self.assertEqual(len(library['eng:x']['books']), 1)
            # Supprime l'image 2 du cache disque puis recrée avec --remplacer + --ignore-error -> incomplet
            for f in (self.images / 'chapitre-001').glob('002.*'):
                f.unlink()
            with patch.object(http, 'fetch', side_effect=partial_fetch):
                code = engine.run_grouped(
                    self._args(regroupement='ensemble', format='cbz', remplacer=True, ignore_error=True),
                    [Decimal(1)],
                    found,
                    self.images,
                    self.books,
                    'eng:x',
                    'https://eng.example/s/x',
                    library,
                )
            self.assertEqual(code, 1)
            self.assertEqual(library['eng:x']['books'], {})


if __name__ == '__main__':
    unittest.main()
