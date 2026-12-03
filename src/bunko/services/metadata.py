"""Métadonnées `ComicInfo.xml` retouchées par l'utilisateur : lecture, enregistrement, aperçu et report sur les livres.

Les retouches vivent en base : elles servent aux livres créés ensuite (et recréés). Les fichiers existants ne changent que
par `apply`, qui ne réécrit que le `ComicInfo.xml` de chaque CBZ, sans rien retélécharger.
"""

import shutil
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from bunko import comicinfo, db
from bunko.contracts import EventType
from bunko.db import connect
from bunko.download.images import atomic_target
from bunko.errors import ConflictError, NotFoundError
from bunko.events import bus
from bunko.media import IMG_EXT
from bunko.services import library

MAX_EXISTING_XML = 1_000_000
_APPLY_LOCK = threading.Lock()


def _series(c, url: str):
    row = db.get_series(c, url)
    if not row:
        raise NotFoundError.series()
    return row


def _cbz_books(url: str) -> list[tuple[dict[str, Any], Path]]:
    """Livres de la série qui ont un fichier CBZ, avec son chemin."""
    directory = library.book_dir(url)
    out = []
    for book in library.list_books(url):
        name = next((f['name'] for f in book['files'] if f['format'] == 'cbz'), None)
        if name:
            out.append((book, directory / name))
    return out


def _pages(path: Path) -> int | None:
    try:
        with zipfile.ZipFile(path) as z:
            return sum(1 for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT)
    except (OSError, zipfile.BadZipFile):
        return None


def read(raw_url: str) -> dict[str, Any]:
    url = library.canon(raw_url)
    with connect() as c:
        title = _series(c, url)['title']
        series, books = db.series_metadata(c, url), db.books_metadata(c, url)
    return {
        'url': url,
        'title': title,
        'defaults': comicinfo.defaults(title, []),
        'fields': series,
        'books': [
            {
                'name': book['name'],
                'chapters': book['chapters'],
                'pages': book.get('pages') or _pages(path),
                'defaults': comicinfo.defaults(title, book['chapters']),
                'fields': books.get(book['name'], {}),
            }
            for book, path in _cbz_books(url)
        ],
    }


def _book(url: str, name: str) -> tuple[dict[str, Any], Path]:
    for book, path in _cbz_books(url):
        if book['name'] == name:
            return book, path
    raise NotFoundError('Livre CBZ introuvable.')


def save_series(raw_url: str, fields: dict[str, str]) -> dict[str, Any]:
    url = library.canon(raw_url)
    with connect() as c:
        _series(c, url)
        db.save_series_metadata(c, url, comicinfo.clean(fields, comicinfo.SERIES_FIELDS))
    return read(url)


def save_book(raw_url: str, name: str, fields: dict[str, str]) -> dict[str, Any]:
    url = library.canon(raw_url)
    _book(url, name)
    with connect() as c:
        _series(c, url)
        db.save_book_metadata(c, url, name, comicinfo.clean(fields, comicinfo.BOOK_FIELDS))
    return read(url)


def _existing_xml(archive: zipfile.ZipFile) -> ET.Element | None:
    try:
        if archive.getinfo(comicinfo.NAME).file_size >= MAX_EXISTING_XML:
            return None
        return ET.fromstring(archive.read(comicinfo.NAME))
    except (KeyError, ET.ParseError):
        return None


def _content(path: Path, fields: dict[str, str]) -> bytes:
    """`ComicInfo.xml` qu'aurait le livre `path` avec `fields` : signets et sens de lecture existants conservés."""
    with zipfile.ZipFile(path) as archive:
        existing = _existing_xml(archive)
        pages = sum(1 for i in archive.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT)
    bookmarks = []
    if existing is not None:
        for page in existing.iterfind('Pages/Page'):
            if page.get('Image', '').isdigit() and page.get('Bookmark'):
                bookmarks.append((int(page.get('Image')), page.get('Bookmark')))
        for node in existing.findall('Pages'):
            existing.remove(node)
    return comicinfo.build(fields, pages, bookmarks=bookmarks, existing=existing)


def _rewrite(path: Path, content: bytes) -> None:
    def write(temp: Path) -> None:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(temp, 'w', allowZip64=True) as target:
            for info in source.infolist():
                if info.filename == comicinfo.NAME:
                    continue
                with source.open(info) as data, target.open(info, 'w', force_zip64=True) as out:
                    shutil.copyfileobj(data, out)
            target.writestr(comicinfo.NAME, content)
        shutil.copymode(path, temp)  # le fichier temporaire est privé : Komga ou Kavita doivent pouvoir lire le résultat

    atomic_target(path, write)


def preview(raw_url: str, name: str, series: dict[str, str], book: dict[str, str]) -> dict[str, str]:
    """XML obtenu avec des retouches pas encore enregistrées."""
    url = library.canon(raw_url)
    entry, path = _book(url, name)
    with connect() as c:
        title = _series(c, url)['title']
    fields = comicinfo.merge(comicinfo.defaults(title, entry['chapters']), series, book)
    try:
        return {'xml': _content(path, fields).decode()}
    except (OSError, zipfile.BadZipFile) as exc:
        raise ConflictError('Ce fichier CBZ est illisible.') from exc


def apply(raw_url: str) -> dict[str, Any]:
    """Réécrit le `ComicInfo.xml` des CBZ existants avec les retouches enregistrées. Refusé pendant un téléchargement."""
    url = library.canon(raw_url)
    updated, failed = 0, []
    with _APPLY_LOCK:
        with connect() as c:
            title = _series(c, url)['title']
            if db.has_active_jobs(c, url):
                raise ConflictError('Une tâche de téléchargement est active pour cette série ; attendez sa fin.')
            series, books = db.series_metadata(c, url), db.books_metadata(c, url)
        for book, path in _cbz_books(url):
            if path.is_symlink():
                continue
            fields = comicinfo.merge(comicinfo.defaults(title, book['chapters']), series, books.get(book['name']))
            try:
                _rewrite(path, _content(path, fields))
                updated += 1
            except (OSError, zipfile.BadZipFile, RuntimeError):
                failed.append(path.name)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': url})
    return {'updated': updated, 'failed': failed}
