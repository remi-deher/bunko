"""Images lues par le navigateur d'une source (`BrowserImageSource`) : EpsilonSoft, commande du worker, aiguillage et proxy."""

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import image_fetch, sources
from bunko.browser import worker
from bunko.services import covers
from bunko.browser import pool
from bunko.sources.contracts import BrowserImageSource

URL = 'https://epsilonsoft.to/storage/series/covers/qmypLMWEjXCj-s.webp?v=1787421208'
IMAGE = b'RIFF....WEBPvp8 contenu'


class FakeBrowser:
    """Page d'EpsilonSoft simulée : repère les scripts (`fetch` lancé, résultat relu) et répond comme le navigateur."""

    def __init__(self, result, origin='https://epsilonsoft.to', pending=0):
        self.result, self.origin, self.pending = result, origin, pending
        self.scripts = []

    def evaluate(self, script):
        self.scripts.append(script)
        if script == 'return location.origin':
            return self.origin
        if script.startswith('window.__bunkoImg'):
            return True
        if self.pending:  # le résultat n'est pas encore là
            self.pending -= 1
            return None
        return self.result


def ok(data=IMAGE, status=200, **extra):
    return {'status': status, 'size': len(data), 'b64': base64.b64encode(data).decode() if status == 200 else '', **extra}


