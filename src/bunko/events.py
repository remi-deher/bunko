"""Bus d'événements en mémoire (pont thread-safe vers `asyncio`) pour le flux SSE `/api/events`."""

import asyncio
import json
import threading
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from bunko.contracts.enums import EventType


@dataclass(frozen=True, slots=True)
class ServerEvent:
    id: int
    event: str
    data: dict[str, Any]

    def encode(self) -> str:
        """Formate la trame Server-Sent Events selon le standard `text/event-stream`."""
        payload = json.dumps(self.data, ensure_ascii=False)
        return f'id: {self.id}\nevent: {self.event}\ndata: {payload}\n\n'


def _deliver(q: asyncio.Queue[ServerEvent | None], item: ServerEvent | None) -> None:
    if q.full():
        try:
            q.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        q.put_nowait(item)
    except asyncio.QueueFull:
        pass


class EventBus:
    """Courtier Pub/Sub léger : publie depuis n'importe quel thread et réveille les abonnés `asyncio`."""

    def __init__(self, history_size: int = 100):
        self._lock = threading.Lock()
        self._seq = 0
        self._closed = False
        self._history: deque[ServerEvent] = deque(maxlen=history_size)
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[ServerEvent | None]]] = set()

    def open(self) -> None:
        with self._lock:
            self._closed = False

    def close(self) -> None:
        """Signale l'arrêt à tous les flux SSE actifs pour libérer immédiatement les connexions HTTP."""
        with self._lock:
            self._closed = True
            targets = list(self._subscribers)
        for loop, q in targets:
            try:
                loop.call_soon_threadsafe(_deliver, q, None)
            except RuntimeError:
                pass

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()

    def publish(self, event: EventType | str, data: dict[str, Any]) -> ServerEvent:
        with self._lock:
            self._seq += 1
            ev = ServerEvent(id=self._seq, event=str(event), data=data)
            self._history.append(ev)
            targets = list(self._subscribers) if not self._closed else []
        for loop, q in targets:
            try:
                loop.call_soon_threadsafe(_deliver, q, ev)
            except RuntimeError:
                pass
        return ev

    def replay_since(self, last_event_id: int) -> list[ServerEvent]:
        """Événements manqués depuis `last_event_id` (reconnexion automatique `Last-Event-ID`)."""
        with self._lock:
            return [ev for ev in self._history if ev.id > last_event_id]

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @asynccontextmanager
    async def subscribe(self, max_queue: int = 256):
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[ServerEvent | None] = asyncio.Queue(maxsize=max_queue)
        sub = (loop, q)
        with self._lock:
            if self._closed:
                q.put_nowait(None)
            else:
                self._subscribers.add(sub)
        try:
            yield q
        finally:
            with self._lock:
                self._subscribers.discard(sub)


bus = EventBus()
