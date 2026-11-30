"""Chemins et réglages d'environnement communs à toute l'application."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # racine du projet (données, web/)
SRC = Path(__file__).resolve().parents[1]  # dossier à mettre dans PYTHONPATH des sous-processus
WEB = ROOT / 'web'

DATA = Path(os.environ.get('MANGA_DATA', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'bibliotheque.sqlite3'
COVERS = DATA / 'covers'


# Le moteur de téléchargement lit ce fichier de suivi (écrit dans le dossier de données).
os.environ['MANGA_LEGACY_LIBRARY'] = str(DATA / 'suivi-scripts.json')


def library_root() -> Path:
    """Dossier racine de stockage des mangas (`MANGA_LIBRARY_DIR`, sinon `~/Mangas` évalué à l'appel)."""
    override = os.environ.get('MANGA_LIBRARY_DIR')
    return Path(override) if override else Path.home() / 'Mangas'


def import_library_path() -> Path | None:
    """Ancien fichier de suivi à importer au premier lancement : `MANGA_IMPORT_LIBRARY`, sinon aucun (lu à chaque appel)."""
    value = os.environ.get('MANGA_IMPORT_LIBRARY')
    return Path(value) if value else None


def series_override(prefix: str, slug: str) -> Path | None:
    """Dossier imposé pour une série par `<prefix>_<SLUG>` (tirets remplacés par des soulignés), sinon None."""
    value = os.environ.get(f'{prefix}_{slug.upper().replace("-", "_")}')
    return Path(value) if value else None
