"""Mangas Origines : liste des chapitres (préfixe « z- », volumes) et planches en lecture « page par page » (sans réseau)."""

import os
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

SERIES = 'https://mangas-origines.fr/oeuvre/berserk/'
DATA = 'https://mangas-origines.fr/wp-content/uploads/WP-manga/data/manga_x/abc/'


def links(*names):
    return ''.join(f'<a href="{SERIES}{n}/">{n}</a>' for n in names)


def img(name):
    return f'<img class="wp-manga-chapter-img" data-src="{DATA}{name}">'


def paged_page(names):
    array = '[' + ','.join('"' + (DATA + n).replace('/', '\\/') + '"' for n in names) + ']'
    return (
        f'<div class="reading-content">{img(names[0])}<script id="chapter_preloaded_images">\n'
        f'var chapter_preloaded_images = {array}, chapter_images_per_page = 1;\n</script></div>'
    ).encode()


class MangasOrigines(unittest.TestCase):
    def setUp(self):
        self.source = sources.by_id('mangas-origines')
        self.source._series_cache.clear()  # `discover` mémorise par adresse de série

    def discover(self, html):
        with patch('bunko.sources.mangas_origines.http.fetch', return_value=(html.encode(), 'text/html')):
            return self.source.discover(SERIES)

    def test_chapters_accept_z_prefix_and_ignore_volumes(self):
        found = self.discover(links('volume-1', 'volume-2', 'z-chapitre-379', 'z-chapitre-380', 'chapitre-12-5', 'feed'))
        self.assertEqual(sorted(found), [Decimal('12.5'), Decimal('379'), Decimal('380')])
        self.assertEqual(found[Decimal('380')], SERIES + 'z-chapitre-380/')

    def test_same_number_under_two_urls_is_refused(self):
        with self.assertRaises(RuntimeError):
            self.discover(links('chapitre-5', 'z-chapitre-5'))

    def test_volumes_are_exposed_apart_from_chapters(self):
        html = links('volume-1', 'volume-2', 'volume-2-5', 'z-chapitre-380', 'chapitre-12', 'feed')
        with patch('bunko.sources.mangas_origines.http.fetch', return_value=(html.encode(), 'text/html')):
            chapters = self.source.discover(SERIES)
            volumes = self.source.discover_volumes(SERIES)
        self.assertEqual(sorted(chapters), [Decimal('12'), Decimal('380')])
        self.assertEqual(sorted(volumes), [Decimal('1'), Decimal('2'), Decimal('2.5')])
        self.assertEqual(volumes[Decimal('2.5')], SERIES + 'volume-2-5/')

    def test_volume_only_series_has_no_chapter_but_is_not_an_error(self):
        with patch(
            'bunko.sources.mangas_origines.http.fetch', return_value=(links('volume-1', 'volume-2').encode(), 'text/html')
        ):
            self.assertEqual(self.source.discover(SERIES), {})
            self.assertEqual(sorted(self.source.discover_volumes(SERIES)), [Decimal('1'), Decimal('2')])

    def test_page_without_chapter_nor_volume_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.discover('<p>rien</p>')

    def test_underscore_part_is_a_decimal_unless_the_number_already_exists(self):
        found = self.discover(links('chapitre-404', 'chapitre-404_1', 'chapitre-405_1', 'chapitre-152-1', 'chapitre-152_1'))
        self.assertEqual(sorted(found), [Decimal('152.1'), Decimal('404'), Decimal('404.1'), Decimal('405.1')])
        self.assertEqual(found[Decimal('152.1')], SERIES + 'chapitre-152-1/')  # la forme habituelle l'emporte, sans erreur

    def test_discover_fetches_the_page_once_for_chapters_and_volumes(self):
        with patch(
            'bunko.sources.mangas_origines.http.fetch', return_value=(links('chapitre-1', 'volume-1').encode(), 'text/html')
        ) as fetch:
            self.source.discover(SERIES)
            self.source.discover_volumes(SERIES)
        self.assertEqual(fetch.call_count, 1)

    def test_paged_reader_gives_whole_chapter_from_preloaded_array(self):
        names = [f'{i:02d}.jpg' for i in range(1, 6)]
        self.assertEqual(self.source.chapter_image_urls(SERIES + 'chapitre-1/', paged_page(names)), [DATA + n for n in names])

    def test_list_reader_is_unchanged(self):
        page = ('<div>' + ''.join(img(f'{i:02d}.jpg') for i in range(1, 4)) + '</div>').encode()
        self.assertEqual(
            self.source.chapter_image_urls(SERIES + 'chapitre-1/', page), [DATA + f'{i:02d}.jpg' for i in range(1, 4)]
        )

    def test_preloaded_array_ignores_foreign_hosts_and_bad_json(self):
        mixed = paged_page(['01.jpg', '02.jpg', '03.jpg']).replace(
            b'"https:\\/\\/mangas-origines.fr', b'"https:\\/\\/pub.example', 1
        )
        self.assertEqual(self.source.chapter_image_urls('p', mixed), [DATA + '02.jpg', DATA + '03.jpg'])
        broken = (
            b'<img data-src="' + (DATA + '01.jpg').encode() + b'"><script>var chapter_preloaded_images = [pas du json];</script>'
        )
        self.assertEqual(self.source.chapter_image_urls('p', broken), [DATA + '01.jpg'])


if __name__ == '__main__':
    unittest.main()
