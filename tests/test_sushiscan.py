"""Sushi-Scan : reconnaissance d'URL, recherche, chapitres et planches, sur du HTML représentatif (sans réseau)."""

import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import sources
from bunko.sources.contracts import HttpImageSource, PreviewCapableSource

CARD = """<div class="bs"><div class="bsx"><a href="{url}" title="{title}"><div class="limit">
<span class="typename {kind}">{kind}</span><img src="{cover}" alt="{title}"/></div></a></div></div>"""

SEARCH_PAGE = (
    '<aside><div class="bs"><div class="bsx"><a href="https://sushiscan.net/catalogue/populaire/" title="Populaire">'
    '<img src="/p.jpg"/></a></div></div></aside>'
    '<div class="listupd">'
    + CARD.format(
        url='https://sushiscan.net/catalogue/berserk/', title='Berserk', kind='Manga', cover='/wp-content/uploads/b.jpg'
    )
    + CARD.format(url='https://sushiscan.net/catalogue/roman/', title='Un roman', kind='Light Novel', cover='/r.jpg')
    + CARD.format(url='https://autre.example/catalogue/x/', title='Ailleurs', kind='Manga', cover='/x.jpg')
    + CARD.format(
        url='https://sushiscan.net/catalogue/berserk-of-gluttony/', title='Berserk &#8211; Gluttony', kind='Manga', cover='/g.jpg'
    )
    + '</div><div class="footer"><div class="bsx"><a href="https://sushiscan.net/catalogue/pied/" title="Pied"></a></div></div>'
)


def li(label, href):
    return f'<li data-num="{label}"><div class="chbox"><div class="eph-num"><a href="{href}"><span>{label}</span></a></div></div></li>'


SERIES_PAGE = (
    '<meta property="og:image" content="https://sushiscan.net/wp-content/uploads/Berserk-Cov.jpg">'
    '<h1 class="entry-title" itemprop="name">Berserk</h1>'
    '<div class="eplister" id="chapterlist"><ul>'
    + li('Chapitre 383', 'https://sushiscan.net/berserk-chapitre-383/')
    + li('Volume 42', 'https://sushiscan.net/berserk-volume-42/')
    + li('Chapitre 12.5', 'https://sushiscan.net/berserk-chapitre-12-5/')
    + li('Chapitre 2', 'https://sushiscan.net/berserk-chapitre-2/')
    + li('Chapitre 9', 'https://autre.example/berserk-chapitre-9/')
    + li('Prologue', 'https://sushiscan.net/berserk-prologue/')
    + '</ul></div>'
)


def reader_page(images, default='Server 1'):
    data = {'post_id': 1, 'sources': [{'source': 'Server 1', 'images': images}], 'defaultSource': default}
    return f'<script>ts_reader.run({json.dumps(data)});</script><p>suite</p>'.encode()


