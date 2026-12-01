"""Aides communes des sources HTTP (`sources.web`) : lecture de page, titre et couverture, cache de liste, règle d'images."""

import os
import re
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import sources
from bunko.sources.contracts import HttpImageSource, PreviewCapableSource, VolumeCapableSource
from bunko.sources.web import HttpSource, PageMeta, fetch_page, lazy_src, on_site

SERIES = 'https://demo.example/serie/'
SUFFIX = re.compile(r'\s+Scan FR\b.*$')


class DemoSource(HttpSource):
    id, name, hosts = 'demo-http', 'Démo', ('demo.example',)
    image_hosts = ('demo.example', 'cdn.example')
    image_path_prefix = '/img/'
    meta_h1_class = 'titre'

    def __init__(self, ttl=60):
        self.listing_ttl = ttl
        super().__init__()
        self.parsed = 0

    def parse_listing(self, series_url, page):
        self.parsed += 1
        chapters = {Decimal(n): f'{series_url}c{n}' for n in re.findall(r'chapitre (\d+)', page)}
        volumes = {Decimal(n): f'{series_url}v{n}' for n in re.findall(r'volume (\d+)', page)}
        return chapters, volumes

    def chapter_image_urls(self, page, content):
        return [u for u in content.decode().split() if self.accepts_image(u)]


def served(page: str):
    return patch('bunko.sources.web.http.fetch', return_value=(page.encode(), 'text/html'))


class Helpers(unittest.TestCase):
    def test_fetch_page_returns_html_and_waits_politely(self):
        with served('<p>ok</p>'), patch('bunko.sources.web.time.sleep') as sleep:
            self.assertEqual(fetch_page('https://x.example/', pause=1.5), b'<p>ok</p>')
        sleep.assert_called_once_with(1.5)

    def test_fetch_page_refuses_what_is_not_html(self):
        with (
            patch('bunko.sources.web.http.fetch', return_value=(b'{}', 'application/json')),
            self.assertRaises(RuntimeError) as ctx,
        ):
            fetch_page('https://x.example/')
        self.assertIn('application/json', str(ctx.exception))

    def test_lazy_src_prefers_the_deferred_attributes(self):
        self.assertEqual(lazy_src({'data-src': 'a', 'src': 'placeholder'}), 'a')
        self.assertEqual(lazy_src({'data-lazy-src': 'b', 'src': 'placeholder'}), 'b')
        self.assertEqual(lazy_src({'src': 'c'}), 'c')
        self.assertIsNone(lazy_src({}))

    def test_on_site_wants_https_on_the_site_or_its_subdomains(self):
        hosts = ('demo.example',)
        self.assertTrue(on_site('https://demo.example/a', hosts))
        self.assertTrue(on_site('https://c1.demo.example/a', hosts))
        for url in (
            'http://demo.example/a',
            'https://evildemo.example/a',
            'https://demo.example.evil.test/a',
            'ftp://demo.example/a',
        ):
            self.assertFalse(on_site(url, hosts), url)


class PageMetaTitle(unittest.TestCase):
    def meta(self, html, h1_class=None, suffix=None):
        page = PageMeta(h1_class, suffix)
        page.feed(html)
        return page

    def test_first_h1_and_og_image(self):
        page = self.meta('<meta property="og:image" content="https://x/c.jpg"><h1>\n Ma  Série </h1><h1>Autre</h1>')
        self.assertEqual((page.title(), page.cover), ('Ma Série', 'https://x/c.jpg'))

    def test_only_the_h1_of_the_requested_class(self):
        html = '<h1 class="logo">Site</h1><h1 class="a titre b">Ma Série</h1><h1 class="titre">Autre</h1>'
        self.assertEqual(self.meta(html, 'titre').title(), 'Ma Série')

    def test_og_title_is_a_fallback_only_when_a_suffix_is_given(self):
        html = '<meta property="og:title" content="Ma Série Scan FR - Lire sur le site">'
        self.assertEqual(self.meta(html, suffix=SUFFIX).title(), 'Ma Série')
        self.assertIsNone(self.meta(html).title())

    def test_nothing_gives_none_and_titles_are_bounded(self):
        self.assertIsNone(self.meta('<p>rien</p>', suffix=SUFFIX).title())
        self.assertEqual(len(self.meta('<h1>' + 'x' * 500 + '</h1>').title()), 200)


