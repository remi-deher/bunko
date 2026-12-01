"""Images : en-têtes imposés par chaque source, domaines d'images et proxy des couvertures distantes."""

import io
import os
import sys
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from fastapi.testclient import TestClient
from PIL import Image

from bunko import sources
from bunko.api.app import create_app
from bunko.errors import NotFoundError, SourceUnavailableError
from bunko.image_fetch import fetch_image
from bunko.services import covers, search

COVER = 'https://sushiscan.net/wp-content/uploads/Berserk-Cov.jpg'


def png(width=600, height=900):
    buf = io.BytesIO()
    Image.new('RGB', (width, height), 'navy').save(buf, 'PNG')
    return buf.getvalue()


class ImageDomains(unittest.TestCase):
    def test_every_source_serves_its_own_domains_and_subdomains_only(self):
        for source in sources.all():
            host = source.hosts[0]
            self.assertTrue(source.serves_image(f'https://{host}/a.jpg'), host)
            self.assertTrue(source.serves_image(f'https://c1.{host}/a.jpg'), host)
            self.assertFalse(source.serves_image(f'https://evil{host}/a.jpg'), host)
            self.assertFalse(source.serves_image(f'https://{host}.evil.example/a.jpg'), host)
            self.assertIs(sources.for_image_url(f'https://c.{host}/a.jpg'), source)
        self.assertIsNone(sources.for_image_url('https://cdn.example/a.jpg'))

    def test_default_referer_is_the_page_then_the_site_home(self):
        sushi = sources.by_id('sushiscan')
        self.assertEqual(
            sushi.image_referer(COVER, 'https://sushiscan.net/catalogue/berserk/'), 'https://sushiscan.net/catalogue/berserk/'
        )
        self.assertEqual(sushi.image_referer(COVER), 'https://sushiscan.net/')


class FetchImage(unittest.TestCase):
    def fetch(self, url, page=None, **options):
        with patch('bunko.image_fetch.http.fetch', return_value=(b'octets', 'image/png')) as fetch:
            self.assertEqual(fetch_image(url, page, **options), b'octets')
        return fetch.call_args

    def test_sushiscan_gets_the_referer_it_requires_even_without_a_page(self):
        args = self.fetch(COVER)
        self.assertEqual(args.kwargs['referer'], 'https://sushiscan.net/')
        self.assertNotIn('user_agent', args.kwargs)

    def test_a_page_becomes_the_referer(self):
        self.assertEqual(
            self.fetch(COVER, 'https://sushiscan.net/x-chapitre-1/').kwargs['referer'], 'https://sushiscan.net/x-chapitre-1/'
        )

    def test_mangadex_is_asked_with_its_declared_user_agent(self):
        for url in ('https://uploads.mangadex.org/covers/a/b.jpg', 'https://node.mangadex.network/data/h/1.png'):
            self.assertEqual(self.fetch(url).kwargs['user_agent'], 'Bunko/1.0')

    def test_unknown_domain_keeps_default_headers_and_only_the_given_page(self):
        args = self.fetch('https://cdn.example/a.jpg', 'https://p.example/')
        self.assertEqual(args.kwargs, {'referer': 'https://p.example/'})

    def test_non_default_limits_are_passed_on(self):
        args = self.fetch(COVER, retries=1, max_bytes=1000)
        self.assertEqual((args.kwargs['retries'], args.kwargs['max_bytes']), (1, 1000))


