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

IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif')


def import_library_path():
    """Fichier de suivi des anciens scripts, importé au premier lancement (lu à chaque appel)."""
    default = Path.home() / '.local/share/mangas-origines/bibliotheque.json'
    return Path(os.environ.get('MANGA_IMPORT_LIBRARY', str(default)))
