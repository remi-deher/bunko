"""Chemins et réglages d'environnement communs à toute l'application."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # racine du projet (données, frontend/)
SRC = Path(__file__).resolve().parents[1]  # dossier à mettre dans PYTHONPATH des sous-processus
# Interface construite par Vite (`cd frontend && npm run build`) ; `BUNKO_WEB_DIR` permet de servir un autre dossier.
WEB = Path(os.environ.get('BUNKO_WEB_DIR') or ROOT / 'frontend' / 'dist')

DATA = Path(os.environ.get('MANGA_DATA', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'bibliotheque.sqlite3'
COVERS = DATA / 'covers'


def library_root() -> Path:
    """Dossier racine de stockage des mangas (`MANGA_LIBRARY_DIR`, sinon `library/` à la racine du projet, évalué à l'appel)."""
    override = os.environ.get('MANGA_LIBRARY_DIR')
    return Path(override) if override else ROOT / 'library'


def series_override(prefix: str, slug: str) -> Path | None:
    """Dossier imposé pour une série par `<prefix>_<SLUG>` (tirets remplacés par des soulignés), sinon None."""
    value = os.environ.get(f'{prefix}_{slug.upper().replace("-", "_")}')
    return Path(value) if value else None
