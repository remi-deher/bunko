"""Collecte des planches déchiffrées (`BrowserSession.collect_decoded_images`) : délais de calme, pas, chiffres."""

import base64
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


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class FakeReader:
    """Document de `pages` planches de 1000 px ; une planche est déchiffrée 0,5 s après être devenue visible."""

    def __init__(self, clock, pages=6, view=1000):
        self.clock, self.pages, self.view, self.top = clock, pages, view, 0
        self.seen_at = {}
        self.viewports = []

    def _decoded(self):
        for i in range(self.pages):
            if i * 1000 < self.top + self.view and i not in self.seen_at:
                self.seen_at[i] = self.clock.t
        return sorted(i for i, t in self.seen_at.items() if self.clock.t - t >= 0.5)

    def evaluate(self, script):
        if script.startswith('return {hooked'):
            return {
                'hooked': True,
                'count': len(self._decoded()),
                'top': self.top,
                'height': self.pages * 1000,
                'view': self.view,
            }
        if 'root.scrollTop=' in script:
            self.top = min(self.top + round(self.view * 0.8), self.pages * 1000 - self.view)
            return None
        if script == 'return (window.__bunkoBlobs||[]).length':
            return len(self._decoded())
        if '__bunkoTake' in script:
            index = int(script.split('(')[1].split(')')[0])
            return base64.b64encode(f'planche-{index}'.encode()).decode()
        raise AssertionError(script)

    def set_viewport(self, width, height):
        self.viewports.append((width, height))
        self.view = height


def collect(reader, clock, **kw):
    session = S.BrowserSession.__new__(S.BrowserSession)
    session.evaluate = reader.evaluate
    session.set_viewport = reader.set_viewport
    with patch.object(S.time, 'monotonic', clock.monotonic), patch.object(S.time, 'sleep', clock.sleep):
        images = session.collect_decoded_images(**kw)
    return images, session.last_collect


class DecodedCollect(unittest.TestCase):
    def test_every_page_in_order_with_the_same_quiet_delays(self):
        clock = Clock()
        reader = FakeReader(clock, pages=6)
        images, stats = collect(reader, clock)
        self.assertEqual(images, [f'planche-{i}'.encode() for i in range(6)])
        self.assertEqual(stats['pages'], 6)
        self.assertEqual(stats['height'], 1000)
        self.assertGreater(stats['steps'], 0)
        # Chaque pas attend QUIET_BEFORE_SCROLL sans nouvelle planche, et la fin QUIET_AT_BOTTOM : pas moins.
        self.assertGreaterEqual(stats['seconds'], stats['steps'] * S.QUIET_BEFORE_SCROLL + S.QUIET_AT_BOTTOM)

    def test_a_taller_window_needs_fewer_steps_and_less_time(self):
        clock = Clock()
        short_images, short = collect(FakeReader(clock, pages=12), clock)
        clock = Clock()
        reader = FakeReader(clock, pages=12)
        tall_images, tall = collect(reader, clock, viewport_height=4000)
        self.assertEqual(reader.viewports, [(1280, 4000)])
        self.assertEqual(tall_images, short_images)
        self.assertLess(tall['steps'], short['steps'])
        self.assertLess(tall['seconds'], short['seconds'])

    def test_capture_height_setting(self):
        for raw, expected in (('', None), ('abc', None), ('300', None), ('8000', 8000), ('99999', S.MAX_VIEWPORT)):
            with patch.dict(os.environ, {'BUNKO_CAPTURE_HEIGHT': raw}):
                self.assertEqual(S.capture_height(), expected, raw)

    def test_publishes_in_order_before_collection_finishes(self):
        clock = Clock()
        published = []
        images, stats = collect(
            FakeReader(clock, pages=3), clock, on_image=lambda image, index: published.append((clock.t, index, image))
        )
        self.assertEqual([item[1:] for item in published], [(i + 1, image) for i, image in enumerate(images)])
        self.assertLess(published[0][0], stats['seconds'])

    def test_timeout_does_not_report_an_incomplete_capture_as_complete(self):
        clock = Clock()
        with self.assertRaisesRegex(RuntimeError, 'délai imparti'):
            collect(FakeReader(clock, pages=10), clock, timeout=1)

    def test_expands_only_after_multiple_scrolls(self):
        clock = Clock()
        short = FakeReader(clock, pages=38)
        _, stats = collect(short, clock, viewport_height=48000, adaptive_height=128000)
        self.assertFalse(stats['expanded'])
        self.assertEqual(short.viewports, [(1280, 48000)])
        clock = Clock()
        long = FakeReader(clock, pages=220)
        images, stats = collect(long, clock, viewport_height=48000, adaptive_height=128000)
        self.assertTrue(stats['expanded'])
        self.assertEqual(long.viewports, [(1280, 48000), (1280, 128000)])
        self.assertEqual(images, [f'planche-{i}'.encode() for i in range(220)])


if __name__ == '__main__':
    unittest.main()
