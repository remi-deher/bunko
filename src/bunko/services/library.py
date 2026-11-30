"""Bibliothèque : séries, états des chapitres, livres présents sur le disque."""

import json
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bunko import db, sources
from bunko.config import DATA, import_library_path
from bunko.contracts import (
    ACTIVE_JOB_STATUSES,
    RETRYABLE_JOB_STATUSES,
    BookKind,
    ChapterState,
    EventType,
    JobStatus,
)
from bunko.db import connect
from bunko.download.selection import chapter_label
from bunko.errors import ConflictError, InvalidInputError, NotFoundError
from bunko.events import bus
from bunko.naming import clean_title, legacy_slug_title, num, slug_title
from bunko.services import lookup as lookup_service
from bunko.services.covers import cache_cover

BOOK_SUFFIXES = ('.cbz', '.pdf')


def source_of(url: str):
    source = sources.for_url(url)
    if source is None:
        raise InvalidInputError('Source inconnue pour cette adresse.')
    return source


def source_name(url: str) -> str:
    source = sources.for_url(url)
    return source.name if source else (urlparse(url).hostname or '?')


def canon(url: str) -> str:
    """Adresse canonique d'une série ; InvalidInputError si elle n'est reconnue par aucune source."""
    try:
        return sources.series_url_and_slug(url)[0]
    except ValueError as e:
        raise InvalidInputError(str(e))


def canon_with_slug(url: str) -> tuple[str, str]:
    """(adresse canonique, slug) d'une série ; InvalidInputError si invalide."""
    try:
        return sources.series_url_and_slug(url)
    except ValueError as e:
        raise InvalidInputError(str(e))


def book_dir(url: str) -> Path:
    _, slug = canon_with_slug(url)
    return sources.for_slug(slug).books_dir(slug)


def resolve_book_file(url: str, name: str) -> Path:
    """Valide le nom d'un livre téléchargeable (.cbz/.pdf) et renvoie son chemin vérifié."""
    if Path(name).name != name or Path(name).suffix.lower() not in BOOK_SUFFIXES:
        raise InvalidInputError('Nom de fichier invalide.')
    p = book_dir(url) / name
    if p.is_symlink() or not p.is_file():
        raise NotFoundError('Livre introuvable.')
    return p


# --- Suivi : stocké dans SQLite, synchronisé si les fichiers JSON du script changent ---
_SYNC_LOCK = threading.Lock()
_SYNCED_MTIMES: dict[tuple[str, str], tuple[int, int]] = {}


def sync_tracking() -> None:
    """Importe les modifications récentes des fichiers JSON de suivi dans SQLite (stat uniquement si inchangés)."""
    imported = import_library_path()
    sources_to_sync = (*(((imported, False),) if imported else ()), (DATA / 'suivi-scripts.json', True))
    with _SYNC_LOCK:
        for path, replace in sources_to_sync:
            p = Path(path)
            try:
                st = p.stat()
            except OSError:
                continue
            key = (str(p), str(db.DB_PATH))
            sig = (st.st_mtime_ns, st.st_size)
            if _SYNCED_MTIMES.get(key) == sig:
                continue
            try:
                blob = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(blob, dict):
                with connect() as c:
                    db.import_tracking_blob(c, blob, replace=replace)
            _SYNCED_MTIMES[key] = sig


