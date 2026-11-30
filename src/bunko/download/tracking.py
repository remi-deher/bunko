"""Suivi des chapitres terminés et des livres créés, par série : stocké dans la base SQLite de l'application."""

from bunko import db
from bunko.db import connect


def load_library(slug):
    """Suivi existant de la série, sous la forme `{slug: {'completed': {...}, 'books': {...}}}`."""
    with connect() as c:
        db.ensure_schema(c)
        completed, books = db.load_tracking_entry(c, slug)
    entry = {'completed': completed}
    if books:
        entry['books'] = books
    return {slug: entry}


def save_library(library):
    """Enregistre le suivi (upsert) ; seuls les livres listés dans `removed_books` sont supprimés."""
    with connect() as c:
        for slug, entry in library.items():
            db.save_tracking_entry(c, slug, entry.get('completed', {}), entry.get('books', {}), entry.pop('removed_books', ()))
