"""Navigateurs persistants des sources (`bunko.browser.pool`) : un seul registre, des commandes nommées."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import sources
from bunko.browser import pool
from bunko.browser.commands import WorkerCommand
from bunko.services import search

EPS = 'https://epsilonsoft.to/serie/overgeared'
MO = 'https://mangas-origines.fr/oeuvre/solo-leveling/'


class Recorder:
    def __init__(self):
        self.calls, self.released = [], 0

    def call(self, cmd, q='', timeout=150, on_progress=None):
        self.calls.append((cmd, q, timeout))
        return [{'title': 'ok'}]

    def release_profile(self):
        self.released += 1


class BrowserPool(unittest.TestCase):
    def test_one_worker_per_source_that_needs_a_browser(self):
        self.assertEqual(set(pool.WORKERS), {s.id for s in sources.all() if s.needs_browser})
        self.assertIs(pool.worker_for_url(EPS), pool.WORKERS['epsilonsoft'])
        self.assertIsNone(pool.worker_for_url(MO))
        self.assertIsNone(pool.worker_for('mangas-origines'))
        self.assertFalse(hasattr(search, 'WORKERS'), 'le registre ne vit plus dans le service de recherche')

    def test_commands_are_named_and_arguments_encoded(self):
        rec = Recorder()
        with patch.dict(pool.WORKERS, {'epsilonsoft': rec}):
            self.assertEqual(pool.search('epsilonsoft', 'solo'), [{'title': 'ok'}])
            pool.capture('epsilonsoft', 'https://epsilonsoft.to/c/1', Path('/tmp/apercu'), timeout=9, height=96000)
        (cmd1, q1, _), (cmd2, q2, timeout) = rec.calls
        self.assertEqual((cmd1, q1), (WorkerCommand.SEARCH, 'solo'))
        self.assertEqual(cmd2, WorkerCommand.CAPTURE)
        self.assertEqual(json.loads(q2), {'page': 'https://epsilonsoft.to/c/1', 'folder': '/tmp/apercu', 'height': 96000})
        self.assertEqual(timeout, 9)

    def test_profile_is_released_only_for_a_browser_source(self):
        rec = Recorder()
        with patch.dict(pool.WORKERS, {'epsilonsoft': rec}):
            pool.release_profile(MO)
            self.assertEqual(rec.released, 0)
            pool.release_profile(EPS)
            self.assertEqual(rec.released, 1)

    def test_a_source_without_browser_is_refused_clearly(self):
        with self.assertRaisesRegex(RuntimeError, 'navigateur'):
            pool.search('mangas-origines', 'x')


if __name__ == '__main__':
    unittest.main()
