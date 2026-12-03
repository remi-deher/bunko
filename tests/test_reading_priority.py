"""Une actualisation coopérative cède le navigateur puis reprend après la lecture."""

import queue
import threading
import unittest
from unittest.mock import Mock, patch

from bunko import sources
from bunko.browser.client import BrowserWorker, WorkerYielded
from bunko.browser.commands import WorkerCommand


class TestReadingPriority(unittest.TestCase):
    def test_cancel_only_targets_matching_chapter_listing(self):
        worker = BrowserWorker(sources.by_id('epsilonsoft'))
        worker._write = Mock()
        worker.active = (7, WorkerCommand.CAPTURE, 'image')
        worker.cancel('series')
        worker.active = (8, WorkerCommand.CHAPTERS, 'autre')
        worker.cancel('series')
        worker._write.assert_not_called()
        worker.active = (9, WorkerCommand.CHAPTERS, 'series')
        worker.cancel('series')
        worker._write.assert_called_once_with({'cmd': WorkerCommand.CANCEL, 'target': 9})

    def test_cancelled_queued_refresh_does_not_start(self):
        worker = BrowserWorker(sources.by_id('epsilonsoft'))
        worker._start = Mock()
        with self.assertRaisesRegex(RuntimeError, 'annulée'):
            worker.call(WorkerCommand.CHAPTERS, 'series', should_cancel=lambda: True)
        worker._start.assert_not_called()

    def test_reading_interrupts_and_refresh_can_resume(self):
        worker = BrowserWorker(sources.by_id('epsilonsoft'))
        worker.p = Mock(stdin=Mock(), poll=Mock(return_value=None))
        worker.lines = queue.Queue()
        started = threading.Event()
        order = []
        calls = 0

        def write(payload):
            nonlocal calls
            cmd = payload['cmd']
            if cmd == WorkerCommand.CHAPTERS:
                calls += 1
                order.append('actualisation')
                if calls == 1:
                    started.set()
                else:
                    worker.lines.put({'id': payload['id'], 'results': [{'chapters': ['1']}]})
            elif cmd == WorkerCommand.CANCEL:
                worker.lines.put({'id': payload['target'], 'error': 'actualisation annulée'})
            elif cmd == WorkerCommand.CAPTURE:
                order.append('lecture')
                worker.lines.put({'id': payload['id'], 'results': []})

        worker._write = write

        def refresh():
            try:
                worker.call(WorkerCommand.CHAPTERS, 'url', timeout=2)
            except WorkerYielded:
                worker.call(WorkerCommand.CHAPTERS, 'url', timeout=2)

        thread = threading.Thread(target=refresh)
        thread.start()
        self.assertTrue(started.wait(2))
        worker.call(WorkerCommand.CAPTURE, 'args', timeout=2)
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(order, ['actualisation', 'lecture', 'actualisation'])

    def test_refresh_service_resumes_after_yield_without_recording_failure(self):
        from bunko.contracts import RefreshStatus
        from bunko.services import refresh

        worker = Mock()
        worker.call.side_effect = [WorkerYielded('cède la lecture'), [{'chapters': ['1']}]]
        state = {
            'url': 'https://epsilonsoft.to/serie/a',
            'cancelled': False,
            'title': 'A',
            'progress': {},
            'status': RefreshStatus.RUNNING,
        }
        with (
            patch.object(refresh, '_persistent_browser', return_value=worker),
            patch.object(refresh.sources, 'series_url_and_slug', return_value=(state['url'], 'a')),
            patch.object(refresh, 'is_registered', return_value=True),
            patch.object(refresh, 'save_series', return_value=[]),
            patch.object(refresh, 'after_save', []),
            patch.object(refresh, 'FAILS', {}),
            patch.object(refresh, 'refresh_view', return_value={}),
            patch.object(refresh.bus, 'publish'),
        ):
            refresh.run_refresh(state)
            self.assertEqual(state['status'], RefreshStatus.DONE)
            self.assertEqual(worker.call.call_count, 2)
            self.assertEqual(refresh.FAILS, {})
