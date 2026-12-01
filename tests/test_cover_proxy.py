"""Images : en-têtes imposés par chaque source, domaines d'images et proxy des couvertures distantes."""

import io
import os
import sys
import tempfile
import unittest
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
from bunko.services import covers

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
        for name, value in (('REMOTE', Path(self.tmp.name) / 'cover-cache'), ('_failures', {})):
            patcher = patch.object(covers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_unknown_domain_is_refused_without_any_request(self):
        with patch('bunko.services.covers.fetch_image') as fetch, self.assertRaises(NotFoundError):
            covers.remote_cover('https://cdn.example/a.jpg')
        fetch.assert_not_called()

    def test_cover_is_fetched_once_resized_and_kept(self):
        with patch('bunko.services.covers.fetch_image', return_value=png()) as fetch:
            first = covers.remote_cover(COVER)
            second = covers.remote_cover(COVER)
        self.assertEqual(first, second)
        self.assertEqual(fetch.call_count, 1)
        with Image.open(first) as image:
            self.assertEqual(image.format, 'WEBP')
            self.assertLessEqual(image.size[0], covers.THUMB_SIZE[0])

    def test_a_stale_copy_is_fetched_again(self):
        with patch('bunko.services.covers.fetch_image', return_value=png()) as fetch:
            path = covers.remote_cover(COVER)
            os.utime(path, (1, 1))
            covers.remote_cover(COVER)
        self.assertEqual(fetch.call_count, 2)

    def test_a_failure_is_not_retried_straight_away(self):
        with patch('bunko.services.covers.fetch_image', side_effect=RuntimeError('accès refusé (HTTP 403)')) as fetch:
            for _ in range(3):
                with self.assertRaises(SourceUnavailableError):
                    covers.remote_cover(COVER)
        self.assertEqual(fetch.call_count, 1)

    def test_something_that_is_not_an_image_is_refused(self):
        with (
            patch('bunko.services.covers.fetch_image', return_value=b'<html>challenge</html>'),
            self.assertRaises(SourceUnavailableError),
        ):
            covers.remote_cover(COVER)

    def test_the_cache_keeps_only_the_most_recent_copies(self):
        with patch.object(covers, 'REMOTE_MAX_FILES', 2), patch('bunko.services.covers.fetch_image', return_value=png()):
            paths = []
            for n in range(4):
                paths.append(covers.remote_cover(f'https://sushiscan.net/c{n}.jpg'))
                os.utime(paths[-1], (1_000_000 + n, 1_000_000 + n))
            covers._prune_remote()
        self.assertEqual([p.is_file() for p in paths], [False, False, True, True])


class CoverRoute(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def test_unknown_domain_is_a_404(self):
        self.assertEqual(self.client.get('/api/cover', params={'url': 'https://cdn.example/a.jpg'}).status_code, 404)
        self.assertEqual(self.client.get('/api/cover', params={'url': 'http://127.0.0.1:8000/x'}).status_code, 404)

    def test_known_domain_returns_a_cacheable_webp(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(covers, 'REMOTE', Path(tmp)),
            patch('bunko.services.covers.fetch_image', return_value=png()),
        ):
            response = self.client.get('/api/cover', params={'url': COVER})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'image/webp')
        self.assertIn('max-age', response.headers['cache-control'])

    def test_a_site_that_refuses_gives_a_502_not_a_crash(self):
        with (
            patch.dict(covers._failures, {}, clear=True),
            patch('bunko.services.covers.fetch_image', side_effect=RuntimeError('accès refusé (HTTP 403)')),
        ):
            response = self.client.get('/api/cover', params={'url': 'https://epsilonsoft.to/storage/x.webp'})
        self.assertIn(response.status_code, (502, 503, 504))


if __name__ == '__main__':
    unittest.main()
