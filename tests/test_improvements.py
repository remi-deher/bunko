"""Tests dédiés aux améliorations backend (B1 à B10)."""

import contextlib
import io
import os
import signal
import socket
import sys
import tempfile
import time
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from fastapi.testclient import TestClient
from PIL import Image

from bunko import config, db, http, sources
from bunko.api.app import create_app
from bunko.auth import AuthConfig, LoginThrottle
from bunko.download import cli as download_cli
from bunko.processes import spawn_process, stop_proc
from bunko.services import covers, jobs, library, search
from bunko.services import lookup as lookup_service
from bunko.sources.epsilonsoft import session as eps_session


def _png_bytes(width: int = 800, height: int = 1200) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (width, height), 'navy').save(buf, 'PNG')
    return buf.getvalue()


class DatabaseAndPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved_db = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved_db)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        self.lib_dir = Path(self.tmp.name) / 'lib'
        env = patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(self.lib_dir)})
        env.start()
        self.addCleanup(env.stop)
        db.init()

    def test_schema_version_and_secondary_indexes(self):
        with db.connect() as c:
            version = c.execute('PRAGMA user_version').fetchone()[0]
            indexes = {r['name'] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertEqual(version, db.SCHEMA_VERSION)
        self.assertTrue(
            {
                'idx_jobs_url_id',
                'idx_jobs_status',
                'idx_series_library',
                'idx_series_group',
                'idx_series_follow_check',
            }.issubset(indexes)
        )

    def test_list_series_and_group_details_open_single_connection_and_cache_books(self):
        u1 = 'https://mangas-origines.fr/oeuvre/serie-un/'
        u2 = 'https://epsilonsoft.to/serie/serie-deux'
        with db.connect() as c:
            db.save_chapters(c, u1, 'serie-un', 'Série 1', ['1', '2'], None, {'1': f'{u1}chapitre-1/'})
            db.save_chapters(c, u2, 'epsilonsoft:serie-deux', 'Série 2', ['1'], None, {'1': f'{u2}/chapter/1'})
        books_dir = self.lib_dir / 'serie-un' / 'livres'
        books_dir.mkdir(parents=True)
        (books_dir / 'chapitre-001.cbz').write_bytes(b'abc')
        library._scan_book_files.cache_clear()

        connect_calls = 0
        real_connect = library.connect

        @contextlib.contextmanager
        def counted_connect():
            nonlocal connect_calls
            connect_calls += 1
            with real_connect() as c:
                yield c

        with patch.object(library, 'connect', counted_connect):
            rows = library.list_series()
            self.assertEqual(connect_calls, 1)
            self.assertEqual(len(rows), 2)
            connect_calls = 0
            details = library.series_details_many([u1, u2])
            self.assertEqual(connect_calls, 1)
            self.assertEqual(len(details), 2)
        self.assertGreaterEqual(library._scan_book_files.cache_info().hits, 1)


class SubprocessAndDownloadCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved_db = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved_db)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        self.lib_dir = Path(self.tmp.name) / 'lib'
        env = patch.dict(os.environ, {'MANGA_LIBRARY_DIR': str(self.lib_dir)})
        env.start()
        self.addCleanup(env.stop)
        db.init()

    def test_stop_proc_kills_child_in_process_group(self):
        marker = Path(self.tmp.name) / 'child.pid'
        script = (
            'import subprocess, sys, time; '
            'p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); '
            f'open({str(marker)!r}, "w").write(str(p.pid)); '
            'sys.exit(0)'
        )
        proc = spawn_process([sys.executable, '-c', script])
        self.addCleanup(lambda: (proc.stdout and proc.stdout.close(), proc.stderr and proc.stderr.close()))
        for _ in range(50):
            if marker.exists():
                break
            time.sleep(0.05)
        child_pid = int(marker.read_text().strip())
        stop_proc(proc, grace=0.1)
        for _ in range(50):
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        with self.assertRaises(ProcessLookupError):
            os.kill(child_pid, 0)

    def test_download_cli_sigterm_cleans_up_part_file(self):
        part_dir = Path(self.tmp.name) / 'atomic'
        part_dir.mkdir()
        ready = Path(self.tmp.name) / 'ready'
        script = (
            'import signal, sys, time; '
            'from pathlib import Path; '
            'from bunko.download.images import atomic_target; '
            'signal.signal(signal.SIGTERM, lambda *_: sys.exit(143)); '
            f'atomic_target(Path({str(part_dir / "out.cbz")!r}), '
            f'lambda t: (t.write_bytes(b"x"), Path({str(ready)!r}).touch(), time.sleep(30)))'
        )
        proc = spawn_process([sys.executable, '-c', script])
        self.addCleanup(lambda: (proc.stdout and proc.stdout.close(), proc.stderr and proc.stderr.close()))
        for _ in range(50):
            if ready.exists():
                break
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGTERM)
        code = proc.wait(timeout=5)
        self.assertEqual(code, 143)
        self.assertEqual(list(part_dir.iterdir()), [])

    def test_download_cli_reuses_cached_chapter_urls_and_recovers_on_404(self):
        url = 'https://mangas-origines.fr/oeuvre/cache-demo/'
        stale_chap = f'{url}chapitre-ancien/'
        fresh_chap = f'{url}chapitre-1/'
        img_url = 'https://mangas-origines.fr/wp-content/uploads/WP-manga/data/1.png'
        page_html = f'<img src="{img_url}">'.encode()
        png = _png_bytes(10, 10)
        with db.connect() as c:
            db.save_chapters(c, url, 'cache-demo', 'Cache Demo', ['1'], None, {'1': stale_chap})

        # 1) URL en cache valide -> sources.discover() n'est jamais appelée.
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(sources, 'discover', side_effect=AssertionError('discover ne devait pas être appelée')),
            patch.object(
                http,
                'fetch',
                side_effect=lambda u, **k: (png, 'image/png') if u.endswith('.png') else (page_html, 'text/html'),
            ),
        ):
            rc = download_cli.main([url, '--selection', '1', '--format', 'cbz', '--pause', '0'])
        self.assertEqual(rc, 0)

        for f in (self.lib_dir / 'cache-demo' / 'images' / 'chapitre-001').glob('*'):
            f.unlink()

        # 2) URL en cache renvoyant 404 -> repli unique sur sources.discover().
        discover_calls = 0

        def fake_discover(series_url, pause=0):
            nonlocal discover_calls
            discover_calls += 1
            return {Decimal('1'): fresh_chap}

        def fetch_404_then_ok(u, **k):
            if u == stale_chap:
                raise http.RemoteNotFound('page ou image introuvable (HTTP 404)')
            if u == fresh_chap:
                return (page_html, 'text/html')
            return (png, 'image/png')

        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(sources, 'discover', side_effect=fake_discover),
            patch.object(http, 'fetch', side_effect=fetch_404_then_ok),
        ):
            rc = download_cli.main([url, '--selection', '1', '--format', 'cbz', '--remplacer', '--pause', '0'])
        self.assertEqual(rc, 0)
        self.assertEqual(discover_calls, 1)

    def test_hung_job_fails_after_idle_timeout(self):
        hang_script = Path(self.tmp.name) / 'hang.py'
        hang_script.write_text('#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n')
        hang_script.chmod(0o755)
        url = 'https://mangas-origines.fr/oeuvre/hang-serie/'
        with db.connect() as c:
            db.save_chapters(c, url, 'hang-serie', 'Hang', ['1'], None, None)
            jid = db.insert_job(c, url, '1', 'cbz', 'webtoon', 'chapitre', None)
        with patch.dict(os.environ, {'MANGA_SCRIPT': str(hang_script), 'BUNKO_JOB_IDLE_TIMEOUT': '0.2'}):
            jobs._run(jid)
        with db.connect() as c:
            row = db.get_job(c, jid)
        self.assertEqual(row['status'], 'erreur')
        self.assertIn('inactivité', row['detail'])