class RemoteCover(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name, value in (('REMOTE', Path(self.tmp.name) / 'cover-cache'), ('_failures', {}), ('_known', OrderedDict())):
            patcher = patch.object(covers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def key(self, url=COVER):
        return covers.proxy_url(url).rsplit('/', 1)[1]

    def test_proxy_url_only_covers_what_a_source_serves(self):
        self.assertRegex(covers.proxy_url(COVER), r'^/api/cover/[0-9a-f]{32}$')
        self.assertEqual(covers.proxy_url(COVER), covers.proxy_url(COVER), 'même couverture, même clé')
        self.assertEqual(covers.proxy_url('https://cdn.example/a.jpg'), 'https://cdn.example/a.jpg')
        self.assertEqual(covers.proxy_url('/api/covers/abc-1234.webp'), '/api/covers/abc-1234.webp')
        self.assertIsNone(covers.proxy_url(None))
        self.assertEqual(covers.proxy_url(''), '')

    def test_a_key_the_server_never_issued_is_refused_without_any_request(self):
        for key in ('0' * 32, 'x' * 32, '../etc/passwd', '0' * 31):
            with patch('bunko.services.covers.fetch_image') as fetch, self.assertRaises(NotFoundError):
                covers.remote_cover(key)
            fetch.assert_not_called()

    def test_known_urls_are_bounded(self):
        with patch.object(covers, 'KNOWN_MAX', 3):
            keys = [self.key(f'https://sushiscan.net/c{n}.jpg') for n in range(5)]
        with patch('bunko.services.covers.fetch_image', return_value=png()):
            with self.assertRaises(NotFoundError):
                covers.remote_cover(keys[0])  # la plus ancienne est oubliée
            self.assertTrue(covers.remote_cover(keys[4]).is_file())

    def test_cover_is_fetched_once_resized_and_kept(self):
        key = self.key()
        with patch('bunko.services.covers.fetch_image', return_value=png()) as fetch:
            first = covers.remote_cover(key)
            second = covers.remote_cover(key)
        self.assertEqual(first, second)
        self.assertEqual(fetch.call_count, 1)
        with Image.open(first) as image:
            self.assertEqual(image.format, 'WEBP')
            self.assertLessEqual(image.size[0], covers.THUMB_SIZE[0])

    def test_a_fresh_copy_is_served_even_after_a_restart(self):
        key = self.key()
        with patch('bunko.services.covers.fetch_image', return_value=png()):
            path = covers.remote_cover(key)
        covers._known.clear()  # redémarrage : la mémoire des clés est perdue, pas les copies
        with patch('bunko.services.covers.fetch_image') as fetch:
            self.assertEqual(covers.remote_cover(key), path)
        fetch.assert_not_called()

    def test_a_stale_copy_is_fetched_again(self):
        key = self.key()
        with patch('bunko.services.covers.fetch_image', return_value=png()) as fetch:
            path = covers.remote_cover(key)
            os.utime(path, (1, 1))
            covers.remote_cover(key)
        self.assertEqual(fetch.call_count, 2)

    def test_a_failure_is_not_retried_straight_away(self):
        key = self.key()
        with patch('bunko.services.covers.fetch_image', side_effect=RuntimeError('accès refusé (HTTP 403)')) as fetch:
            for _ in range(3):
                with self.assertRaises(SourceUnavailableError):
                    covers.remote_cover(key)
        self.assertEqual(fetch.call_count, 1)

    def test_something_that_is_not_an_image_is_refused(self):
        key = self.key()
        with (
            patch('bunko.services.covers.fetch_image', return_value=b'<html>challenge</html>'),
            self.assertRaises(SourceUnavailableError),
        ):
            covers.remote_cover(key)

    def test_the_cache_keeps_only_the_most_recent_copies(self):
        with patch.object(covers, 'REMOTE_MAX_FILES', 2), patch('bunko.services.covers.fetch_image', return_value=png()):
            paths = []
            for n in range(4):
                paths.append(covers.remote_cover(self.key(f'https://sushiscan.net/c{n}.jpg')))
                os.utime(paths[-1], (1_000_000 + n, 1_000_000 + n))
            covers._prune_remote()
        self.assertEqual([p.is_file() for p in paths], [False, False, True, True])


class CoverExposure(unittest.TestCase):
    """Les couvertures distantes quittent le serveur sous forme de clés, jamais d'adresses à faire télécharger."""

    def test_search_results_carry_proxy_urls_and_the_cache_keeps_the_originals(self):
        hits = [
            {'url': 'https://sushiscan.net/catalogue/a/', 'title': 'A', 'source': 'Sushi-Scan', 'cover': COVER},
            {'url': 'https://sushiscan.net/catalogue/b/', 'title': 'B', 'source': 'Sushi-Scan'},
        ]
        with patch('bunko.services.search.search_source', return_value=(hits, False)):
            out = search.search_one('sushiscan', 'berserk')
        self.assertRegex(out['results'][0]['cover'], r'^/api/cover/[0-9a-f]{32}$')
        self.assertNotIn('cover', out['results'][1])
        self.assertEqual(hits[0]['cover'], COVER, 'la liste mise en cache n’est pas modifiée')


class CoverRoute(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name, value in (('REMOTE', Path(self.tmp.name)), ('_failures', {}), ('_known', OrderedDict())):
            patcher = patch.object(covers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_route_no_longer_takes_an_address(self):
        self.assertEqual(self.client.get('/api/cover', params={'url': COVER}).status_code, 404)
        self.assertEqual(self.client.get('/api/cover/https://sushiscan.net/a.jpg').status_code, 404)
        self.assertEqual(self.client.get('/api/cover/' + 'f' * 32).status_code, 404)

    def test_an_issued_key_returns_a_cacheable_webp(self):
        path = covers.proxy_url(COVER)
        with patch('bunko.services.covers.fetch_image', return_value=png()):
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'image/webp')
        self.assertIn('max-age', response.headers['cache-control'])

    def test_a_site_that_refuses_gives_a_502_not_a_crash(self):
        path = covers.proxy_url('https://epsilonsoft.to/storage/x.webp')
        with patch('bunko.services.covers.fetch_image', side_effect=RuntimeError('accès refusé (HTTP 403)')):
            response = self.client.get(path)
        self.assertIn(response.status_code, (502, 503, 504))


if __name__ == '__main__':
    unittest.main()
