"""Profil du navigateur : un profil illisible ou abîmé ne doit pas empêcher Chrome de démarrer."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.browser import session as S


class Profile(unittest.TestCase):
    def test_writable_tree_finds_a_file_left_to_another_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Default').mkdir()
            (root / 'Default' / 'Preferences').write_text('{}')
            self.assertTrue(S.writable_tree(root))
            real_access = os.access
            with patch.object(S.os, 'access', lambda p, mode: not str(p).endswith('Preferences') and real_access(p, mode)):
                self.assertFalse(S.writable_tree(root))

    def test_unwritable_profile_gives_a_temporary_one(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'BUNKO_BROWSER_PROFILE': tmp}):
            with patch.object(S, 'writable_tree', return_value=False), self.assertLogs(S.log, 'WARNING'):
                self.assertEqual(S.acquire_profile('epsilonsoft'), (None, None))
            path, lock = S.acquire_profile('epsilonsoft')  # le verrou a été rendu : le profil reste utilisable
            self.assertEqual(path, Path(tmp) / 'epsilonsoft')
            lock.close()

    def test_start_falls_back_to_a_temporary_profile_once(self):
        calls, released = [], []

        def start(profile):
            calls.append(profile)
            if profile is not None:
                raise Exception('Failed to connect to Chrome URL')
            return 'pilote'

        with self.assertLogs(S.log, 'WARNING'):
            self.assertEqual(S.start_with_fallback(start, Path('/p'), lambda: released.append(1)), 'pilote')
        self.assertEqual(calls, [Path('/p'), None])
        self.assertEqual(released, [1])  # le verrou du profil persistant est rendu avant le second essai

    def test_without_persistent_profile_the_error_is_raised_as_is(self):
        def start(profile):
            raise Exception('Failed to connect to Chrome URL')

        with self.assertRaisesRegex(Exception, 'Failed to connect'):
            S.start_with_fallback(start, None, lambda: None)
        with self.assertRaisesRegex(RuntimeError, 'même avec un profil temporaire'):
            S.start_with_fallback(start, Path('/p'), lambda: None)


if __name__ == '__main__':
    unittest.main()