class BrowserRecoveryAndSearchTests(unittest.TestCase):
    def test_epsilon_session_recreates_dead_browser(self):
        created = []

        class FakeEps:
            def __init__(self):
                self.alive = True
                self.closed = False
                self.browser = type('B', (), {'is_alive': lambda _s: self.alive})()
                created.append(self)

            def close(self):
                self.closed = True

        saved = eps_session._session
        eps_session._session = None
        try:
            with patch.object(eps_session, 'EpsilonSession', FakeEps):
                s1 = eps_session.session()
                self.assertIs(eps_session.session(), s1)
                s1.alive = False
                s2 = eps_session.session()
                self.assertIsNot(s2, s1)
                self.assertTrue(s1.closed)
        finally:
            eps_session._session = saved

    def test_search_all_aggregates_search_one_when_no_custom_lookup(self):
        with (
            patch.object(lookup_service, 'has_custom_lookup', return_value=False),
            patch.object(
                search,
                'search_one',
                side_effect=lambda sid, q: {
                    'name': sid,
                    'ok': sid == 'mangas-origines',
                    'count': 1 if sid == 'mangas-origines' else 0,
                    'results': [{'url': 'https://mangas-origines.fr/oeuvre/x/', 'title': 'X', 'source': 'Mangas Origines'}]
                    if sid == 'mangas-origines'
                    else [],
                    'error': None if sid == 'mangas-origines' else 'panne',
                    'cached': True,
                    'ms': 1,
                },
            ),
        ):
            out = search.search_all('demo')
        self.assertEqual(len(out['results']), 1)
        self.assertEqual(len(out['errors']), len(sources.all()) - 1)  # toutes les autres sources échouent
        self.assertEqual(len(out['sources']), len(sources.all()))


class SecurityCoversReaderAndDeleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'racine'
        self.root.mkdir()
        self.saved_db = db.DB_PATH
        self.saved_covers = covers.COVERS
        self.addCleanup(setattr, db, 'DB_PATH', self.saved_db)
        self.addCleanup(setattr, covers, 'COVERS', self.saved_covers)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        covers.COVERS = Path(self.tmp.name) / 'covers'
        env = patch.dict(
            os.environ,
            {'BUNKO_LIBRARY_ROOTS': str(self.root), 'MANGA_LIBRARY_DIR': str(self.root / 'principale')},
        )
        env.start()
        self.addCleanup(env.stop)
        db.init()
        self.auth = AuthConfig(enabled=True, password='un-bon-mot-de-passe', secret=b'secret-test')
        self.client = TestClient(create_app(self.auth))
        self.client.post('/api/auth/login', json={'password': 'un-bon-mot-de-passe'})

    def test_csrf_and_security_headers(self):
        r = self.client.get('/api/state')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get('x-content-type-options'), 'nosniff')
        self.assertEqual(r.headers.get('x-frame-options'), 'SAMEORIGIN')
        self.assertEqual(r.headers.get('referrer-policy'), 'no-referrer')

        # Origin tiers ou Sec-Fetch-Site: cross-site -> 403
        self.assertEqual(
            self.client.post('/api/auth/logout', headers={'Origin': 'https://evil.example'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post('/api/auth/logout', headers={'Sec-Fetch-Site': 'cross-site'}).status_code,
            403,
        )
        # Même origine -> 200
        ok = self.client.post('/api/auth/logout', headers={'Origin': 'http://testserver', 'Host': 'testserver'})
        self.assertEqual(ok.status_code, 200)

    def test_login_throttle_bounds_keys(self):
        t = LoginThrottle(max_failures=3, window=60, max_keys=5)
        for i in range(20):
            t.fail(f'192.0.2.{i}')
        self.assertLessEqual(len(t._failures), 5)

    def test_ssrf_and_max_bytes_in_http_fetch(self):
        with patch.object(
            socket,
            'getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))],
        ):
            with self.assertRaisesRegex(RuntimeError, 'non publique'):
                http.fetch('http://internal.example/secret', retries=1)

        class FakeHeaders(dict):
            def get_content_type(self):
                return 'image/png'

        class FakeResp:
            status = 200
            reason = 'OK'
            headers = FakeHeaders({'Content-Length': '999999'})

            def read(self, n=-1):
                return b'x' * 200

            def _bunko_release(self):
                pass

            def _bunko_discard(self):
                pass

        with (
            patch.object(
                socket,
                'getaddrinfo',
                return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))],
            ),
            patch('bunko.http._request', return_value=FakeResp()),
        ):
            with self.assertRaisesRegex(RuntimeError, 'trop volumineuse'):
                http.fetch('https://example.com/big.png', retries=1, max_bytes=100)

    def test_cover_resized_to_webp_and_replaces_old_cover(self):
        url = 'https://mangas-origines.fr/oeuvre/cover-test/'
        big1 = _png_bytes(1200, 1800)
        with patch.object(http, 'fetch', return_value=(big1, 'image/png')):
            c1 = covers.cache_cover(url, 'https://cdn.example/c1.png')
        self.assertTrue(c1 and c1.startswith('local:') and c1.endswith('.webp'))
        p1 = covers.resolve_cover_file(c1[6:])
        with Image.open(p1) as im:
            self.assertLessEqual(im.width, 480)
            self.assertLessEqual(im.height, 720)

        buf2 = io.BytesIO()
        Image.new('RGB', (1000, 1500), 'crimson').save(buf2, 'PNG')
        with patch.object(http, 'fetch', return_value=(buf2.getvalue(), 'image/png')):
            c2 = covers.cache_cover(url, 'https://cdn.example/c2.png')
        self.assertNotEqual(c1, c2)
        self.assertFalse(p1.exists())
        self.assertTrue(covers.resolve_cover_file(c2[6:]).is_file())

    def test_nested_and_protected_library_paths_are_rejected(self):
        r1 = self.client.post('/api/libraries', json={'name': 'A', 'path': str(self.root / 'a')})
        self.assertEqual(r1.status_code, 200)
        # Sous-dossier et dossier parent d'une bibliothèque existante -> 409
        self.assertEqual(
            self.client.post('/api/libraries', json={'name': 'Sub', 'path': str(self.root / 'a' / 'sub')}).status_code,
            409,
        )
        self.assertEqual(
            self.client.post('/api/libraries', json={'name': 'Parent', 'path': str(self.root)}).status_code,
            409,
        )
        # Sans BUNKO_LIBRARY_ROOTS : config.DATA, config.ROOT et /tmp sont refusés
        with patch.dict(os.environ):
            os.environ.pop('BUNKO_LIBRARY_ROOTS', None)
            for forbidden in (str(config.DATA), str(config.ROOT), tempfile.gettempdir(), '/'):
                self.assertEqual(
                    self.client.post('/api/libraries', json={'name': 'Bad', 'path': forbidden}).status_code,
                    400,
                    forbidden,
                )

    def test_reader_etag_304_and_delete_series_unblocks_library_deletion(self):
        lid = self.client.post('/api/libraries', json={'name': 'Sec', 'path': str(self.root / 'sec')}).json()['id']
        u1 = 'https://mangas-origines.fr/oeuvre/del-a/'
        u2 = 'https://epsilonsoft.to/serie/del-b'
        with db.connect() as c:
            db.save_chapters(c, u1, 'del-a', 'Del A', ['1'], None, None)
            db.set_series_library(c, u1, lid)
            db.save_chapters(c, u2, 'epsilonsoft:del-b', 'Del B', ['1'], None, None)
            gid = db.create_group(c, 'Grp', u1)
            db.assign_group(c, gid, [u1, u2])

        books_dir = self.root / 'sec' / 'del-a' / 'livres'
        books_dir.mkdir(parents=True)
        cbz_path = books_dir / 'chapitre-001.cbz'
        with zipfile.ZipFile(cbz_path, 'w') as zf:
            zf.writestr('001.png', _png_bytes(20, 30))

        # ETag + 304 Not Modified sur le lecteur CBZ
        r_page = self.client.get('/api/reader/page', params={'url': u1, 'kind': 'book', 'name': 'chapitre-001', 'i': 0})
        self.assertEqual(r_page.status_code, 200)
        etag = r_page.headers.get('etag')
        self.assertTrue(etag)
        r_304 = self.client.get(
            '/api/reader/page',
            params={'url': u1, 'kind': 'book', 'name': 'chapitre-001', 'i': 0},
            headers={'If-None-Match': etag},
        )
        self.assertEqual(r_304.status_code, 304)
        self.assertEqual(r_304.content, b'')

        # Tant que la série est rattachée, la bibliothèque ne peut pas être supprimée
        self.assertEqual(self.client.delete(f'/api/libraries/{lid}').status_code, 409)

        # Suppression de la série avec delete_files=true : dissout le groupe à 2 membres, supprime les fichiers et débloque delete_library
        r_del = self.client.delete('/api/series', params={'url': u1, 'delete_files': 'true'})
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(cbz_path.exists())
        self.assertEqual(self.client.get('/api/series/detail', params={'url': u1}).status_code, 404)
        with db.connect() as c:
            self.assertFalse(db.group_exists(c, gid))
            self.assertIsNone(db.get_series(c, u2)['group_id'])
        self.assertEqual(self.client.delete(f'/api/libraries/{lid}').status_code, 200)


if __name__ == '__main__':
    unittest.main()
