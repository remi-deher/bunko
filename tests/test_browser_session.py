import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko.browser import session as browser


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

    def test_chrome_arguments_add_software_gl_only_when_requested(self):
        with patch.dict(os.environ, {'BUNKO_SOFTWARE_GL': '0', 'BUNKO_CHROME_ARGS': ''}):
            self.assertEqual(browser.chrome_arguments(), ['--ozone-platform=wayland'])
        with patch.dict(os.environ, {'BUNKO_SOFTWARE_GL': '1', 'BUNKO_CHROME_ARGS': '--lang=fr-FR --x'}):
            args = browser.chrome_arguments()
        self.assertIn('--use-angle=swiftshader', args)
        self.assertEqual(args[-2:], ['--lang=fr-FR', '--x'])

    def test_software_gl_follows_the_gpu_when_unset(self):
        env = {k: v for k, v in os.environ.items() if k not in ('BUNKO_SOFTWARE_GL', 'BUNKO_CHROME_ARGS')}
        with patch.dict(os.environ, env, clear=True), patch.object(browser.Path, 'is_dir', return_value=False):
            self.assertIn('--use-angle=swiftshader', browser.chrome_arguments())
        with patch.dict(os.environ, env, clear=True), patch.object(browser.Path, 'is_dir', return_value=True):
            self.assertEqual(browser.chrome_arguments(), ['--ozone-platform=wayland'])

    def test_wayland_display_keeps_a_headed_sandboxed_chrome(self):
        try:
            from botasaurus_driver.core import config as botasaurus_config
        except ImportError:
            self.skipTest('botasaurus absent')
        old = botasaurus_config.is_vmish, botasaurus_config.is_docker
        botasaurus_config.is_vmish = True
        botasaurus_config.is_docker = True
        try:
            browser._use_wayland_display()
            self.assertFalse(botasaurus_config.is_vmish)
            self.assertFalse(botasaurus_config.is_docker)
        finally:
            botasaurus_config.is_vmish, botasaurus_config.is_docker = old

    def test_find_chrome_prefers_env_then_path(self):
        with patch.dict(os.environ, {'BUNKO_CHROME': '/opt/chrome'}):
            self.assertEqual(browser.find_chrome(), '/opt/chrome')
        env = {k: v for k, v in os.environ.items() if k != 'BUNKO_CHROME'}
        with patch.dict(os.environ, env, clear=True):
            with patch.object(browser.shutil, 'which', side_effect=lambda n: '/usr/bin/chromium' if n == 'chromium' else None):
                self.assertEqual(browser.find_chrome(), '/usr/bin/chromium')
            with patch.object(browser.shutil, 'which', return_value=None), self.assertRaises(RuntimeError):
                browser.find_chrome()

    def test_missing_weston_has_clear_error(self):
        with patch.object(browser.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Weston'):
                browser.BrowserSession()


if __name__ == '__main__':
    unittest.main()