class EpsilonBrowserImage(unittest.TestCase):
    def setUp(self):
        self.source = sources.by_id('epsilonsoft')
        patcher = patch('bunko.sources.epsilonsoft.time.sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, browser, url=URL, max_bytes=1_000_000, **options):
        session = type('S', (), {'browser': browser})()
        with patch('bunko.sources.epsilonsoft._session', return_value=session), patch.object(self.source, '_library') as warm:
            return self.source.browser_image(url, max_bytes, **options), warm

    def test_epsilonsoft_declares_that_its_images_need_the_browser(self):
        self.assertIsInstance(self.source, BrowserImageSource)
        for source_id in ('mangas-origines', 'sushiscan', 'mangadex'):
            self.assertNotIsInstance(sources.by_id(source_id), BrowserImageSource, source_id)

    def test_the_image_comes_back_decoded(self):
        data, warm = self.read(FakeBrowser(ok()))
        self.assertEqual(data, IMAGE)
        warm.assert_not_called()

    def test_the_browser_is_brought_back_to_the_site_first(self):
        browser = FakeBrowser(ok(), origin='chrome://new-tab-page')
        _, warm = self.read(browser)
        warm.assert_called_once_with(None, 45)

    def test_the_result_is_awaited(self):
        browser = FakeBrowser(ok(), pending=3)
        self.assertEqual(self.read(browser)[0], IMAGE)

    def test_a_refusal_an_error_a_timeout_and_a_big_image_are_reported(self):
        with self.assertRaises(RuntimeError) as ctx:
            self.read(FakeBrowser(ok(status=403)))
        self.assertIn('403', str(ctx.exception))
        with self.assertRaises(RuntimeError) as ctx:
            self.read(FakeBrowser({'error': 'TypeError: Failed to fetch'}))
        self.assertIn('Failed to fetch', str(ctx.exception))
        with self.assertRaises(RuntimeError) as ctx:
            self.read(FakeBrowser(ok(b'x' * 50)), max_bytes=10)
        self.assertIn('volumineuse', str(ctx.exception))
        with patch('bunko.sources.epsilonsoft.time.monotonic', side_effect=[0, 0, 100]), self.assertRaises(RuntimeError) as ctx:
            self.read(FakeBrowser(None), timeout=5)
        self.assertIn('à temps', str(ctx.exception))

    def test_only_https_urls_of_the_site_reach_the_browser(self):
        for url in (
            'http://epsilonsoft.to/a.webp',
            'https://pub.example/a.webp',
            'https://evilepsilonsoft.to/a.webp',
            'javascript:alert(1)',
        ):
            browser = FakeBrowser(ok())
            with self.assertRaises(RuntimeError):
                self.read(browser, url)
            self.assertEqual(browser.scripts, [], url)

    def test_the_address_is_json_encoded_in_the_page_script(self):
        tricky = 'https://epsilonsoft.to/a"+alert(1)+"b.webp'
        browser = FakeBrowser(ok())
        self.read(browser, tricky)
        launched = next(s for s in browser.scripts if s.startswith('window.__bunkoImg'))
        self.assertIn(json.dumps(tricky), launched)
        self.assertNotIn('const url = "https://epsilonsoft.to/a"+alert', launched)


class WorkerImageCommand(unittest.TestCase):
    def test_the_image_is_written_to_the_requested_file(self):
        class Owner:
            def browser_image(self, url, max_bytes):
                self.args = (url, max_bytes)
                return IMAGE

        owner = Owner()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'out.bin'
            result = worker.save_image(owner, json.dumps({'url': URL, 'path': str(target), 'max_bytes': 99}))
            self.assertEqual(target.read_bytes(), IMAGE)
        self.assertEqual(result, {'bytes': len(IMAGE)})
        self.assertEqual(owner.args, (URL, 99))


class ServerSide(unittest.TestCase):
    def test_fetch_image_goes_through_the_browser_for_epsilonsoft_only(self):
        calls = []
        with patch.object(image_fetch, 'browser_fetcher', lambda sid, url, mx: calls.append((sid, url, mx)) or IMAGE):
            with patch('bunko.image_fetch.http.fetch') as fetch:
                self.assertEqual(image_fetch.fetch_image(URL, max_bytes=500), IMAGE)
        self.assertEqual(calls, [('epsilonsoft', URL, 500)])
        fetch.assert_not_called()
        with patch.object(image_fetch, 'browser_fetcher', lambda *a: self.fail('pas pour ce site')):
            with patch('bunko.image_fetch.http.fetch', return_value=(b'x', 'image/png')) as fetch:
                image_fetch.fetch_image('https://sushiscan.net/a.jpg')
        fetch.assert_called_once()

    def test_without_a_browser_the_error_is_clear(self):
        with patch.object(image_fetch, 'browser_fetcher', None), self.assertRaises(RuntimeError) as ctx:
            image_fetch.fetch_image(URL)
        self.assertIn('navigateur', str(ctx.exception))

    def test_images_go_to_the_persistent_browser_pool_by_default(self):
        with patch.object(pool, 'fetch_image', return_value=IMAGE) as fetch:
            self.assertEqual(image_fetch.browser_fetcher('epsilonsoft', URL, 1000), IMAGE)
        fetch.assert_called_once_with('epsilonsoft', URL, 1000)

    def test_the_worker_writes_the_file_and_it_is_removed_afterwards(self):
        written = []

        class FakeWorker:
            def call(self, cmd, q, timeout=0):
                args = json.loads(q)
                written.append(args['path'])
                Path(args['path']).write_bytes(IMAGE)
                self.cmd = cmd
                return [{'bytes': len(IMAGE)}]

        fake = FakeWorker()
        with patch.dict(pool.WORKERS, {'epsilonsoft': fake}):
            self.assertEqual(pool.fetch_image('epsilonsoft', URL, 1000), IMAGE)
        self.assertEqual(fake.cmd, 'image')
        self.assertFalse(Path(written[0]).exists(), 'le fichier temporaire est supprimé')

    def test_an_oversized_file_or_a_missing_worker_is_refused(self):
        class Big:
            def call(self, cmd, q, timeout=0):
                Path(json.loads(q)['path']).write_bytes(b'x' * 100)

        with patch.dict(pool.WORKERS, {'epsilonsoft': Big()}), self.assertRaises(RuntimeError):
            pool.fetch_image('epsilonsoft', URL, 10)
        with patch.dict(pool.WORKERS, {}, clear=True), self.assertRaises(RuntimeError):
            pool.fetch_image('epsilonsoft', URL, 10)

    def test_the_cover_proxy_serves_epsilonsoft_covers_through_the_browser(self):
        import io
        from collections import OrderedDict

        from PIL import Image

        buf = io.BytesIO()
        Image.new('RGB', (200, 300), 'navy').save(buf, 'PNG')
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(covers, 'REMOTE', Path(tmp)),
            patch.object(covers, '_known', OrderedDict()),
            patch.object(covers, '_failures', {}),
            patch.object(image_fetch, 'browser_fetcher', lambda *a: buf.getvalue()),
        ):
            key = covers.proxy_url(URL).rsplit('/', 1)[1]
            self.assertTrue(covers.remote_cover(key).is_file())


if __name__ == '__main__':
    unittest.main()
