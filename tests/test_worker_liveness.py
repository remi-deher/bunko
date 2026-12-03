"""Le processus doit être surveillé même si un descendant garde stdout ouvert."""

import queue
import subprocess
import sys
import threading
import time
import unittest

from bunko import sources
from bunko.browser.client import BrowserWorker


class WorkerLiveness(unittest.TestCase):
    def test_dead_worker_does_not_wait_for_inherited_stdout(self):
        worker = BrowserWorker(sources.by_id('epsilonsoft'))

        def start():
            script = (
                'import subprocess,sys; '
                'sys.stdin.readline(); '
                'subprocess.Popen([sys.executable,"-c","import time; time.sleep(5)"]); '
                'sys.exit(1)'
            )
            worker.p = subprocess.Popen(
                [sys.executable, '-u', '-c', script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                start_new_session=True,
            )
            worker.lines = queue.Queue()
            threading.Thread(target=worker._reader, args=(worker.p, worker.lines), daemon=True).start()

        worker._start = start
        started = time.monotonic()
        try:
            with self.assertRaisesRegex(RuntimeError, 'arrêté'):
                worker.call('search', 'test', timeout=4)
            self.assertLess(time.monotonic() - started, 2)
        finally:
            worker._kill()
