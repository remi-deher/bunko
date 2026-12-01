"""Résultats de recherche : couverture et nombre de chapitres facultatifs."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.sources.mangas_origines import MangasOrigines

CARD = (
    '<a href="https://mangas-origines.fr/oeuvre/overgeared/"><img data-src="https://mangas-origines.fr/wp-content/c.jpg" alt="Overgeared">'
    '<span class="ori-card-title">Overgeared</span></a>'
    '<a href="https://mangas-origines.fr/oeuvre/autre/"><span class="ori-card-title">Overgeared Autre</span></a>'
)


class MangasOriginesHits(unittest.TestCase):
    def test_cover_only_when_the_card_has_one(self):
        with patch('bunko.sources.mangas_origines.http.fetch', return_value=(CARD.encode(), None)):
            hits = {h['title']: h for h in MangasOrigines().search('overgeared')}
        self.assertEqual(hits['Overgeared']['cover'], 'https://mangas-origines.fr/wp-content/c.jpg')
        self.assertNotIn('cover', hits['Overgeared Autre'])
        self.assertNotIn('chapters', hits['Overgeared'])

    def test_single_result_redirect_gives_the_series_page_cover(self):
        page = (
            '<html><head><link rel="canonical" href="https://mangas-origines.fr/oeuvre/overgeared/" />'
            '<meta property="og:image" content="https://mangas-origines.fr/wp-content/uploads/o.jpg" />'
            '<meta property="og:title" content="Overgeared Scan FR - Lire le manga sur Mangas Origines" /></head>'
            '<body><h1>Overgeared</h1></body></html>'
        )
        with patch('bunko.sources.mangas_origines.http.fetch', return_value=(page.encode(), None)):
            hits = MangasOrigines().search('overgeared')
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]['url'], 'https://mangas-origines.fr/oeuvre/overgeared/')
        self.assertEqual(hits[0]['cover'], 'https://mangas-origines.fr/wp-content/uploads/o.jpg')


if __name__ == '__main__':
    unittest.main()
