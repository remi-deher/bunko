"""Sous-processus : protocole JSON ligne par ligne (`PROGRESS:` / `RESULT:`), exécution bornée et arrêt propre."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from bunko.config import ROOT, SRC

PROGRESS_PREFIX = 'PROGRESS:'
RESULT_PREFIX = 'RESULT:'


@dataclass(slots=True)
class WorkerRunResult:
    result: dict[str, Any] | None
    stderr: list[str]
    timed_out: bool
    returncode: int


def child_env() -> dict[str, str]:
    """Environnement des sous-processus : `src/` dans PYTHONPATH pour que `python -m bunko...` fonctionne."""
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(SRC), env.get('PYTHONPATH')]))
    return env


def emit_ipc(prefix: str, payload: dict[str, Any], *, file=None) -> None:
    """Émet une ligne JSON préfixée (`PROGRESS:` ou `RESULT:`) à destination du processus parent."""
    print(prefix + json.dumps(payload, ensure_ascii=False), file=file or sys.stdout, flush=True)


def parse_ipc_line(line: str) -> tuple[str | None, Any]:
    """Décode une ligne `PROGRESS:{...}` ou `RESULT:{...}` ; renvoie `(None, None)` pour du texte ordinaire ou invalide."""
    for kind, prefix in (('PROGRESS', PROGRESS_PREFIX), ('RESULT', RESULT_PREFIX)):
        if line.startswith(prefix):
            try:
                return kind, json.loads(line[len(prefix) :])
            except ValueError:
                return kind, None
    return None, None


def spawn_process(args: Sequence[str], *, stdin: bool = False, merge_stderr: bool = False) -> subprocess.Popen[str]:
    """Lance un sous-processus Python isolé dans sa propre session (pour arrêt propre de tout son arbre)."""
    return subprocess.Popen(
        list(args),
        stdin=subprocess.PIPE if stdin else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
        text=True,
        cwd=ROOT,
        env=child_env(),
        start_new_session=True,
    )


def drain_stream(stream, max_lines: int = 20) -> deque[str]:
    """Lit un flux texte en arrière-plan et conserve ses `max_lines` dernières lignes."""
    buf: deque[str] = deque(maxlen=max_lines)

    def _read() -> None:
        try:
            for line in stream:
                buf.append(line.rstrip())
        finally:
            stream.close()

    if stream is not None:
        threading.Thread(target=_read, daemon=True).start()
    return buf


def stop_proc(proc: subprocess.Popen[Any], grace: float = 8.0) -> None:
    """Arrêt propre du groupe de processus (SIGTERM : le navigateur est fermé par le script), puis forcé après `grace` s."""
    group_alive = True
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        group_alive = False
    except OSError:
        group_alive = False
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                return
    if not group_alive and proc.poll() is not None:
        return

    def force() -> None:
        deadline = time.monotonic() + grace
        if proc.poll() is None:
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
        while group_alive and time.monotonic() < deadline:
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                return
            except OSError:
                break
            time.sleep(min(0.05, max(0.01, deadline - time.monotonic())))
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass

    threading.Thread(target=force, daemon=True).start()


def run_json_worker(
    args: Sequence[str],
    *,
    timeout: float,
    on_spawn: Callable[[subprocess.Popen[str]], None] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> WorkerRunResult:
    """Exécute un worker ponctuel, relaye ses lignes `PROGRESS:`, capte `RESULT:` et garantit son arrêt au délai."""
    proc = spawn_process(args)
    stderr_tail = drain_stream(proc.stderr)
    if on_spawn is not None:
        on_spawn(proc)

    timed_out = False

    def _on_timeout() -> None:
        nonlocal timed_out
        timed_out = True
        stop_proc(proc)

    watchdog = threading.Timer(timeout, _on_timeout)
    watchdog.start()
    result: dict[str, Any] | None = None
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            kind, payload = parse_ipc_line(raw)
            if kind == 'PROGRESS' and isinstance(payload, dict) and on_progress is not None:
                on_progress(payload)
            elif kind == 'RESULT' and isinstance(payload, dict):
                result = payload
        code = proc.wait()
    finally:
        watchdog.cancel()
        if proc.stdout:
            proc.stdout.close()
    return WorkerRunResult(result=result, stderr=list(stderr_tail), timed_out=timed_out, returncode=code)
