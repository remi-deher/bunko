"""Attente de vérification, refus, délai maximal et pagination, avec un navigateur simulé (aucun réseau)."""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko import waiting as W
from bunko.sources.epsilonsoft import session as E


class Clock:
    def __init__(s):
        s.t = 0.0

    def monotonic(s):
        return s.t

    def sleep(s, x):
        s.t += x


class FakeBrowser:
    """Page de vérification jusqu'à `challenge_for` secondes, puis liste paginée."""

    def __init__(s, clock, challenge_for=0, denied=False, pages=(('1', '2'),), stuck=False):
        s.clock, s.cf, s.denied, s.pages, s.i, s.stuck = clock, challenge_for, denied, pages, 0, stuck
        s.navigations = 0
        s.evals = 0

    def navigate(s, url, cloudflare=False):
        s.navigations += 1

    def links(s):
        return ['https://epsilonsoft.to/serie/x/chapter/chapter-' + c for c in s.pages[s.i]]

    def evaluate(s, script):
        s.evals += 1
        waiting = s.clock.t < s.cf
        if 'count:' in script:
            if s.denied:
                return {'count': 0, 'title': 'Attention Required!', 'text': 'Sorry, you have been blocked'}
            if waiting or s.stuck:
                return {'count': 0, 'title': 'Un instant…', 'text': 'Vérification de sécurité en cours'}
            return {'count': len(s.links()), 'title': 'x', 'text': ''}
        if 'links:a.map' in script:
            return {'links': s.links(), 'buttons': 1 if s.i < len(s.pages) - 1 else 0, 'nextDisabled': False}
        if 'click()' in script:
            s.i += 1
            return None
        if 'map(x=>x.href)' in script:
            return s.links()
        raise AssertionError(script[:60])


def make(**kw):
    clock = Clock()
    E.time = W.time = clock  # la session et ses attentes (bunko.waiting) suivent l'horloge simulée
    sess = E.EpsilonSession.__new__(E.EpsilonSession)
    sess.browser = FakeBrowser(clock, **kw)
    sess.navigate = lambda u: sess.browser.navigate(u, cloudflare=True)
    return sess, clock


class T(unittest.TestCase):
    def tearDown(self):
        import time

        E.time = W.time = time

    def test_challenge_longer_than_35s_then_ok_same_session(self):
        s, c = make(challenge_for=50)
        events = []
        r = s.discover('https://epsilonsoft.to/serie/x', progress=lambda **k: events.append(k['phase']))
        self.assertEqual(len(r), 2)
        self.assertEqual(s.browser.navigations, 1)  # une seule ouverture, pas de rechargement
        self.assertIn('challenge', events)
        self.assertEqual(events[0], 'open')
        self.assertGreaterEqual(c.t, 50)

    def test_challenge_until_timeout(self):
        s, c = make(stuck=True)
        with self.assertRaises(RuntimeError) as cm:
            s.discover('https://epsilonsoft.to/serie/x')
        self.assertIn('accès n’a pas été obtenu', str(cm.exception))
        self.assertIn('90', str(cm.exception))
        self.assertGreaterEqual(c.t, 90)
        self.assertLess(c.t, 95)
        self.assertEqual(s.browser.navigations, 1)

    def test_stop_interrupts_without_waiting_out_the_challenge(self):
        s, c = make(challenge_for=50)
        with self.assertRaisesRegex(RuntimeError, 'annulée'):
            s.discover('https://epsilonsoft.to/serie/x', stop=lambda: True)
        self.assertEqual(c.t, 0)
        self.assertEqual(s.browser.navigations, 1)

    def test_explicit_refusal_stops_immediately(self):
        s, c = make(denied=True)
        with self.assertRaises(RuntimeError) as cm:
            s.discover('https://epsilonsoft.to/serie/x')
        self.assertIn('refusé', str(cm.exception))
        self.assertEqual(c.t, 0)
        self.assertEqual(s.browser.evals, 1)

    def test_pagination(self):
        s, _ = make(pages=(('1', '2', '3'), ('4', '5', '6'), ('7', '8')))
        ph = []
        r = s.discover('https://epsilonsoft.to/serie/x', progress=lambda **k: ph.append(k))
        self.assertEqual(sorted(map(int, r)), list(range(1, 9)))
        self.assertEqual([k['found'] for k in ph if k['phase'] == 'pages'], [3, 3, 2])

    def test_refresh_includes_new_chapter(self):
        s, _ = make()
        url = 'https://epsilonsoft.to/serie/x'
        self.assertEqual(len(s.discover(url)), 2)
        s.browser.pages = (('1', '2', '3'),)
        self.assertEqual(sorted(map(int, s.discover(url))), [1, 2, 3])

    def test_pagination_waits_while_links_are_empty(self):
        s, _ = make(pages=(('1', '2'), ('3', '4')))
        evaluate = s.browser.evaluate
        pending = [[], None]

        def loading(script):
            if s.browser.i and pending:
                if 'map(x=>x.href)' in script and 'links:a.map' not in script:
                    return pending.pop()
                self.fail('La liste de chapitres est encore en cours de chargement')
            return evaluate(script)

        s.browser.evaluate = loading
        self.assertEqual(len(s.discover('https://epsilonsoft.to/serie/x')), 4)

    def test_classify(self):
        self.assertEqual(E.EpsilonSession.classify('Just a moment...'), 'challenge')
        self.assertEqual(E.EpsilonSession.classify('Sorry, you have been blocked'), 'denied')
        self.assertEqual(E.EpsilonSession.classify('Chargement'), 'loading')


if __name__ == '__main__':
    unittest.main(verbosity=2)
