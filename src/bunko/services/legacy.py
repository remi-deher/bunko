"""Import ponctuel du suivi d'anciens scripts de téléchargement (fichier JSON `{slug: {url, completed, books}}`)."""

import json
from pathlib import Path

from bunko import db
from bunko.db import connect
from bunko.errors import InvalidInputError
from bunko.naming import slug_title


def import_legacy_file(path: Path) -> tuple[int, int]:
    """Importe séries, chapitres et livres suivis sans rien écraser ; renvoie (séries ajoutées, chapitres suivis)."""
    try:
        blob = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise InvalidInputError(f'Fichier illisible : {exc}') from exc
    if not isinstance(blob, dict):
        raise InvalidInputError('Fichier invalide : un dictionnaire {série: suivi} est attendu.')
    db.init()
    with connect() as c:
        before = c.execute('SELECT COUNT(*) FROM series').fetchone()[0]
        for slug, entry in blob.items():
            if isinstance(entry, dict) and entry.get('url'):
                db.add_series_stub(c, entry['url'], slug, slug_title(slug))
        db.import_tracking_blob(c, blob, replace=False)
        after = c.execute('SELECT COUNT(*) FROM series').fetchone()[0]
        chapters = c.execute('SELECT COUNT(*) FROM tracked_chapters').fetchone()[0]
    return after - before, chapters
