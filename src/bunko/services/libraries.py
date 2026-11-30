"""Bibliothèques : dossier racine où une série écrit ses images et ses livres."""

from pathlib import Path

from bunko import db
from bunko.config import library_root
from bunko.db import connect


def root_for_series(url: str) -> Path:
    """Dossier racine de la bibliothèque d'une série. La bibliothèque par défaut suit `library_root()` (donc
    `MANGA_LIBRARY_DIR`), évalué à l'appel ; une série sans rattachement y revient aussi."""
    with connect() as c:
        row = db.series_library(c, url)
    if row is None or row['is_default']:
        return library_root()
    return Path(row['path'])
