"""Verrou FIFO donnant la priorité aux demandes interactives encore en attente."""

import threading
from contextlib import contextmanager


class Priority:
    def __init__(self, background: bool = False):
        self.background = background

    def promote(self):
        self.background = False


class PriorityLock:
    def __init__(self):
        self._condition = threading.Condition()
        self._busy = False
        self._waiting = []

    def locked(self):
        with self._condition:
            return self._busy

    def acquire(self, blocking=True, *, priority=None, on_wait=None):
        with self._condition:
            if not blocking:
                if self._busy or self._waiting:
                    return False
                self._busy = True
                return True
            ticket = object()
            item = (ticket, priority or Priority())
            self._waiting.append(item)
            try:
                if on_wait:
                    on_wait()
                while self._busy or min(self._waiting, key=lambda x: x[1].background) is not item:
                    # Les priorités d'une capture partagée peuvent être relevées pendant l'attente.
                    self._condition.wait(0.1)
                self._waiting.remove(item)
                self._busy = True
                return True
            except BaseException:
                self._waiting.remove(item)
                self._condition.notify_all()
                raise

    def release(self):
        with self._condition:
            if not self._busy:
                raise RuntimeError('verrou non acquis')
            self._busy = False
            self._condition.notify_all()

    @contextmanager
    def hold(self, priority=None, on_wait=None):
        self.acquire(priority=priority, on_wait=on_wait)
        try:
            yield
        finally:
            self.release()
