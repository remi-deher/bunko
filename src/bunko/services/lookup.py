"""Interrogation des sources dans un sous-processus (`bunko.browser.worker`)."""

import os
import sys
from pathlib import Path
from typing import Any

from bunko.errors import SourceTimeoutError, SourceUnavailableError
from bunko.processes import run_json_worker

# MANGA_LOOKUP : script de remplacement (tests), lu aussi à l'exécution si défini après l'import.
LOOKUP: Path | None = None


def worker_cmd() -> list[str]:
    """Début de la commande du worker de recherche (à compléter par `chapters <url>` ou `search <q>`)."""
    override = LOOKUP or os.environ.get('MANGA_LOOKUP')
    return [sys.executable, '-u', *(['-m', 'bunko.browser.worker'] if override is None else [str(Path(override))])]


def lookup(kind: str, arg: str) -> dict[str, Any]:
    """Exécute le worker une fois et renvoie son résultat ; lève une erreur métier en cas d'échec."""
    run = run_json_worker([*worker_cmd(), kind, arg], timeout=180)
    if run.timed_out:
        raise SourceTimeoutError('La recherche a dépassé le délai prévu.')
    if run.result is None:
        raise SourceUnavailableError('La source ne répond pas ou le navigateur hors écran a échoué.')
    if run.result.get('error'):
        raise SourceUnavailableError(run.result['error'])
    return run.result


_DEFAULT_LOOKUP = lookup


def has_custom_lookup() -> bool:
    """Vrai lorsqu'un test remplace `lookup` ou définit `MANGA_LOOKUP`."""
    return LOOKUP is not None or bool(os.environ.get('MANGA_LOOKUP')) or lookup is not _DEFAULT_LOOKUP
