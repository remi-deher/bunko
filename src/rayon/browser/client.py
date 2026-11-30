"""Client d'un worker de recherche persistant (`python -m rayon.browser.worker serve <source>`)."""

import json
import queue
import subprocess
import sys
import threading
import time

from rayon.config import ROOT
from rayon.processes import child_env, stop_proc


class BrowserWorker:
    """Un sous-processus par source à navigateur : le navigateur reste chaud entre deux recherches
    (la vérification Cloudflare n'est passée qu'une fois) et se ferme seul après une période d'inactivité."""

    def __init__(self, source):
        self.source = source
        self.p = None
        self.lines = queue.Queue()
        self.lock = threading.Lock()
        self.n = 0
        self.last = 0.0

    @staticmethod
    def _reader(p, out):
        for line in p.stdout:
            if line.startswith('RESULT:'):
                try:
                    out.put(json.loads(line[7:]))
                except ValueError:
                    pass
        out.put(None)

    def _start(self):
        self.p = subprocess.Popen(
            [sys.executable, '-u', '-m', 'rayon.browser.worker', 'serve', self.source.id],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=ROOT,
            env=child_env(),
            start_new_session=True,
        )
        self.lines = queue.Queue()
        threading.Thread(target=self._reader, args=(self.p, self.lines), daemon=True).start()

    def _kill(self):
        p, self.p = self.p, None
        if p:
            stop_proc(p)

    def call(self, cmd, q='', timeout=75):
        with self.lock:
            if not self.p or self.p.poll() is not None:
                self._start()
            self.n += 1
            rid = self.n
            try:
                self.p.stdin.write(json.dumps({'id': rid, 'cmd': cmd, 'q': q}) + '\n')
                self.p.stdin.flush()
            except OSError:
                self._kill()
                raise RuntimeError('Le navigateur de recherche ne répond pas.')
            end = time.monotonic() + timeout
            while True:
                try:
                    r = self.lines.get(timeout=max(0.1, end - time.monotonic()))
                except queue.Empty:
                    self._kill()
                    raise RuntimeError(f'{self.source.name} n’a pas répondu à temps.')
                if r is None:
                    self.p = None
                    raise RuntimeError('Le navigateur de recherche s’est arrêté.')
                if r.get('id') == rid:
                    break  # ignore le message « prêt » et toute réponse périmée
            self.last = time.monotonic()
            if r.get('error'):
                raise RuntimeError(r['error'])
            return r['results']

    def warm(self):
        if self.lock.locked() or (self.p and self.p.poll() is None and time.monotonic() - self.last < 120):
            return
        try:
            self.call('warm', timeout=60)
        except Exception:
            pass
