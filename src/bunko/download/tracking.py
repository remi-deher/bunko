"""Suivi des chapitres terminés et des livres créés, par série : stocké dans la base SQLite de l'application."""

from decimal import Decimal, InvalidOperation

from bunko import db
from bunko.db import connect


def load_cached_chapter_urls(series_url: str) -> dict[Decimal, str]:
    """Adresses de chapitres déjà mémorisées dans SQLite pour `series_url` (`{Decimal: url}`)."""
    with connect() as c:
        db.ensure_schema(c)
        raw = db.series_chapter_urls(c, series_url)
    out: dict[Decimal, str] = {}
    for key, url in raw.items():
        if not isinstance(url, str) or not url:
            continue
        try:
            out[Decimal(str(key))] = url
        except InvalidOperation:
            continue
    return out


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


def load_metadata(series_url: str):
    """(titre de la série, retouches de la série, {nom du livre: retouches}) pour écrire les `ComicInfo.xml`."""
    with connect() as c:
        db.ensure_schema(c)
        row = db.get_series(c, series_url)
        return row['title'] if row else None, db.series_metadata(c, series_url), db.books_metadata(c, series_url)
