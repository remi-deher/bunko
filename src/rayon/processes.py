"""Sous-processus : environnement des enfants et arrêt propre."""

import os
import signal
import subprocess
import threading

from rayon.config import SRC


def child_env():
    """Environnement des sous-processus : `src/` dans PYTHONPATH pour que `python -m rayon...` fonctionne."""
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(SRC), env.get('PYTHONPATH')]))
    return env


def stop_proc(proc):
    """Arrêt propre (SIGTERM : le navigateur est fermé par le script), puis forcé après 8 s."""
    try:
        proc.terminate()
    except OSError:
        return

    def force():
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass

    threading.Thread(target=force, daemon=True).start()
