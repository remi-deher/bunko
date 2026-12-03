"""Client d'un worker de recherche persistant (`python -m bunko.browser.worker serve <source>`)."""

import json
import logging
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Any

from bunko.browser.commands import WorkerCommand
from bunko.priority_lock import PriorityLock
from bunko.processes import drain_stream, parse_ipc_line, spawn_process, stop_proc
from bunko.sources.base import Source
from bunko.waiting import CANCELLED

log = logging.getLogger(__name__)


class WorkerYielded(RuntimeError):
    """Une actualisation a cédé le navigateur à une lecture demandée par l'utilisateur."""


class BrowserWorker:
    """Un sous-processus par source à navigateur : le navigateur reste chaud entre deux recherches
    (la vérification Cloudflare n'est passée qu'une fois) et se ferme seul après une période d'inactivité."""

    def __init__(self, source: Source):
        self.source = source
        self.p: subprocess.Popen[str] | None = None
        self.lines: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.stderr_tail: deque[str] = deque(maxlen=20)
        self.lock = PriorityLock()
        self.write_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.active: tuple[int, WorkerCommand, str] | None = None
        self.yielded: set[int] = set()
        self.n = 0
        self.last = 0.0

    @staticmethod
    def _reader(p: subprocess.Popen[str], out: queue.Queue[dict[str, Any] | None]) -> None:
        try:
            assert p.stdout is not None
            for line in p.stdout:
                kind, payload = parse_ipc_line(line)
                if kind in ('RESULT', 'PROGRESS') and isinstance(payload, dict):
                    out.put(payload)
        finally:
            if p.stdout:
                p.stdout.close()
            out.put(None)

    def _start(self) -> None:
        self.p = spawn_process([sys.executable, '-u', '-m', 'bunko.browser.worker', 'serve', self.source.id], stdin=True)
        self.lines = queue.Queue()
        self.stderr_tail = drain_stream(self.p.stderr)
        threading.Thread(target=self._reader, args=(self.p, self.lines), daemon=True).start()

    def _log_stderr(self, reason: str) -> None:
        if self.stderr_tail:
            log.warning('Worker %s (%s) — stderr :\n%s', self.source.id, reason, '\n'.join(self.stderr_tail))
        else:
            log.warning('Worker %s : %s', self.source.id, reason)

    def _kill(self) -> None:
        with self.state_lock:
            p, self.p = self.p, None
            self.active = None
            self.yielded.clear()
        if p:
            if p.stdin:
                try:
                    p.stdin.close()
                except OSError:
                    pass
            stop_proc(p)

    def _write(self, payload: dict[str, Any]) -> None:
        assert self.p is not None and self.p.stdin is not None
        with self.write_lock:
            self.p.stdin.write(json.dumps(payload) + '\n')
            self.p.stdin.flush()

    def call(
        self, cmd: WorkerCommand, q: str = '', timeout: float = 150, on_progress: Any = None, priority=None, should_cancel=None
    ) -> list[dict[str, Any]]:
        """Envoie une commande au navigateur persistant ; `q` est le texte de la recherche, ou des arguments en JSON.
        `on_progress` reçoit les étapes (`phase`) pendant que la commande tourne."""
        queued = time.monotonic()
        interrupt = (
            self.yield_chapters_for_reading if cmd == WorkerCommand.CAPTURE and not (priority and priority.background) else None
        )
        with self.lock.hold(priority, on_wait=interrupt):
            if should_cancel and should_cancel():
                raise RuntimeError(CANCELLED)
            started = time.monotonic()
            log.info('Worker %s commande %s : attente en file %.3f s', self.source.id, cmd, started - queued)
            if not self.p or self.p.poll() is not None:
                self._start()
            assert self.p is not None and self.p.stdin is not None
            self.n += 1
            rid = self.n
            try:
                with self.state_lock:
                    self._write({'id': rid, 'cmd': cmd, 'q': q})
                    self.active = (rid, cmd, q)
            except OSError:
                self._log_stderr('erreur écriture stdin')
                self._kill()
                raise RuntimeError('Le navigateur de recherche ne répond pas.')
            end = time.monotonic() + timeout
            while True:
                try:
                    r = self.lines.get(timeout=max(0.001, min(0.5, end - time.monotonic())))
                except queue.Empty:
                    # Un descendant peut conserver stdout ouvert après la mort du worker : EOF ne suffit pas.
                    if self.p is None or self.p.poll() is not None:
                        self._log_stderr('processus arrêté')
                        self._kill()
                        raise RuntimeError('Le navigateur de recherche s’est arrêté.')
                    if time.monotonic() >= end:
                        self._log_stderr(f'timeout après {timeout}s')
                        self._kill()
                        raise RuntimeError(f'{self.source.name} n’a pas répondu à temps.')
                    continue
                if r is None:
                    self._log_stderr('processus arrêté')
                    self._kill()
                    raise RuntimeError('Le navigateur de recherche s’est arrêté.')
                if r.get('id') != rid:
                    continue  # message « prêt », progression ou réponse périmée
                if 'results' in r or 'error' in r:
                    break
                if r.get('phase'):
                    log.info(
                        'Worker %s commande %s : étape %s à %.3f s', self.source.id, cmd, r['phase'], time.monotonic() - started
                    )
                if on_progress is not None and r.get('phase'):
                    on_progress(r)
            self.last = time.monotonic()
            with self.state_lock:
                self.active = None
                yielded = rid in self.yielded
                self.yielded.discard(rid)
            log.info('Worker %s commande %s : terminé en %.3f s', self.source.id, cmd, self.last - started)
            if r.get('error'):
                if yielded:
                    raise WorkerYielded(r['error'])
                raise RuntimeError(r['error'])
            return r['results']

    def yield_chapters_for_reading(self) -> None:
        with self.state_lock:
            if not self.active or self.active[1] != WorkerCommand.CHAPTERS:
                return
            rid = self.active[0]
            if rid in self.yielded:
                return
            try:
                self._write({'cmd': WorkerCommand.CANCEL, 'target': rid})
                self.yielded.add(rid)
            except OSError:
                pass

    def cancel(self, url: str | None = None) -> None:
        """Demande d'interrompre la commande en cours (la liste de chapitres) sans fermer le navigateur."""
        with self.state_lock:
            if not self.active or self.active[1] != WorkerCommand.CHAPTERS or (url is not None and self.active[2] != url):
                return
            try:
                self._write({'cmd': WorkerCommand.CANCEL, 'target': self.active[0]})
            except OSError:
                pass

    def stop(self) -> None:
        """Arrête le navigateur (extinction du serveur)."""
        self._kill()

    def release_profile(self) -> None:
        """Ferme le navigateur s'il est inactif, pour qu'un téléchargement reprenne le profil et son cookie Cloudflare.
        Ne fait rien si une recherche ou un aperçu est en cours."""
        if not self.lock.acquire(blocking=False):
            return
        try:
            proc = self.p
            self._kill()
            # Attendre la fin réelle : le verrou du profil n'est libéré qu'à la mort du processus.
            if proc is not None:
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            self.lock.release()

    def warm(self) -> None:
        if self.lock.locked() or (self.p and self.p.poll() is None and time.monotonic() - self.last < 120):
            return
        try:
            self.call(WorkerCommand.WARM, timeout=120)
        except Exception:
            pass
