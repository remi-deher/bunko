"""Téléchargement parallèle des planches : ordre, erreurs, pause par hôte, réutilisation des connexions, cache DNS."""

import http.server
import io
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import http as bunko_http
from bunko.download import chapters
from bunko.download.pages import save_pages


def png(color='white'):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), color).save(buf, 'PNG')
    return buf.getvalue()


class SavePagesParallel(unittest.TestCase):
    def test_results_keep_page_order_whatever_the_completion_order(self):
        folder = Path(tempfile.mkdtemp())
        events = []

        def read(page):
            time.sleep(0.05 * (5 - page))  # la dernière planche finit la première
            return png()

        images, skipped = save_pages(
            folder, [1, 2, 3, 4], read, progress=lambda **kw: events.append(kw['image']), workers=4
        )
        self.assertEqual([p.name for p in images], ['001.png', '002.png', '003.png', '004.png'])
        self.assertEqual(events, [1, 2, 3, 4])
        self.assertEqual(skipped, 0)

    def test_reads_really_overlap(self):
        folder = Path(tempfile.mkdtemp())
        running = peak = 0
        lock = threading.Lock()

        def read(page):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1
            return png()

        save_pages(folder, list(range(8)), read, workers=3)
        self.assertEqual(peak, 3)

    def test_existing_pages_are_not_read_again(self):
        folder = Path(tempfile.mkdtemp())
        (folder / '001.png').write_bytes(png())
        calls = []
        save_pages(folder, ['a', 'b'], lambda p: (calls.append(p), png())[1], workers=4)
        self.assertEqual(calls, ['b'])

    def test_a_fatal_error_is_raised_with_its_page_number(self):
        folder = Path(tempfile.mkdtemp())

        def read(page):
            if page == 2:
                raise RuntimeError('panne')
            return png()

        with self.assertRaisesRegex(RuntimeError, r'page 2/3 : panne'):
            save_pages(folder, [1, 2, 3], read, workers=3)

    def test_ignored_errors_skip_only_that_page(self):
        folder = Path(tempfile.mkdtemp())

        def read(page):
            if page == 2:
                raise RuntimeError('cassée')
            return png()

        with patch('sys.stderr', new=io.StringIO()):
            images, skipped = save_pages(folder, [1, 2, 3], read, ignore_error=True, workers=3)
        self.assertEqual([p.name for p in images], ['001.png', '003.png'])
        self.assertEqual(skipped, 1)

    def test_access_denied_is_never_ignored(self):
        folder = Path(tempfile.mkdtemp())

        def read(page):
            raise bunko_http.AccessDenied('403')

        with self.assertRaises(RuntimeError):
            save_pages(folder, [1, 2], read, ignore_error=True, workers=2)


class HostPacing(unittest.TestCase):
    def test_starts_are_spaced_per_host_across_threads(self):
        pacer = bunko_http.HostPacer()
        starts = []
        lock = threading.Lock()

        def go(url):
            pacer.wait(url, 0.1)
            with lock:
                starts.append((url, time.monotonic()))

        t0 = time.monotonic()
        threads = [threading.Thread(target=go, args=('https://a.example/%d' % i,)) for i in range(4)]
        threads.append(threading.Thread(target=go, args=('https://b.example/x',)))
        [t.start() for t in threads]
        [t.join() for t in threads]
        a = sorted(t - t0 for u, t in starts if 'a.example' in u)
        b = [t - t0 for u, t in starts if 'b.example' in u]
        self.assertTrue(all(y - x >= 0.08 for x, y in zip(a, a[1:])), a)
        self.assertLess(b[0], 0.05)  # un autre hôte n'attend pas

    def test_zero_pause_never_sleeps(self):
        with patch('bunko.http.time.sleep') as sleep:
            bunko_http.HostPacer().wait('https://a.example/x', 0)
        sleep.assert_not_called()

    def test_download_image_urls_paces_per_host_not_per_image(self):
        folder = Path(tempfile.mkdtemp())
        with patch.object(chapters, 'fetch_image', return_value=png()), patch.object(bunko_http, 'pace') as pace:
            chapters.download_image_urls(folder, ['https://x.example/1', 'https://x.example/2'], 'https://x.example/', 0.5)
        self.assertEqual([c.args for c in pace.call_args_list], [('https://x.example/1', 0.5), ('https://x.example/2', 0.5)])


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    connections = set()

    def do_GET(self):
        Handler.connections.add(self.client_address)
        if self.path == '/moved':
            self.send_response(302)
            self.send_header('Location', '/img')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        body = b'x' * 10
        self.send_response(404 if self.path == '/missing' else 200)
        self.send_header('Content-Type', 'image/png')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Connections(unittest.TestCase):
    def setUp(self):
        Handler.connections = set()
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(bunko_http._pool.clear)
        patcher = patch.object(bunko_http, '_validate_public_url')  # le serveur de test est en loopback
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_connection_serves_several_requests_and_redirects(self):
        for path in ('/img', '/img', '/moved', '/img'):
            data, kind = bunko_http.fetch(self.base + path, retries=1)
            self.assertEqual((data, kind), (b'x' * 10, 'image/png'))
        self.assertEqual(len(Handler.connections), 1)

    def test_connection_survives_an_http_error(self):
        with self.assertRaises(bunko_http.RemoteNotFound):
            bunko_http.fetch(self.base + '/missing', retries=1)
        self.assertEqual(bunko_http.fetch(self.base + '/img', retries=1)[0], b'x' * 10)

    def test_stale_pooled_connection_is_replaced(self):
        bunko_http.fetch(self.base + '/img', retries=1)
        for idle in bunko_http._pool._idle.values():
            for connection in idle:
                connection.sock.shutdown(socket.SHUT_RDWR)  # le serveur « coupe » la connexion endormie
        self.assertEqual(bunko_http.fetch(self.base + '/img', retries=1)[0], b'x' * 10)


class DnsCache(unittest.TestCase):
    def setUp(self):
        bunko_http._dns_cache.clear()

    def test_public_name_is_resolved_once(self):
        public = [(2, 1, 6, '', ('93.184.216.34', 443))]
        with patch.object(bunko_http.socket, 'getaddrinfo', return_value=public) as resolve:
            for _ in range(5):
                bunko_http._validate_public_url('https://cdn.example/a.png')
        self.assertEqual(resolve.call_count, 1)

    def test_private_address_is_refused_and_not_cached(self):
        private = [(2, 1, 6, '', ('10.0.0.5', 80))]
        with patch.object(bunko_http.socket, 'getaddrinfo', return_value=private) as resolve:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    bunko_http._validate_public_url('http://intranet.example/a.png')
        self.assertEqual(resolve.call_count, 2)

    def test_entry_expires(self):
        public = [(2, 1, 6, '', ('93.184.216.34', 443))]
        with patch.object(bunko_http.socket, 'getaddrinfo', return_value=public) as resolve:
            bunko_http._validate_public_url('https://cdn.example/a.png')
            key = ('cdn.example', 443)
            bunko_http._dns_cache[key] = time.monotonic() - 1
            bunko_http._validate_public_url('https://cdn.example/a.png')
        self.assertEqual(resolve.call_count, 2)


if __name__ == '__main__':
    unittest.main()
