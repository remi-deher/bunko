"""Interrogation des sources dans un sous-processus (`rayon.browser.worker`)."""

import json
import os
import subprocess
import sys
from pathlib import Path

from rayon.config import ROOT
from rayon.errors import AppError
from rayon.processes import child_env

# MANGA_LOOKUP : script de remplacement (tests). Sinon, le module rayon.browser.worker.
LOOKUP = Path(os.environ['MANGA_LOOKUP']) if os.environ.get('MANGA_LOOKUP') else None


def worker_cmd():
    """Début de la commande du worker de recherche (à compléter par `chapters <url>` ou `search <q>`)."""
    return [sys.executable, '-u', *(['-m', 'rayon.browser.worker'] if LOOKUP is None else [str(LOOKUP)])]


def lookup(kind, arg):
    """Exécute le worker une fois et renvoie son résultat ; HTTP 502/504 en cas d'échec."""
    try:
        r = subprocess.run(
            [sys.executable, '-m', 'rayon.browser.worker', kind, arg],
            capture_output=True,
            text=True,
            timeout=180,
            cwd=ROOT,
            env=child_env(),
        )
    except subprocess.TimeoutExpired:
        raise AppError(504, 'La recherche a dépassé le délai prévu.')
    line = next((x[7:] for x in reversed(r.stdout.splitlines()) if x.startswith('RESULT:')), None)
    if not line:
        raise AppError(502, 'La source ne répond pas ou le navigateur hors écran a échoué.')
    data = json.loads(line)
    if data.get('error'):
        raise AppError(502, data['error'])
    return data
