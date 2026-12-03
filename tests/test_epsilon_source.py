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

    def collect_decoded_images(self, limit=None, viewport_height=None, on_image=None, adaptive_height=None):
        self.collects += 1
        self.viewport_height = viewport_height
        images = self.decoded[:limit] if limit else list(self.decoded)
        for index, image in enumerate(images, 1):
            if on_image:
                on_image(image, index)
        return images

    def close(self):
        self.closed = True

    def set_viewport(self, width, height):
        self.size = (width, height)

    def reset_viewport(self):
        self.viewport_reset = True

    def hide_fixed_overlays(self):
        pass

    ready_after = 0  # nombre d'interrogations avant que le lecteur soit prêt

    def evaluate(self, script):
        self.polls = getattr(self, 'polls', 0) + 1
        return self.polls > self.ready_after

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

    def test_preview_height_and_reported_page_count(self):
        from bunko.sources.epsilonsoft import EpsilonSoft

        for options, expected in (({}, 48000), ({'height': 128000}, 128000)):
            with (
                tempfile.TemporaryDirectory() as folder,
                patch.object(source, 'BrowserSession', FakeBrowser),
                patch.object(source, 'capture_height', return_value=3200),
            ):
                adapter = source.EpsilonSession()
                adapter.browser.decoded = [adapter.browser.image]
                with patch('bunko.sources.epsilonsoft._session', return_value=adapter):
                    self.assertEqual(EpsilonSoft().preview_capture('chapter', folder, **options), 1)
                self.assertEqual(adapter.browser.viewport_height, expected)
                self.assertTrue(adapter.browser.viewport_reset)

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

    def test_capture_waits_for_the_reader_instead_of_sleeping(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(source, 'BrowserSession', FakeBrowser),
            patch('bunko.waiting.time.sleep') as sleeping,
        ):
            adapter = source.EpsilonSession()
            adapter.browser.decoded = []
            adapter.browser.ready_after = 2
            adapter.capture('https://epsilonsoft.to/chapter', Path(folder))
            self.assertEqual(adapter.browser.polls, 3)
            self.assertEqual([c.args[0] for c in sleeping.call_args_list], [0.25, 0.25])  # aucune pause de 6 s ni de 3 s

    def test_capture_gives_up_when_the_reader_never_loads(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(source, 'BrowserSession', FakeBrowser),
            patch('bunko.waiting.time.sleep'),
            patch('bunko.waiting.time.monotonic', side_effect=[0, 1, 99]),
        ):
            adapter = source.EpsilonSession()
            adapter.browser.decoded = []
            adapter.browser.ready_after = 10**6
            with self.assertRaisesRegex(RuntimeError, 'ne s’est pas chargé'):
                adapter.capture('https://epsilonsoft.to/chapter', Path(folder))

    def test_discovery_waits_for_transient_security_check(self):
        adapter = source.EpsilonSession.__new__(source.EpsilonSession)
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
        adapter.navigate = lambda url: None

        class Browser:
            def evaluate(self, script):
                return {'count': 0, 'title': 'Access denied', 'text': ''}

        adapter.browser = Browser()
        with self.assertRaisesRegex(RuntimeError, 'explicitement refusé l’accès'):
            adapter.discover('https://epsilonsoft.to/serie/a')

    def test_discovery_uses_chapter_label_for_ambiguous_slugs(self):
        adapter = source.EpsilonSession.__new__(source.EpsilonSession)
        adapter.navigate = lambda url: None
        links = [
            'https://epsilonsoft.to/serie/a/chapter/RKyrztcQZ1Yw-vol1-ch51',
            'https://epsilonsoft.to/serie/a/chapter/Vem1iueI63jp-vol02-ch61',
        ]

        class Browser:
            def evaluate(self, script):
                if 'count:' in script:
                    return {'count': 2}
                return {'links': links, 'labels': ['5.1\nChapter 5.1', '61\nChapter 61'], 'buttons': 0}

        adapter.browser = Browser()
        result = adapter.discover('https://epsilonsoft.to/serie/a')
        self.assertEqual({str(number): url for number, url in result.items()}, {'5.1': links[0], '61': links[1]})

    def test_unrecognized_chapter_reports_its_url(self):
        adapter = source.EpsilonSession.__new__(source.EpsilonSession)
        adapter.navigate = lambda url: None
        link = 'https://epsilonsoft.to/serie/a/chapter/unknown'

        class Browser:
            def evaluate(self, script):
                if 'count:' in script:
                    return {'count': 2}
                return {'links': [link], 'labels': ['Prologue'], 'buttons': 0}

        adapter.browser = Browser()
        with self.assertRaises(RuntimeError) as error:
            adapter.discover('https://epsilonsoft.to/serie/a')
        self.assertIn(link, str(error.exception))


if __name__ == '__main__':
    unittest.main()
