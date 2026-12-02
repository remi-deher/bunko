"""Aides communes des adaptateurs de sources (`bunko.sources.base`)."""

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.sources.base import Source, add_unique, has_class, on_domains, squash, unit_number


class Demo(Source):
    id, name, hosts = 'aide', 'Aide', ('aide.example',)


class Helpers(unittest.TestCase):
    def test_text_and_html_helpers(self):
        self.assertEqual(squash('  Solo \n Leveling  '), 'Solo Leveling')
        self.assertEqual(squash(None), '')
        self.assertTrue(has_class({'class': 'card ori-card-title'}, 'ori-card-title'))
        self.assertFalse(has_class({'class': 'ori-card-titles'}, 'ori-card-title'))
        self.assertFalse(has_class({}, 'x'))

    def test_domains_include_subdomains_only(self):
        self.assertTrue(on_domains('https://cdn.site.example/a.jpg', ('site.example',)))
        self.assertTrue(on_domains('https://SITE.example/a.jpg', ('site.example',)))
        self.assertFalse(on_domains('https://evilsite.example/a.jpg', ('site.example',)))

    def test_numbers_and_ambiguity(self):
        self.assertEqual(unit_number('12', '5'), Decimal('12.5'))
        self.assertEqual(unit_number('7'), Decimal(7))
        found: dict = {}
        add_unique(found, Decimal(1), 'u1')
        add_unique(found, Decimal(1), 'u1')  # même adresse : accepté
        with self.assertRaisesRegex(RuntimeError, 'plusieurs URL trouvées pour le volume 1'):
            add_unique(found, Decimal(1), 'u2', 'le volume')

    def test_search_hit(self):
        source = Demo()
        hit = source.hit('https://aide.example/s/x', '  Un   titre ' + 'x' * 200, '/c.jpg', chapters=12)
        self.assertEqual(hit['source'], 'Aide')
        self.assertEqual(len(hit['title']), 120)
        self.assertEqual(hit['cover'], 'https://aide.example/c.jpg')
        self.assertEqual(hit['chapters'], 12)
        bare = source.hit('https://aide.example/s/y', 'Titre', 'javascript:alert(1)')
        self.assertNotIn('cover', bare)  # adresse de couverture invalide : écartée
        self.assertNotIn('chapters', bare)


if __name__ == '__main__':
    unittest.main()
