import os
import socket
import subprocess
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
        self.kwargs = kwargs
        self.runtime = os.environ['XDG_RUNTIME_DIR']
        self.wayland = os.environ['WAYLAND_DISPLAY']
        self.closed = False
        self.instances.append(self)

    def close(self):
        self.closed = True


class TestBrowserSession(unittest.TestCase):
    def test_unique_payloads_keep_order_and_drop_exact_copies(self):
        images = [b'a', b'b', b'a', b'b', b'c']
        self.assertEqual(browser.unique_payloads(images), [b'a', b'b', b'c'])

    def test_fallback_restores_environment_and_cleans_up(self):
        old = {'WAYLAND_DISPLAY': 'original', 'DISPLAY': ':42', 'BUNKO_BROWSER_PROFILE': 'off'}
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

    def test_profile_error_restores_display_environment(self):
        from contextlib import ExitStack

        original = {'DISPLAY': ':42', 'WAYLAND_DISPLAY': 'original'}
        with ExitStack() as stack:
            for cm in self.open_session(original):
                stack.enter_context(cm)
            with patch.object(browser, 'acquire_profile', side_effect=OSError('profil indisponible')):
                with self.assertRaisesRegex(OSError, 'profil indisponible'):
                    browser.BrowserSession('epsilonsoft')
            self.assertEqual(dict(os.environ), original)

    def test_chrome_arguments_add_software_gl_only_when_requested(self):
        with patch.dict(os.environ, {'BUNKO_SOFTWARE_GL': '0', 'BUNKO_CHROME_ARGS': ''}):
            self.assertEqual(browser.chrome_arguments(), ['--ozone-platform=wayland'])
        with patch.dict(os.environ, {'BUNKO_SOFTWARE_GL': '1', 'BUNKO_CHROME_ARGS': '--lang=fr-FR --x'}):
            args = browser.chrome_arguments()
        self.assertIn('--use-angle=swiftshader', args)
        self.assertEqual(args[-2:], ['--lang=fr-FR', '--x'])

    def open_session(self, env):
        fake = types.ModuleType('botasaurus_driver')
        fake.Driver, fake.cdp = Driver, object()
        return (
            patch.dict(os.environ, env, clear=True),
            patch.dict(sys.modules, {'botasaurus_driver': fake}),
            patch.object(browser.shutil, 'which', return_value='/usr/bin/weston'),
            patch.object(browser.subprocess, 'Popen', FakeProcess),
        )

    def test_profile_is_persistent_and_shared_safely(self):
        import tempfile
        from contextlib import ExitStack

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / 'profile'
            profile.mkdir()
            (profile / 'SingletonLock').symlink_to(f'{socket.gethostname()}-99999999')
            for stale in ('SingletonCookie', 'SingletonSocket'):
                (profile / stale).symlink_to('/tmp/bunko-absent-socket')
            with ExitStack() as stack:
                for cm in self.open_session({'BUNKO_BROWSER_PROFILE': str(profile)}):
                    stack.enter_context(cm)
                with browser.BrowserSession() as first:
                    self.assertEqual(first.driver.kwargs['profile'], str(profile))
                    self.assertFalse(any((profile / name).exists() for name in browser.PROFILE_LOCKS))
                    with browser.BrowserSession() as second:  # Chrome refuse deux instances sur un profil
                        self.assertIsNone(second.driver.kwargs['profile'])
                with browser.BrowserSession() as third:  # le verrou est libéré à la fermeture
                    self.assertEqual(third.driver.kwargs['profile'], str(profile))

    def test_dead_process_profile_recovers_broken_symlinks_after_restart(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / 'profile'
            profile.mkdir()
            child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
            try:
                (profile / 'SingletonLock').symlink_to(f'{socket.gethostname()}-{child.pid}')
                (profile / 'SingletonCookie').symlink_to('/tmp/bunko-missing-cookie')
                (profile / 'SingletonSocket').symlink_to('/tmp/bunko-missing-socket')
                with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': str(profile)}, clear=True):
                    self.assertEqual(browser.acquire_profile(), (None, None))
                self.assertTrue(all(os.path.lexists(profile / name) for name in browser.PROFILE_LOCKS))
                child.kill()
                child.wait()
                with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': str(profile)}, clear=True):
                    recovered, lock = browser.acquire_profile()
                self.assertEqual(recovered, profile)
                self.assertFalse(any(os.path.lexists(profile / name) for name in browser.PROFILE_LOCKS))
                lock.close()
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()

    def test_live_external_chrome_socket_is_not_removed(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / 'profile'
            profile.mkdir()
            endpoint = Path(tmp) / 'socket'
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(str(endpoint))
                server.listen()
                (profile / 'SingletonSocket').symlink_to(endpoint)
                with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': str(profile)}, clear=True):
                    self.assertEqual(browser.acquire_profile(), (None, None))
                self.assertTrue((profile / 'SingletonSocket').is_symlink())

    def test_foreign_host_lock_is_left_alone(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / 'profile'
            profile.mkdir()
            (profile / 'SingletonLock').symlink_to('another-host-123')
            with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': str(profile)}, clear=True):
                self.assertEqual(browser.acquire_profile(), (None, None))
            self.assertTrue((profile / 'SingletonLock').is_symlink())

    def test_profile_defaults_to_the_data_folder_and_can_be_disabled(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, patch.object(browser, 'DATA', Path(tmp)):
            with patch.dict(os.environ, {}, clear=True):
                path, lock = browser.acquire_profile()
                self.assertEqual(path, Path(tmp) / 'browser-profile')
                lock.close()
            for value in ('off', 'none', '0'):
                with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': value}, clear=True):
                    self.assertEqual(browser.acquire_profile(), (None, None))

    def test_each_source_keeps_its_own_profile(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, patch.object(browser, 'DATA', Path(tmp)):
            with patch.dict(os.environ, {}, clear=True):
                epsilon, epsilon_lock = browser.acquire_profile('epsilonsoft')
                other, other_lock = browser.acquire_profile('autre-site')
                busy, busy_lock = browser.acquire_profile('epsilonsoft')
            self.assertEqual(epsilon, Path(tmp) / 'browser-profile' / 'epsilonsoft')
            self.assertEqual(other, Path(tmp) / 'browser-profile' / 'autre-site')
            self.assertIsNone(busy)
            self.assertIsNone(busy_lock)
            epsilon_lock.close()
            other_lock.close()
            with patch.dict(os.environ, {}, clear=True):
                again, again_lock = browser.acquire_profile('epsilonsoft')
            self.assertEqual(again, epsilon)
            again_lock.close()

    def test_legacy_shared_profile_becomes_the_epsilon_profile(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'browser-profile'
            root.mkdir()
            (root / 'Local State').write_text('{}')
            (root / 'Default').mkdir()
            with patch.object(browser, 'DATA', Path(tmp)), patch.dict(os.environ, {}, clear=True):
                path, lock = browser.acquire_profile('autre-site')
            self.assertEqual(path, root / 'autre-site')
            self.assertTrue((root / 'epsilonsoft' / 'Local State').is_file())
            self.assertTrue((root / 'epsilonsoft' / 'Default').is_dir())
            self.assertFalse((root / 'Local State').exists())
            lock.close()

    def test_unwritable_profile_falls_back_to_a_temporary_one(self):
        with patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': '/proc/nope/profile'}, clear=True):
            self.assertEqual(browser.acquire_profile(), (None, None))

    def test_tall_canvas_is_captured_in_stitched_tiles(self):
        import base64
        from io import BytesIO
        from types import SimpleNamespace

        from PIL import Image

        calls = []

        def png(width, height, shade):
            out = BytesIO()
            Image.new('RGB', (width, height), (shade, shade, shade)).save(out, format='PNG')
            return base64.b64encode(out.getvalue()).decode()

        class Driver:
            top = 0

            def run_cdp_command(self, command):
                return command()

        driver = Driver()

        def call_function_on(function, object_id, arguments, return_by_value, await_promise=False):
            def run():
                driver.top = arguments[0].value
                return SimpleNamespace(value={'x': 5, 'y': 1000 + driver.top}), None

            return run

        def capture_screenshot(format_, clip, from_surface, capture_beyond_viewport):
            def run():
                calls.append((clip.y, clip.width, clip.height))
                return png(clip.width, clip.height, 40 + len(calls))

            return run

        cdp = SimpleNamespace(
            runtime=SimpleNamespace(call_function_on=call_function_on, CallArgument=lambda value: SimpleNamespace(value=value)),
            page=SimpleNamespace(Viewport=lambda **kw: SimpleNamespace(**kw), capture_screenshot=capture_screenshot),
        )
        session = browser.BrowserSession.__new__(browser.BrowserSession)
        session.driver, session.cdp = driver, cdp
        with patch.object(browser.time, 'sleep'):
            raw = session._capture_tiles(SimpleNamespace(object_id='o'), {'w': 720, 'h': 4500}, viewport_height=2400)
        self.assertEqual(calls, [(1000, 720, 2000), (3000, 720, 2000), (5000, 720, 500)])
        with Image.open(BytesIO(raw)) as image:
            self.assertEqual(image.size, (720, 4500))
            self.assertEqual([image.getpixel((10, y))[0] for y in (0, 1999, 2000, 3999, 4000, 4499)], [41, 41, 42, 42, 43, 43])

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
