"""BrowserSession.is_alive : `run_js` exige un `return`, sans lui le navigateur était toujours jugé mort (et relancé à chaque appel)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.browser.session import BrowserSession


class FakeDriver:
    """Se comporte comme Botasaurus : le script est le corps d'une fonction, donc sans `return` il rend None."""

    def __init__(self, fail=False):
        self.fail = fail

    def run_js(self, script):
        if self.fail:
            raise RuntimeError('le navigateur ne répond plus')
        return 1 if script.strip() == 'return 1' else None


class Process:
    def __init__(self, running=True):
        self.running = running

    def poll(self):
        return None if self.running else 1


def session(driver, weston):
    browser = object.__new__(BrowserSession)  # sans lancer Weston ni Chrome
    browser.driver, browser.weston = driver, weston
    return browser


class IsAlive(unittest.TestCase):
    def test_a_working_browser_is_alive(self):
        self.assertTrue(session(FakeDriver(), Process()).is_alive())

    def test_a_browser_that_does_not_answer_is_not(self):
        self.assertFalse(session(FakeDriver(fail=True), Process()).is_alive())

    def test_a_dead_display_or_missing_driver_is_not(self):
        self.assertFalse(session(FakeDriver(), Process(running=False)).is_alive())
        self.assertFalse(session(None, Process()).is_alive())
        self.assertFalse(session(FakeDriver(), None).is_alive())


if __name__ == '__main__':
    unittest.main()