class HttpSourceBehaviour(unittest.TestCase):
    def test_chapters_and_volumes_come_from_one_page_read(self):
        source = DemoSource()
        with served('chapitre 1 chapitre 2 volume 1') as fetch:
            self.assertEqual(sorted(source.discover(SERIES)), [Decimal(1), Decimal(2)])
            self.assertEqual(list(source.discover_volumes(SERIES)), [Decimal(1)])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(source.parsed, 1)

    def test_the_cache_expires(self):
        source = DemoSource(ttl=0)
        with served('chapitre 1') as fetch:
            source.discover(SERIES)
            source.discover(SERIES)
        self.assertEqual(fetch.call_count, 2)

    def test_callers_cannot_alter_the_cached_list(self):
        source = DemoSource()
        with served('chapitre 1'):
            source.discover(SERIES).clear()
            self.assertEqual(list(source.discover(SERIES)), [Decimal(1)])

    def test_a_volume_only_series_is_not_an_error_but_an_empty_page_is(self):
        source = DemoSource()
        with served('volume 1'):
            self.assertEqual(source.discover(SERIES), {})
            self.assertEqual(list(source.discover_volumes(SERIES)), [Decimal(1)])
        with served('<p>rien</p>'), self.assertRaises(RuntimeError):
            DemoSource().discover(SERIES)

    def test_meta_reads_title_and_cover_and_never_raises(self):
        source = DemoSource()
        with served('<meta property="og:image" content="/c.jpg"><h1>Logo</h1><h1 class="titre">Ma Série</h1>'):
            self.assertEqual(source.meta(SERIES), {'cover': 'https://demo.example/c.jpg', 'title': 'Ma Série'})
        with patch('bunko.sources.web.http.fetch', side_effect=RuntimeError('panne')):
            self.assertEqual(source.meta(SERIES), {'cover': None, 'title': None})

    def test_preview_reads_the_page_then_asks_the_site_for_its_images(self):
        with served('https://demo.example/img/1.jpg https://demo.example/img/2.png https://pub.example/img/3.jpg'):
            self.assertEqual(
                DemoSource().preview_images('https://demo.example/c1'),
                ['https://demo.example/img/1.jpg', 'https://demo.example/img/2.png'],
            )

    def test_image_rule_wants_https_site_domain_path_and_an_image_extension(self):
        source = DemoSource()
        self.assertTrue(source.accepts_image('https://demo.example/img/a.webp'))
        self.assertTrue(source.accepts_image('https://c.cdn.example/img/a.JPG'))
        for url in (
            'http://demo.example/img/a.jpg',
            'https://pub.example/img/a.jpg',
            'https://demo.example/autre/a.jpg',
            'https://demo.example/img/a.js',
            'https://demo.example/img/a',
            'https://evildemo.example/img/a.jpg',
        ):
            self.assertFalse(source.accepts_image(url), url)

    def test_without_a_path_prefix_any_path_of_the_site_is_fine(self):
        sushi = sources.by_id('sushiscan')
        self.assertTrue(sushi.accepts_image('https://c.sushiscan.net/wp-content/uploads95/a.webp'))
        self.assertFalse(sushi.accepts_image('https://pub.example/a.webp'))
        self.assertFalse(sources.by_id('mangas-origines').accepts_image('https://mangas-origines.fr/wp-content/uploads/logo.png'))


class RealSourcesUseTheBase(unittest.TestCase):
    def test_both_html_sources_share_the_base_and_its_capabilities(self):
        for source_id in ('mangas-origines', 'sushiscan'):
            source = sources.by_id(source_id)
            self.assertIsInstance(source, HttpSource)
            for protocol in (HttpImageSource, PreviewCapableSource, VolumeCapableSource):
                self.assertIsInstance(source, protocol, (source_id, protocol))

    def test_the_series_list_is_no_longer_kept_forever(self):
        source = sources.by_id('mangas-origines')
        source._listings.clear()
        page = '<a href="https://mangas-origines.fr/oeuvre/x/chapitre-1/">1</a>'
        with (
            patch('bunko.sources.web.http.fetch', return_value=(page.encode(), 'text/html')) as fetch,
            patch.object(source._listings, 'ttl', 0),
        ):
            source.discover('https://mangas-origines.fr/oeuvre/x/')
            source.discover('https://mangas-origines.fr/oeuvre/x/')
        self.assertEqual(fetch.call_count, 2)
        source._listings.clear()


if __name__ == '__main__':
    unittest.main()
