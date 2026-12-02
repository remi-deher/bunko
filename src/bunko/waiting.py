"""Attentes bornées : une condition interrogée régulièrement, jusqu'à un délai, interruptible. Remplace les boucles
`while True: … time.monotonic() … time.sleep()` recopiées dans le navigateur et les sources."""

import time
from collections.abc import Callable

StopCallback = Callable[[], bool]  # vrai : interrompre l'attente

CANCELLED = 'actualisation annulée'  # message levé quand `stop()` demande l'interruption


def poll_until[T](
    check: Callable[[], T],
    timeout: float,
    message: str,
    *,
    interval: float = 0.2,
    stop: StopCallback | None = None,
) -> T:
    """Appelle `check` jusqu'à ce qu'il renvoie une valeur vraie, qui est renvoyée. RuntimeError(`message`) une fois `timeout`
    secondes écoulées, RuntimeError(CANCELLED) si `stop()` devient vrai. `check` peut lui-même lever pour abandonner."""
    end = time.monotonic() + timeout
    while True:
        if stop is not None and stop():
            raise RuntimeError(CANCELLED)
        value = check()
        if value:
            return value
        if time.monotonic() >= end:
            raise RuntimeError(message)
        time.sleep(interval)


def pause(seconds: float, stop: StopCallback | None = None, step: float = 0.2) -> None:
    """Attend `seconds` secondes par petits pas ; RuntimeError(CANCELLED) dès que `stop()` devient vrai."""
    end = time.monotonic() + seconds
    while True:
        if stop is not None and stop():
            raise RuntimeError(CANCELLED)
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(step, left))