class SushiScanSource(unittest.TestCase):
    def setUp(self):
        self.source = sources.by_id('sushiscan')

    def test_registered_with_expected_capabilities(self):
        self.assertIsNotNone(self.source)
        self.assertIsInstance(self.source, HttpImageSource)
        self.assertIsInstance(self.source, PreviewCapableSource)
        self.assertIs(sources.for_url('https://sushiscan.net/catalogue/berserk/'), self.source)
        self.assertIs(sources.for_slug('sushiscan:berserk'), self.source)
        self.assertEqual(self.source.images_dir('sushiscan:berserk').parts[-3:], ('sushiscan', 'berserk', 'images'))

    def test_parse_url_accepts_catalogue_pages_only(self):
        canon = ('https://sushiscan.net/catalogue/berserk/', 'sushiscan:berserk')
        for path in ('/catalogue/berserk', '/catalogue/Berserk/'):
            self.assertEqual(self.source.parse_url(urlparse('https://sushiscan.net' + path)), canon)
        for path in ('/', '/berserk-chapitre-383/', '/catalogue/', '/catalogue/a/b/'):
            self.assertIsNone(self.source.parse_url(urlparse('https://sushiscan.net' + path)))

    def test_search_reads_only_result_cards_of_the_listing(self):
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(SEARCH_PAGE.encode(), 'text/html')):
            hits = self.source.search('berserk')
        self.assertEqual(
            [h['title'] for h in hits], ['Berserk', 'Berserk – Gluttony']
        )  # ni barre latérale, ni roman, ni autre site, ni pied
        self.assertEqual(hits[0]['url'], 'https://sushiscan.net/catalogue/berserk/')
        self.assertEqual(hits[0]['cover'], 'https://sushiscan.net/wp-content/uploads/b.jpg')
        self.assertTrue(all(h['source'] == 'Sushi-Scan' for h in hits))

    def test_search_without_result_is_empty(self):
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(b'<div class="listupd"></div>', 'text/html')):
            self.assertEqual(self.source.search('zzz'), [])

    def test_meta_reads_title_and_cover(self):
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(SERIES_PAGE.encode(), 'text/html')):
            meta = self.source.meta('https://sushiscan.net/catalogue/berserk/')
        self.assertEqual(meta, {'cover': 'https://sushiscan.net/wp-content/uploads/Berserk-Cov.jpg', 'title': 'Berserk'})
        with patch('bunko.sources.sushiscan.http.fetch', side_effect=RuntimeError('panne')):
            self.assertEqual(self.source.meta('https://sushiscan.net/catalogue/berserk/'), {'cover': None, 'title': None})

    def test_discover_and_discover_volumes_split_the_list(self):
        self.source._listing_cache = None
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(SERIES_PAGE.encode(), 'text/html')) as fetch:
            chapters = self.source.discover('https://sushiscan.net/catalogue/berserk/')
            volumes = self.source.discover_volumes('https://sushiscan.net/catalogue/berserk/')
        self.assertEqual(
            chapters,
            {
                Decimal('383'): 'https://sushiscan.net/berserk-chapitre-383/',
                Decimal('12.5'): 'https://sushiscan.net/berserk-chapitre-12-5/',
                Decimal('2'): 'https://sushiscan.net/berserk-chapitre-2/',
            },
        )
        self.assertEqual(volumes, {Decimal('42'): 'https://sushiscan.net/berserk-volume-42/'})
        self.assertEqual(fetch.call_count, 1, 'la page de la série n’est lue qu’une fois pour les deux')

    def test_discover_refuses_ambiguous_numbers(self):
        twice = (
            '<ul>'
            + li('Chapitre 3', 'https://sushiscan.net/a-chapitre-3/')
            + li('Chapitre 3', 'https://sushiscan.net/b-chapitre-3/')
            + '</ul>'
        )
        twice_volume = (
            '<ul>'
            + li('Volume 1', 'https://sushiscan.net/a-volume-1/')
            + li('Volume 1', 'https://sushiscan.net/b-volume-1/')
            + '</ul>'
        )
        for page in (twice, twice_volume):
            self.source._listing_cache = None
            with patch('bunko.sources.sushiscan.http.fetch', return_value=(page.encode(), 'text/html')):
                with self.assertRaises(RuntimeError):
                    self.source.discover('https://sushiscan.net/catalogue/berserk/')

    def test_volume_only_series_has_no_chapter_but_is_not_an_error(self):
        page = (
            '<ul>'
            + li('Volume 1', 'https://sushiscan.net/a-volume-1/')
            + li('Volume 2', 'https://sushiscan.net/a-volume-2/')
            + '</ul>'
        )
        self.source._listing_cache = None
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(page.encode(), 'text/html')):
            self.assertEqual(self.source.discover('https://sushiscan.net/catalogue/a/'), {})
            self.assertEqual(
                sorted(self.source.discover_volumes('https://sushiscan.net/catalogue/a/')), [Decimal('1'), Decimal('2')]
            )

    def test_page_without_chapter_nor_volume_is_an_error(self):
        self.source._listing_cache = None
        with patch('bunko.sources.sushiscan.http.fetch', return_value=(b'<p>rien</p>', 'text/html')):
            with self.assertRaises(RuntimeError):
                self.source.discover('https://sushiscan.net/catalogue/a/')

    def test_chapter_images_in_reading_order_from_reader_json(self):
        images = [f'https://c.sushiscan.net/wp-content/uploads95/B-0{i}.webp' for i in (1, 2, 3)]
        self.assertEqual(self.source.chapter_image_urls('https://sushiscan.net/b-chapitre-1/', reader_page(images)), images)

    def test_chapter_images_ignore_foreign_hosts_duplicates_and_non_images(self):
        mixed = [
            'https://c.sushiscan.net/a.webp',
            'https://c.sushiscan.net/a.webp',
            'https://pub.example/track.png',
            'http://c.sushiscan.net/insecure.png',
            'https://c.sushiscan.net/script.js',
            'https://c.sushiscan.net/b.png',
        ]
        self.assertEqual(
            self.source.chapter_image_urls('p', reader_page(mixed)),
            ['https://c.sushiscan.net/a.webp', 'https://c.sushiscan.net/b.png'],
        )

    def test_chapter_without_reader_or_images_gives_nothing(self):
        for content in (b'<html>rien</html>', b'ts_reader.run({pas du json', reader_page([])):
            self.assertEqual(self.source.chapter_image_urls('p', content), [])


if __name__ == '__main__':
    unittest.main()
