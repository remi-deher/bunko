import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.sources.epsilonsoft import BASE, EpsilonSoft
from bunko.sources.epsilonsoft.session import EpsilonSession


class EpsilonSearch(unittest.TestCase):
    def setUp(self):
        self.session = Mock(classify=EpsilonSession.classify)
        self.browser = self.session.browser
        self.source = EpsilonSoft()
        self.url = BASE + '/library?search=Da+Wul'
        patcher = patch('bunko.sources.epsilonsoft._session', return_value=self.session)
        patcher.start()
        self.addCleanup(patcher.stop)

    def state(self, **kw):
        return {'url': self.url, 'app': True, 'links': [], **kw}

    def test_author_match_after_stale_page(self):
        title = 'Dungeon Reset'
        series = BASE + '/serie/dungeon-reset'
        links = [
            {'url': url, 'title': title}
            for url in (series, series + '?view=grid', series + '/chapter/1', 'https://other.invalid/serie/unrelated')
        ]
        self.browser.evaluate.side_effect = [
            self.state(url=BASE + '/library?search=old', empty=True),
            self.state(links=links),
        ]
        with patch('bunko.sources.epsilonsoft.time.sleep'):
            self.assertEqual(self.source.search('Da Wul'), [{'url': series, 'title': title, 'source': 'EpsilonSoft'}])
        self.browser.navigate.assert_called_once_with(self.url, timeout=60, cloudflare=True)

    def test_warm_session_skips_cloudflare_bypass(self):
        self.browser.evaluate.return_value = self.state(empty=True)
        with patch('bunko.sources.epsilonsoft.time.sleep'):
            self.source.search('Da Wul')
            self.source.search('Da Wul')
        first, second = self.browser.navigate.call_args_list
        self.assertTrue(first.kwargs['cloudflare'])
        self.assertEqual(first.kwargs['timeout'], 60)
        self.assertFalse(second.kwargs['cloudflare'])
        self.assertEqual(second.kwargs['timeout'], 30)

    def test_warm_starts_session_without_navigating(self):
        self.source.warm()
        self.browser.navigate.assert_not_called()

    def test_challenge_after_a_warm_session_uses_bypass_once(self):
        self.session.cleared = True
        self.browser.evaluate.side_effect = [
            self.state(app=False, text='Just a moment…'),
            self.state(empty=True),
        ]
        with patch('bunko.sources.epsilonsoft.time.sleep'):
            self.assertEqual(self.source.search('Da Wul'), [])
        self.assertFalse(self.browser.navigate.call_args_list[0].kwargs['cloudflare'])
        self.assertTrue(self.browser.navigate.call_args_list[1].kwargs['cloudflare'])

    def test_cover_and_chapter_count_are_kept_when_the_card_has_them(self):
        series = BASE + '/serie/overgeared'
        links = [
            {'url': series, 'title': 'Overgeared', 'cover': BASE + '/img/o.webp', 'chapters': '345'},
            {'url': BASE + '/serie/overgeared-remake', 'title': 'Overgeared (Remake)', 'cover': None, 'chapters': None},
        ]
        self.browser.evaluate.side_effect = [self.state(url=BASE + '/library?search=Overgeared', links=links)]
        with patch('bunko.sources.epsilonsoft.time.sleep'):
            hits = {h['title']: h for h in self.source.search('Overgeared')}
        self.assertEqual(hits['Overgeared']['cover'], BASE + '/img/o.webp')
        self.assertEqual(hits['Overgeared']['chapters'], 345)
        self.assertEqual(set(hits['Overgeared (Remake)']), {'url', 'title', 'source'})

    def test_explicit_empty_is_a_success(self):
        self.browser.evaluate.return_value = self.state(empty=True)
        self.assertEqual(self.source.search('Da Wul'), [])

    def test_unfinished_search_and_cloudflare_are_errors(self):
        for state, error in (
            (self.state(), 'à temps'),
            (self.state(app=False, text='Just a moment…'), 'vérification Cloudflare'),
            (self.state(app=False, text='Sorry, you have been blocked'), 'Cloudflare a refusé'),
            (self.state(failed=True), 'pas chargé'),
        ):
            with self.subTest(state=state):
                self.browser.evaluate.return_value = state
                with self.assertRaisesRegex(RuntimeError, error):
                    self.source.search('Da Wul', timeout=0)

    def test_refusal_reaches_search_api_without_caching_an_empty_list(self):
        from bunko.api.search import search_one
        from bunko.browser import pool
        from bunko.services import search as service

        self.browser.evaluate.return_value = self.state(app=False, text='Sorry, you have been blocked')
        with patch.dict(pool.WORKERS, clear=True), patch.object(service, 'SEARCH_CACHE') as cache:
            response = search_one('epsilonsoft', 'Da Wul', fresh=True)
        self.assertFalse(response['ok'])
        self.assertIn('Cloudflare a refusé', response['error'])
        cache.set.assert_not_called()