def _load_tracking_data(slug: str | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Charge le suivi depuis SQLite : ({slug: {ch: info}}, {slug: {name: info}})."""
    sync_tracking()
    done_by_slug: dict[str, dict[str, Any]] = {}
    books_by_slug: dict[str, dict[str, Any]] = {}
    with connect() as c:
        for r in db.list_tracked_chapters(c, slug):
            done_by_slug.setdefault(r['slug'], {})[r['chapter']] = {'formats': json.loads(r['formats'])}
        for r in db.list_tracked_books(c, slug):
            books_by_slug.setdefault(r['slug'], {})[r['name']] = {
                'chapters': json.loads(r['chapters']),
                'formats': json.loads(r['formats']),
            }
    return done_by_slug, books_by_slug


def tracking(slug: str, data=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Entrées de suivi pour une série : (chapitres terminés, livres regroupés)."""
    done_by_slug, books_by_slug = _load_tracking_data(slug) if data is None else data
    return done_by_slug.get(slug, {}), books_by_slug.get(slug, {})


def chapter_states(url: str, chapters: list[str], tracked_data=None) -> dict[str, dict[str, Any]]:
    """État de chaque chapitre : telecharge | en-cours | en-attente | erreur | interrompu | incertain | aucun.
    Un fichier seul ne suffit pas : il faut une trace de suivi qui le confirme."""
    _, slug = sources.series_url_and_slug(url)
    directory = book_dir(url)
    done, books = tracking(slug, tracked_data)
    covered: dict[str, tuple[bool, list[str], str]] = {}
    states: dict[str, dict[str, Any]] = {}
    for name, b in books.items():
        files = [directory / f'{name}.{f}' for f in b.get('formats', [])]
        ok = bool(files) and all(f.is_file() for f in files)
        for ch in b.get('chapters', []):
            covered[str(ch)] = (ok, b.get('formats', []), name)
    try:
        present = {p.stem for p in directory.iterdir() if p.is_file() and p.suffix.lower() in BOOK_SUFFIXES}
    except OSError:
        present = set()
    with connect() as c:
        jobs = [dict(x) for x in db.series_jobs(c, url)]
    last: dict[str, str] = {}
    for j in jobs:
        for ch in j['selection'].split(','):
            last[ch] = j['status']
    for ch in chapters:
        label = chapter_label(num(ch))
        if ch in done:
            fmts = done[ch].get('formats', [])
            ok = all((directory / f'{label}.{f}').is_file() for f in fmts) and bool(fmts)
            info: dict[str, Any] = {
                'state': ChapterState.DOWNLOADED if ok else ChapterState.UNCERTAIN,
                'formats': fmts,
                'note': '' if ok else 'Suivi présent mais fichier introuvable.',
                'book': label if label in present else None,
            }
        elif ch in covered:
            ok, fmts, stem = covered[ch]
            info = {
                'state': ChapterState.DOWNLOADED if ok else ChapterState.UNCERTAIN,
                'formats': fmts,
                'note': 'Inclus dans un livre regroupé.' if ok else 'Livre regroupé introuvable.',
                'book': stem if stem in present else None,
            }
        elif label in present:
            info = {
                'state': ChapterState.UNCERTAIN,
                'formats': [],
                'note': 'Fichier présent mais non confirmé par le suivi.',
                'book': label,
            }
        else:
            info = {'state': ChapterState.NONE, 'formats': [], 'note': '', 'book': None}
        st = last.get(ch)
        if st in ACTIVE_JOB_STATUSES:
            info.update(
                state=ChapterState.PENDING if st == JobStatus.PENDING else ChapterState.RUNNING,
                note='Dans une tâche active.',
            )
        elif info['state'] != ChapterState.DOWNLOADED and st in RETRYABLE_JOB_STATUSES:
            info.update(
                state=ChapterState.ERROR if st == JobStatus.ERROR else ChapterState.INTERRUPTED,
                note='Dernière tâche en erreur.' if st == JobStatus.ERROR else 'Dernière tâche interrompue.',
            )
        states[ch] = info
    return states


def list_books(url: str, tracked_data=None) -> list[dict[str, Any]]:
    """Livres regroupés par nom de base (CBZ et PDF ensemble)."""
    directory = book_dir(url)
    _, slug = sources.series_url_and_slug(url)
    if not directory.is_dir():
        return []
    _, tracked = tracking(slug, tracked_data)
    groups: dict[str, dict[str, Any]] = {}
    for p in sorted(directory.iterdir()):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in BOOK_SUFFIXES:
            st = p.stat()
            g = groups.setdefault(p.stem, {'name': p.stem, 'files': [], 'size': 0, 'modified': st.st_mtime})
            g['files'].append({'name': p.name, 'format': p.suffix[1:].lower(), 'size': st.st_size})
            g['size'] += st.st_size
            g['modified'] = max(g['modified'], st.st_mtime)
    out = []
    for stem, g in groups.items():
        m = re.fullmatch(r'chapitre-(\d+)(?:-(\d+))?', stem)
        if m:
            first = m.group(1).lstrip('0') or '0'
            g.update(kind=BookKind.CHAPTER, chapters=[first if not m.group(2) else f'{first}.{m.group(2)}'])
        elif stem in tracked:
            g.update(kind=BookKind.GROUPED, chapters=tracked[stem].get('chapters', []))
        elif stem.startswith('livre-chapitres-'):
            g.update(kind=BookKind.GROUPED, chapters=[])
        else:
            g.update(kind=BookKind.OTHER, chapters=[])
        out.append(g)
    return out


def series_row(row, tracked_data=None, with_books: bool = False) -> dict[str, Any]:
    d = dict(row)
    d['chapters'] = json.loads(d['chapters'])
    d['source'] = source_name(d['url'])
    try:
        d['urls'] = json.loads(d.pop('chapter_urls', '{}') or '{}')
    except ValueError:
        d['urls'] = {}
    cover = d.get('cover') or ''
    d['cover'] = ('/api/covers/' + cover[6:]) if cover.startswith('local:') else (cover or None)
    books = list_books(d['url'], tracked_data)
    d['book_count'] = len(books)
    d['book_size'] = sum(x['size'] for x in books)
    if with_books:
        d['books'] = books
    return d


def list_series() -> list[dict[str, Any]]:
    """Toutes les séries (sans les adresses de chapitres), avec le titre et la source préférée de leur groupe."""
    tracked_data = _load_tracking_data()
    with connect() as c:
        rows = [series_row(x, tracked_data) for x in db.list_series(c)]
        groups = db.list_groups(c)
    for r in rows:
        r.pop('urls', None)
        g = groups.get(r.get('group_id'))
        if g:
            r['group_title'] = g['title']
            r['group_preferred'] = g['preferred']
    return rows


def series_detail(url: str) -> dict[str, Any]:
    """Fiche d'une série déjà enregistrée, sans interroger la source."""
    u = canon(url)
    with connect() as c:
        row = db.get_series(c, u)
    if not row:
        raise NotFoundError('Série non enregistrée.')
    tracked_data = _load_tracking_data(row['slug'])
    d = series_row(row, tracked_data, with_books=True)
    d['states'] = chapter_states(u, d['chapters'], tracked_data)
    return d


def series_details_many(urls: list[str]) -> list[dict[str, Any]]:
    """Fiches complètes de plusieurs séries en mutualisant la lecture SQLite et le suivi."""
    if not urls:
        return []
    tracked_data = _load_tracking_data()
    with connect() as c:
        rows = [db.get_series(c, u) for u in urls]
    out: list[dict[str, Any]] = []
    for row in rows:
        if not row:
            raise NotFoundError('Série non enregistrée.')
        d = series_row(row, tracked_data, with_books=True)
        d['states'] = chapter_states(d['url'], d['chapters'], tracked_data)
        out.append(d)
    return out


def add_series(raw_url: str, title: str | None = None) -> dict[str, Any]:
    """Découvre de façon synchrone les chapitres d'une série, l'enregistre et renvoie sa fiche complète."""
    url, slug = canon_with_slug(raw_url)
    data = lookup_service.lookup('chapters', url)
    save_series(url, slug, title, data)
    return series_detail(url)


def save_series(url: str, slug: str, title_in: str | None, data: dict[str, Any]) -> list[str]:
    """Enregistre une liste de chapitres, sans jamais remplacer une liste existante par une liste vide ou incomplète.
    Renvoie les chapitres ajoutés (dans l'ordre de la source) ; vide à la première découverte de la série."""
    chapters = data.get('chapters') or []
    if not chapters:
        raise ConflictError('La source a renvoyé une liste vide ; la liste précédente est conservée.')
    cover = cache_cover(url, data.get('cover'))
    with connect() as c:
        old = db.get_series(c, url)
        before = len(json.loads(old['chapters'])) if old else 0
        if before >= 10 and len(chapters) < 0.8 * before:
            raise ConflictError(
                f'La nouvelle liste semble incomplète ({len(chapters)} chapitres au lieu de {before}) ; '
                'la liste précédente est conservée.'
            )
        # Un titre choisi (recherche, saisie) ou lu sur la page est conservé ; un titre jamais choisi, reconstruit à partir de
        # l'adresse par une ancienne version, est remplacé par le titre de la page (ou, à défaut, par un repli plus propre).
        auto = bool(old) and old['title'] in (legacy_slug_title(slug), slug_title(slug))
        if clean_title(title_in):
            title = clean_title(title_in)
        elif old and not auto:
            title = old['title']
        else:
            title = clean_title(data.get('title')) or (slug_title(slug) if auto or not old else old['title'])
        added = [] if not old else [ch for ch in chapters if ch not in set(json.loads(old['chapters']))]
        db.save_chapters(c, url, slug, title, chapters, cover, data.get('urls'))
        if added:
            db.mark_new_chapters(c, url)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': url})
    if added:
        bus.publish(EventType.SERIES_NEW_CHAPTERS, {'url': url, 'title': title, 'chapters': added})
    return added
