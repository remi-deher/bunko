"""Cache mémoire à durée de vie limitée (TTL) et taille bornée, sûr entre threads."""

import threading
import time


class TTLCache[K, V]:
    """Cache simple par horloge monotone : expire après `ttl` secondes et évince les entrées les plus anciennes."""

    def __init__(self, ttl: float, maxsize: int = 200):
        self.ttl = ttl
        self.maxsize = maxsize
        self._data: dict[K, tuple[float, V]] = {}
        self._lock = threading.Lock()

    def get(self, key: K) -> V | None:
        now = time.monotonic()
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if now - hit[0] >= self.ttl:
                self._data.pop(key, None)
                return None
            return hit[1]

    def set(self, key: K, value: V) -> None:
        now = time.monotonic()
        with self._lock:
            self._data[key] = (now, value)
            overflow = len(self._data) - self.maxsize
            if overflow > 0:
                for oldest in sorted(self._data, key=lambda k: self._data[k][0])[:overflow]:
                    self._data.pop(oldest, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)
