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


if __name__ == '__main__':
    unittest.main()
