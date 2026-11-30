import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from rayon.browser import session as browser


class FakeProcess:
    def __init__(self, args, stdout, stderr, env):
        self.running = True
        self.runtime = Path(env['XDG_RUNTIME_DIR'])
        self.socket = next(x.split('=', 1)[1] for x in args if x.startswith('--socket='))
        (self.runtime / self.socket).touch()

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.running = False


class Driver:
    instances = []

    def __init__(self, **kwargs):
        self.runtime = os.environ['XDG_RUNTIME_DIR']
        self.wayland = os.environ['WAYLAND_DISPLAY']
        self.closed = False
        self.instances.append(self)

    def close(self):
        self.closed = True


class TestBrowserSession(unittest.TestCase):
    def test_fallback_restores_environment_and_cleans_up(self):
        old = {'WAYLAND_DISPLAY': 'original', 'DISPLAY': ':42'}
        fake = types.ModuleType('botasaurus_driver')
        fake.Driver, fake.cdp = Driver, object()
        with (
            patch.dict(os.environ, old, clear=True),
            patch.dict(sys.modules, {'botasaurus_driver': fake}),
            patch.object(browser.shutil, 'which', return_value='/usr/bin/weston'),
            patch.object(browser.subprocess, 'Popen', FakeProcess),
        ):
            with browser.BrowserSession() as session:
                runtime = Path(session.driver.runtime)
                self.assertTrue(runtime.is_dir())
                self.assertTrue((runtime / session.driver.wayland).exists())
                self.assertEqual(os.environ['WAYLAND_DISPLAY'], 'original')
                self.assertEqual(os.environ['DISPLAY'], ':42')
                self.assertNotIn('XDG_RUNTIME_DIR', os.environ)
                driver = session.driver
            self.assertTrue(driver.closed)
            self.assertFalse(runtime.exists())
            session.close()  # La fermeture peut être répétée.

    def test_missing_weston_has_clear_error(self):
        with patch.object(browser.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Weston'):
                browser.BrowserSession()


if __name__ == '__main__':
    unittest.main()
