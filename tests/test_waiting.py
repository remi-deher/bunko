"""Attentes bornées (`bunko.waiting`)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko.waiting import CANCELLED, pause, poll_until


class Waiting(unittest.TestCase):
    def test_returns_the_first_true_value(self):
        values = iter([None, 0, 'prêt'])
        with patch('bunko.waiting.time.sleep') as sleep:
            self.assertEqual(poll_until(lambda: next(values), 5, 'trop long'), 'prêt')
        self.assertEqual(sleep.call_count, 2)

    def test_timeout_raises_the_given_message(self):
        with patch('bunko.waiting.time.monotonic', side_effect=[0, 0, 100]), patch('bunko.waiting.time.sleep'):
            with self.assertRaisesRegex(RuntimeError, 'trop long'):
                poll_until(lambda: None, 5, 'trop long')

    def test_stop_interrupts(self):
        with self.assertRaisesRegex(RuntimeError, CANCELLED):
            poll_until(lambda: None, 5, 'x', stop=lambda: True)
        with self.assertRaisesRegex(RuntimeError, CANCELLED):
            pause(5, stop=lambda: True)

    def test_check_can_abort(self):
        def broken():
            raise RuntimeError('le processus a quitté')

        with self.assertRaisesRegex(RuntimeError, 'quitté'):
            poll_until(broken, 5, 'x')

    def test_pause_waits_the_given_time(self):
        with patch('bunko.waiting.time.monotonic', side_effect=[0, 0, 0.3, 1.0]), patch('bunko.waiting.time.sleep') as sleep:
            pause(1.0)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.2, 0.2])


if __name__ == '__main__':
    unittest.main()
