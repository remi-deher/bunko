"""MangaDex : reconnaissance d'URL, recherche, découverte et images, sur des réponses d'API simulées (sans réseau)."""

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import sources
from bunko.sources import mangadex
from bunko.sources.contracts import CustomChapterDownloader, PreviewCapableSource

MANGA = '32d76d19-8a05-4db0-9fc2-e0b0648fe9d0'
CHAPTER = '67444b0e-d812-464c-872b-5c63635edaa3'


def chapter(cid, number, pages=20, external=None, readable=None):
    when = readable or (datetime.now(UTC) - timedelta(days=1)).isoformat()
    return {
        'id': cid,
        'attributes': {'chapter': number, 'pages': pages, 'externalUrl': external, 'readableAt': when},
    }


class Api:
    """Remplace `http.fetch` : renvoie le JSON choisi par chemin et garde les requêtes reçues."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, referer=None, retries=3, max_bytes=0):
        parsed = urlparse(url)
        self.calls.append((parsed.path, parse_qs(parsed.query)))
        body = self.routes[parsed.path]
        return json.dumps(body(parse_qs(parsed.query)) if callable(body) else body).encode(), 'application/json'


class MangaDexSource(unittest.TestCase):
    def setUp(self):
        self.source = sources.by_id('mangadex')
        patcher = patch('bunko.sources.mangadex.time.sleep')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registered_with_expected_capabilities(self):
        self.assertIsNotNone(self.source)
        self.assertIsInstance(self.source, CustomChapterDownloader)
        self.assertIsInstance(self.source, PreviewCapableSource)
        self.assertIs(sources.for_url(f'https://mangadex.org/title/{MANGA}'), self.source)
        self.assertIs(sources.for_slug(f'mangadex:{MANGA}'), self.source)

    def test_parse_url_accepts_title_pages_only(self):
        canon = (f'https://mangadex.org/title/{MANGA}', f'mangadex:{MANGA}')
        for path in (f'/title/{MANGA}', f'/title/{MANGA}/', f'/title/{MANGA.upper()}/solo-leveling'):
            self.assertEqual(self.source.parse_url(urlparse('https://mangadex.org' + path)), canon)
        for path in ('/', f'/chapter/{CHAPTER}', '/title/pas-un-uuid', f'/title/{MANGA}/a/b'):
            self.assertIsNone(self.source.parse_url(urlparse('https://mangadex.org' + path)))

    def test_title_prefers_french_then_english_over_romanised(self):
        pick = mangadex.pick_title
        self.assertEqual(pick({'title': {'ko-ro': 'Na Honjaman'}, 'altTitles': [{'en': 'Solo Leveling'}]}), 'Solo Leveling')
        self.assertEqual(pick({'title': {'en': 'X'}, 'altTitles': [{'fr': 'Titre FR'}]}), 'Titre FR')
        self.assertEqual(pick({'title': {'ja-ro': 'Seul'}, 'altTitles': []}), 'Seul')

    def test_chapter_number_rejects_extras_and_oneshots(self):
        self.assertEqual(mangadex.chapter_number('12'), Decimal('12'))
        self.assertEqual(mangadex.chapter_number('164.2'), Decimal('164.2'))
        for value in (None, '', 'Extra', '1-2', '-1'):
            self.assertIsNone(mangadex.chapter_number(value))

    def test_search_keeps_only_series_with_chapters_and_sets_cover(self):
        listing = {
            'data': [
                {'id': MANGA, 'attributes': {'title': {'en': 'Vide'}}, 'relationships': []},
                {
                    'id': 'ade0306c-f4b6-4890-9edb-1ddf04df2039',
                    'attributes': {'title': {'en': 'Plein'}},
                    'relationships': [{'type': 'cover_art', 'attributes': {'fileName': 'c.jpg'}}],
                },
            ]
        }
        feed = lambda q: {'total': 3}
        api = Api(
            {'/manga': listing, f'/manga/{MANGA}/feed': {'total': 0}, '/manga/ade0306c-f4b6-4890-9edb-1ddf04df2039/feed': feed}
        )
        with patch('bunko.sources.mangadex.http.fetch', api):
            hits = self.source.search('plein')
        self.assertEqual([h['title'] for h in hits], ['Plein'])
        self.assertEqual(hits[0]['url'], 'https://mangadex.org/title/ade0306c-f4b6-4890-9edb-1ddf04df2039')
        self.assertTrue(hits[0]['cover'].endswith('/c.jpg.256.jpg'))
        self.assertEqual(api.calls[0][1]['availableTranslatedLanguage[]'], ['fr'])

    def test_discover_skips_external_empty_scheduled_and_extra_chapters(self):
        future = (datetime.now(UTC) + timedelta(days=5)).isoformat()
        items = [
            chapter('a' * 8 + '-0000-0000-0000-' + '0' * 12, '1', pages=10),
            chapter('b' * 8 + '-0000-0000-0000-' + '0' * 12, '1', pages=25),  # même numéro : la version la plus complète
            chapter('c' * 8 + '-0000-0000-0000-' + '0' * 12, '2', external='https://exemple.fr/2'),
            chapter('d' * 8 + '-0000-0000-0000-' + '0' * 12, '3', pages=0),
            chapter('e' * 8 + '-0000-0000-0000-' + '0' * 12, '4', readable=future),
            chapter('f' * 8 + '-0000-0000-0000-' + '0' * 12, None),
            chapter('1' * 8 + '-0000-0000-0000-' + '0' * 12, '5.5'),
        ]
        api = Api({f'/manga/{MANGA}/feed': {'data': items, 'total': len(items)}})
        with patch('bunko.sources.mangadex.http.fetch', api):
            found = self.source.discover(f'https://mangadex.org/title/{MANGA}')
        self.assertEqual(sorted(found), [Decimal('1'), Decimal('5.5')])
        self.assertEqual(found[Decimal('1')], 'https://mangadex.org/chapter/' + 'b' * 8 + '-0000-0000-0000-' + '0' * 12)
        self.assertEqual(api.calls[0][1]['includeExternalUrl'], ['0'])

    def test_discover_follows_pagination(self):
        pages = {
            '0': [chapter('a' * 8 + '-0000-0000-0000-' + '0' * 12, '1')],
            '1': [chapter('b' * 8 + '-0000-0000-0000-' + '0' * 12, '2')],
        }
        api = Api({f'/manga/{MANGA}/feed': lambda q: {'data': pages[q['offset'][0]], 'total': 2}})
        with patch('bunko.sources.mangadex.http.fetch', api):
            self.assertEqual(sorted(self.source.discover(f'https://mangadex.org/title/{MANGA}')), [Decimal('1'), Decimal('2')])

    def test_discover_without_hosted_chapter_is_an_error(self):
        api = Api({f'/manga/{MANGA}/feed': {'data': [], 'total': 0}})
        with patch('bunko.sources.mangadex.http.fetch', api), self.assertRaises(RuntimeError):
            self.source.discover(f'https://mangadex.org/title/{MANGA}')

    def test_chapter_images_come_from_at_home(self):
        data = {'baseUrl': 'https://cdn.example', 'chapter': {'hash': 'abc', 'data': ['1.png', '2.png']}}
        api = Api({f'/at-home/server/{CHAPTER}': data})
        with patch('bunko.sources.mangadex.http.fetch', api):
            urls = self.source.preview_images(f'https://mangadex.org/chapter/{CHAPTER}')
        self.assertEqual(urls, ['https://cdn.example/data/abc/1.png', 'https://cdn.example/data/abc/2.png'])
        with self.assertRaises(RuntimeError):
            self.source.preview_images('https://mangadex.org/title/' + MANGA)

    def test_user_agent_is_honest_for_mangadex_hosts_only(self):
        from bunko import http

        for url in ('https://api.mangadex.org/manga', 'https://uploads.mangadex.org/covers/x.jpg', 'https://mangadex.org/'):
            self.assertEqual(http.user_agent_for(url), 'Bunko/1.0')
        for url in ('https://sushiscan.net/', 'https://evilmangadex.org/', 'https://mangadex.org.evil.example/'):
            self.assertEqual(http.user_agent_for(url), http.HEADERS['User-Agent'])

    def test_blocked_api_gives_readable_error(self):
        with patch('bunko.sources.mangadex.http.fetch', return_value=(b'<html>challenge</html>', 'text/html')):
            with self.assertRaises(RuntimeError) as ctx:
                self.source.search('x')
        self.assertIn('MangaDex', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
