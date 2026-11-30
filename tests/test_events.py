"""Tests du chantier 3 : EventBus thread-safe, reconnexion Last-Event-ID et flux SSE `/api/events`."""

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', str(Path(TMP) / 'data'))
os.environ.setdefault('MANGA_IMPORT_LIBRARY', str(Path(TMP) / 'none.json'))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from fastapi.testclient import TestClient

from bunko.api.app import create_app
from bunko.contracts import EventType, JobStatus, RefreshStatus
from bunko.events import EventBus, bus
from bunko.services import library, refresh
from bunko.services import lookup as lookup_service


def parse_sse_frames(raw: str) -> list[dict]:
    frames = []
    for block in raw.strip().split('\n\n'):
        if not block or block.startswith(':'):
            continue
        frame: dict = {}
        for line in block.splitlines():
            if line.startswith('id: '):
                frame['id'] = int(line[4:])
            elif line.startswith('event: '):
                frame['event'] = line[7:]
            elif line.startswith('data: '):
                frame['data'] = json.loads(line[6:])
        if frame:
            frames.append(frame)
    return frames


class EventBusUnitTests(unittest.TestCase):
    def test_cross_thread_publish_and_clean_close(self):
        eb = EventBus(history_size=5)

        async def scenario():
            received = []
            async with eb.subscribe() as queue:
                self.assertEqual(eb.subscriber_count, 1)

                def producer():
                    eb.publish(EventType.JOB_PROGRESS, {'id': 7, 'progress': {'started': 1}})
                    eb.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'https://x'})
                    eb.close()

                threading.Thread(target=producer, daemon=True).start()
                while True:
                    ev = await asyncio.wait_for(queue.get(), timeout=2.0)
                    if ev is None:
                        break
                    received.append((ev.id, ev.event, ev.data))
            self.assertEqual(eb.subscriber_count, 0)
            return received

        items = asyncio.run(scenario())
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0][1], EventType.JOB_PROGRESS)
        self.assertEqual(items[1][1], EventType.LIBRARY_UPDATED)

    def test_ring_buffer_replay_since(self):
        eb = EventBus(history_size=3)
        for i in range(5):
            eb.publish(EventType.LIBRARY_UPDATED, {'seq': i})
        replayed = eb.replay_since(3)
        self.assertEqual([e.id for e in replayed], [4, 5])
        self.assertEqual([e.data['seq'] for e in replayed], [3, 4])


class SseIntegrationTests(unittest.TestCase):
    URL = 'https://mangas-origines.fr/oeuvre/sse-demo/'

    @classmethod
    def setUpClass(cls):
        cls.old_script = os.environ.get('MANGA_SCRIPT')
        cls.old_lookup = lookup_service.LOOKUP
        os.environ['MANGA_SCRIPT'] = str(Path(__file__).parent / 'fakes' / 'fake_script.py')
        os.environ['FAKE_MODE'] = 'ok'
        lookup_service.LOOKUP = Path(__file__).parent / 'fakes' / 'fake_lookup.py'
        cls.app = create_app()
        cls.ctx = TestClient(cls.app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        lookup_service.LOOKUP = cls.old_lookup
        if cls.old_script is None:
            os.environ.pop('MANGA_SCRIPT', None)
        else:
            os.environ['MANGA_SCRIPT'] = cls.old_script

    def test_1_job_and_library_events_replay_over_sse(self):
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'init'})
        library.save_series(self.URL, 'sse-demo', 'SSE Démo', {'chapters': ['1', '2']})
        r = self.c.post('/api/jobs', json={'url': self.URL, 'chapters': ['1'], 'format': 'cbz'})
        self.assertEqual(r.status_code, 200)
        jid = r.json()['id']

        # Attend la fin du job
        end = time.time() + 10
        while time.time() < end:
            j = next(x for x in self.c.get('/api/jobs').json() if x['id'] == jid)
            if j['status'] == JobStatus.DONE:
                break
            time.sleep(0.05)
        self.assertEqual(j['status'], JobStatus.DONE)

        # Récupère les événements produits depuis `marker.id` via Last-Event-ID sur GET /api/events
        missed = bus.replay_since(marker.id)
        self.assertGreaterEqual(len(missed), 4)
        resp = self.c.get(
            '/api/events',
            params={'max_events': len(missed)},
            headers={'Last-Event-ID': str(marker.id)},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.headers['content-type'].startswith('text/event-stream'))
        self.assertEqual(resp.headers['cache-control'], 'no-cache')

        frames = parse_sse_frames(resp.text)
        self.assertEqual(frames[0], {'event': 'connected', 'data': {'ok': True}})
        job_updates = [f['data']['status'] for f in frames[1:] if f['event'] == EventType.JOB_UPDATED and f['data']['id'] == jid]
        self.assertEqual(job_updates[0], JobStatus.PENDING)
        self.assertIn(JobStatus.RUNNING, job_updates)
        self.assertEqual(job_updates[-1], JobStatus.DONE)
        progress_events = [f for f in frames[1:] if f['event'] == EventType.JOB_PROGRESS and f['data']['id'] == jid]
        self.assertTrue(progress_events)
        lib_events = [f for f in frames[1:] if f['event'] == EventType.LIBRARY_UPDATED and f['data'].get('url') == self.URL]
        self.assertGreaterEqual(len(lib_events), 2)  # save_series + fin du job

    def test_2_refresh_emits_live_phases_and_completion(self):
        os.environ['FAKE_LOOKUP'] = 'ok'
        refresh.FAILS.clear()
        marker = bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': 'before-refresh'})
        rid = self.c.post('/api/series/refresh', json={'url': self.URL}).json()['id']

        end = time.time() + 10
        while time.time() < end:
            st = self.c.get(f'/api/series/refresh/{rid}').json()
            if st['status'] == RefreshStatus.DONE:
                break
            time.sleep(0.05)
        self.assertEqual(st['status'], RefreshStatus.DONE)

        events = [e for e in bus.replay_since(marker.id) if e.event == EventType.REFRESH_UPDATED and e.data['id'] == rid]
        statuses = [e.data['status'] for e in events]
        phases = [e.data['phase'] for e in events if e.data['phase']]
        self.assertEqual(statuses[0], RefreshStatus.RUNNING)
        self.assertEqual(statuses[-1], RefreshStatus.DONE)
        self.assertIn('open', phases)
        self.assertIn('pages', phases)


if __name__ == '__main__':
    unittest.main()
