import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko.sources.epsilonsoft import session as source


class FakeBrowser:
    def __init__(self, source_id=None):
        self.closed = False
        self.captures = []
        self.nodes = [object(), object()]
        buffer = io.BytesIO()
        Image.new('RGB', (8, 12), 'red').save(buffer, 'PNG')
        self.image = buffer.getvalue()
        other = io.BytesIO()
        Image.new('RGB', (8, 12), 'blue').save(other, 'PNG')
        self.other = other.getvalue()
        self.decoded = [self.image, self.other]
        self.collects = 0

    def navigate(self, url, **kwargs):
        self.url = url

    def arm_decoded_images(self):
        self.armed = True

    last_collect = None

    def collect_decoded_images(self, limit=None, viewport_height=None):
        self.collects += 1
        self.viewport_height = viewport_height
        return self.decoded[:limit] if limit else list(self.decoded)

    def close(self):
        self.closed = True

    def set_viewport(self, width, height):
        self.size = (width, height)

    def hide_fixed_overlays(self):
        pass

    def closed_canvas_groups(self):
        return [self.nodes]

    def capture_stable_canvas(self, node, viewport_height):
        self.captures.append(node)
        return self.image, viewport_height


class TestEpsilonSource(unittest.TestCase):
    def test_capture_uses_browser_interface_and_resumes(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(source, 'BrowserSession', FakeBrowser),
            patch.object(source.time, 'sleep'),
        ):
            adapter = source.EpsilonSession()
            files, missing = adapter.capture('https://epsilonsoft.to/chapter', Path(folder))
            self.assertEqual([p.name for p in files], ['001.png', '002.png'])
            self.assertEqual(missing, 0)
            self.assertTrue(adapter.browser.armed)
            self.assertEqual(adapter.browser.captures, [])
            adapter.capture('https://epsilonsoft.to/chapter', Path(folder))
            self.assertEqual(adapter.browser.collects, 2)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ['001.png', '002.png'])
            adapter.close()
            self.assertTrue(adapter.browser.closed)

    def test_capture_falls_back_to_the_canvas_when_no_file_is_decoded(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(source, 'BrowserSession', FakeBrowser),
            patch.object(source.time, 'sleep'),
        ):
            adapter = source.EpsilonSession()
            adapter.browser.decoded = []
            files, missing = adapter.capture('https://epsilonsoft.to/chapter', Path(folder))
            self.assertEqual([p.name for p in files], ['001.png', '002.png'])
            self.assertEqual(missing, 0)
            self.assertEqual(len(adapter.browser.captures), 2)

    def test_discovery_waits_for_transient_security_check(self):
        adapter = source.EpsilonSession.__new__(source.EpsilonSession)
        adapter._chapter_lists = {}
        adapter.navigate = lambda url: None

        class Browser:
            def __init__(self):
                self.calls = 0

            def evaluate(self, script):
                self.calls += 1
                if self.calls == 1:
                    return {'count': 0, 'title': 'Un instant…', 'text': ''}
                if self.calls == 2:
                    return {'count': 2, 'title': 'Série', 'text': ''}
                return {
                    'links': [
                        'https://epsilonsoft.to/serie/a/chapter/id-chapitre-1',
                        'https://epsilonsoft.to/serie/a/chapter/id-chapitre-2',
                    ],
                    'buttons': 0,
                    'nextDisabled': None,
                }

        adapter.browser = Browser()
        with patch.object(source.time, 'sleep'):
            result = adapter.discover('https://epsilonsoft.to/serie/a')
        self.assertEqual(len(result), 2)
        self.assertEqual(adapter.browser.calls, 3)

    def test_definitive_block_stops_without_replacing_list(self):
        adapter = source.EpsilonSession.__new__(source.EpsilonSession)
        adapter._chapter_lists = {}
        adapter.navigate = lambda url: None

        class Browser:
            def evaluate(self, script):
                return {'count': 0, 'title': 'Access denied', 'text': ''}

        adapter.browser = Browser()
        with self.assertRaisesRegex(RuntimeError, 'explicitement refusé l’accès'):
            adapter.discover('https://epsilonsoft.to/serie/a')
        self.assertEqual(adapter._chapter_lists, {})


if __name__ == '__main__':
    unittest.main()
