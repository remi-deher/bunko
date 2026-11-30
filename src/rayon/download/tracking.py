"""Fichier de suivi : chapitres terminés et livres créés, par série (lu aussi par l'application)."""

import json
import os
from pathlib import Path

from rayon.download.images import atomic_target

LIBRARY_PATH = Path(os.environ.get('MANGA_LEGACY_LIBRARY', str(Path.home() / '.local/share/mangas-origines/bibliotheque.json')))


def load_library():
    if not LIBRARY_PATH.exists():
        return {}
    with LIBRARY_PATH.open(encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('bibliothèque invalide : dictionnaire attendu')
    return data


def save_library(library):
    def write(temp):
        temp.write_text(json.dumps(library, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    atomic_target(LIBRARY_PATH, write)
