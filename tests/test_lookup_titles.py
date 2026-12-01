"""Titres de Mangas Origines : le texte du lien d'une carte mélange note, titre, genre et type."""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko import http
from bunko.sources import mangas_origines as mo
from bunko.sources.web import PageMeta

CARD = """<a class="ori-card ori-cat-card" href="https://mangas-origines.fr/oeuvre/826-solo-leveling/"><span class="ori-card-cover"><img src="https://mangas-origines.fr/x.webp" alt="Solo Leveling" loading="lazy"><span class="ori-cat-note"><svg width="9" height="9" aria-hidden="true"><path d="M1 1"/></svg>4.8</span><span class="ori-cat-dot st-termine" title="Terminé"></span></span><span class="ori-card-title">Solo Leveling</span><span class="ori-card-sub">Action · Manhwa</span></a>"""
ARISE = """<a class="ori-card" href="https://mangas-origines.fr/oeuvre/solo-leveling-arise-hunters-origins/"><span class="ori-card-cover"><img alt="Solo Leveling Arise : Hunters Origins"><span class="ori-cat-note">4.2</span></span><span class="ori-card-title">Solo Leveling Arise : Hunters Origins</span><span class="ori-card-sub">Action · Manhwa</span></a>"""


def parse(html):
    p = mo.Parser()
    p.feed(html)
    return p.links


class ParserTitles(unittest.TestCase):
    def test_title_comes_from_the_title_element(self):
        links = parse(CARD + ARISE)
        self.assertEqual(
            links,
            {
                'https://mangas-origines.fr/oeuvre/826-solo-leveling/': 'Solo Leveling',
                'https://mangas-origines.fr/oeuvre/solo-leveling-arise-hunters-origins/': 'Solo Leveling Arise : Hunters Origins',
            },
        )

    def test_cover_alt_when_no_title_element(self):
        html = '<a href="https://mangas-origines.fr/oeuvre/x-y/"><img alt="X Y"><span>4.1</span><span>Action · Manhwa</span></a>'
        self.assertEqual(parse(html), {'https://mangas-origines.fr/oeuvre/x-y/': 'X Y'})

    def test_plain_text_fallback_drops_the_rating(self):
        html = '<a href="https://mangas-origines.fr/oeuvre/abc/">4.8 Titre Simple</a>'
        self.assertEqual(parse(html), {'https://mangas-origines.fr/oeuvre/abc/': 'Titre Simple'})

    def test_clean_title_wins_over_a_longer_noisy_duplicate(self):
        noisy = '<a href="https://mangas-origines.fr/oeuvre/826-solo-leveling/">Derniers chapitres : Solo Leveling Chapitre 200 il y a 2 jours</a>'
        self.assertEqual(parse(noisy + CARD)['https://mangas-origines.fr/oeuvre/826-solo-leveling/'], 'Solo Leveling')
        self.assertEqual(parse(CARD + noisy)['https://mangas-origines.fr/oeuvre/826-solo-leveling/'], 'Solo Leveling')

    def test_other_links_are_ignored(self):
        self.assertEqual(
            parse(
                '<a href="https://autre.fr/oeuvre/x/"><span class="ori-card-title">Pas moi</span></a><a href="https://mangas-origines.fr/genre/action/">Action</a>'
            ),
            {},
        )

    def test_search_filter_uses_the_clean_title(self):
        orig = http.fetch
        http.fetch = lambda url, **kw: ((CARD + ARISE).encode(), 'text/html')
        try:
            res = mo.MangasOrigines().search('solo leveling')
        finally:
            http.fetch = orig
        self.assertEqual([r['title'] for r in res], ['Solo Leveling', 'Solo Leveling Arise : Hunters Origins'])


class PageTitle(unittest.TestCase):
    def meta(self, html):
        p = PageMeta(None, mo.OG_TITLE_SUFFIX)
        p.feed(html)
        return p

    def test_h1_is_preferred(self):
        p = self.meta(
            '<head><meta property="og:title" content="The Beginning After the End Scan FR - Lire le manga sur Mangas Origines"><meta property="og:image" content="https://x/c.jpg"></head><body><h1>\n  The Beginning After the End </h1><h1>Autre</h1></body>'
        )
        self.assertEqual(p.title(), 'The Beginning After the End')
        self.assertEqual(p.cover, 'https://x/c.jpg')

    def test_og_title_without_site_suffix(self):
        p = self.meta('<meta property="og:title" content="Ma Série Scan FR - Lire le manga sur Mangas Origines">')
        self.assertEqual(p.title(), 'Ma Série')

    def test_no_title(self):
        self.assertIsNone(self.meta('<p>rien</p>').title())


if __name__ == '__main__':
    unittest.main(verbosity=2)
