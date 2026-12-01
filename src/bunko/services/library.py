"""Bibliothèque : séries, états des chapitres, livres présents sur le disque."""

import json
import re
import shutil
import stat
import zipfile
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from bunko import db, sources
from bunko.config import library_root
from bunko.contracts import (
    ACTIVE_JOB_STATUSES,
    RETRYABLE_JOB_STATUSES,
    BookKind,
    ChapterState,
    EventType,
    JobStatus,
)
from bunko.db import connect
from bunko.download.images import IMG_EXT
from bunko.download.selection import chapter_label
from bunko.errors import ConflictError, InvalidInputError, NotFoundError
from bunko.events import bus
from bunko.naming import clean_title, legacy_slug_title, num, slug_title, volume_key
from bunko.services import covers as covers_service
from bunko.services import libraries
from bunko.services import lookup as lookup_service
from bunko.services.covers import cache_cover, remove_cached_cover
from bunko.services.libraries import root_for_series
from bunko.sources import canon, canon_with_slug, source_name, source_of

__all__ = ['canon', 'canon_with_slug', 'source_name', 'source_of']

BOOK_SUFFIXES = ('.cbz', '.pdf')


def _row_root(d: dict[str, Any]) -> Path | None:
    """Extrait le dossier racine de bibliothèque s'il a été joint à la ligne SQLite (`lib_path` / `lib_is_default`)."""
    has_join = 'lib_path' in d or 'lib_is_default' in d
    lib_path = d.pop('lib_path', None)
    lib_is_default = d.pop('lib_is_default', None)
    if not has_join:
        return None
    return library_root() if (lib_is_default or not lib_path) else Path(lib_path)


def book_dir(url: str, root: Path | None = None) -> Path:
    _, slug = canon_with_slug(url)
    return sources.for_slug(slug).books_dir(slug, root if root is not None else root_for_series(url))


def resolve_book_file(url: str, name: str) -> Path:
    """Valide le nom d'un livre téléchargeable (.cbz/.pdf) et renvoie son chemin vérifié."""
    if Path(name).name != name or Path(name).suffix.lower() not in BOOK_SUFFIXES:
        raise InvalidInputError('Nom de fichier invalide.')
    p = book_dir(url) / name
    if p.is_symlink() or not p.is_file():
        raise NotFoundError('Livre introuvable.')
    return p


# --- Suivi : stocké dans SQLite, écrit par le moteur de téléchargement ---
def _read_tracking(c, slug: str | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    done_by_slug: dict[str, dict[str, Any]] = {}
    books_by_slug: dict[str, dict[str, Any]] = {}
    for r in db.list_tracked_chapters(c, slug):
        done_by_slug.setdefault(r['slug'], {})[r['chapter']] = {'formats': json.loads(r['formats'])}
    for r in db.list_tracked_books(c, slug):
        books_by_slug.setdefault(r['slug'], {})[r['name']] = {
            'chapters': json.loads(r['chapters']),
            'formats': json.loads(r['formats']),
        }
    return done_by_slug, books_by_slug


def _load_tracking_data(slug: str | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Charge le suivi depuis SQLite : ({slug: {ch: info}}, {slug: {name: info}})."""
    with connect() as c:
        return _read_tracking(c, slug)


def tracking(slug: str, data=None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Entrées de suivi pour une série : (chapitres terminés, livres regroupés)."""
    done_by_slug, books_by_slug = _load_tracking_data(slug) if data is None else data
    return done_by_slug.get(slug, {}), books_by_slug.get(slug, {})


@lru_cache(maxsize=512)
def _scan_book_files(dir_str: str, mtime_ns: int) -> tuple[tuple[str, int, float, tuple[tuple[str, str, int], ...]], ...]:
    """Parcours disque d'un dossier `livres/`, mis en cache selon son `st_mtime_ns`."""
    del mtime_ns
    directory = Path(dir_str)
    groups: dict[str, dict[str, Any]] = {}
    for p in sorted(directory.iterdir()):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in BOOK_SUFFIXES:
            st = p.stat()
            g = groups.setdefault(p.stem, {'files': [], 'size': 0, 'modified': st.st_mtime})
            g['files'].append((p.name, p.suffix[1:].lower(), st.st_size))
            g['size'] += st.st_size
            g['modified'] = max(g['modified'], st.st_mtime)
    return tuple((stem, g['size'], g['modified'], tuple(g['files'])) for stem, g in groups.items())


@lru_cache(maxsize=4096)
def _cbz_page_count(path_str: str, mtime_ns: int, size: int) -> int | None:
    """Nombre de planches d'un CBZ (cache selon mtime/taille) ; None s'il est illisible."""
    del mtime_ns, size
    try:
        with zipfile.ZipFile(path_str) as z:
            return sum(1 for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT)
    except (OSError, zipfile.BadZipFile):
        return None


def _cached_book_scan(directory: Path) -> tuple[tuple[str, int, float, tuple[tuple[str, str, int], ...]], ...]:
    try:
        st = directory.stat()
    except OSError:
        return ()
    if not stat.S_ISDIR(st.st_mode):
        return ()
    return _scan_book_files(str(directory), st.st_mtime_ns)


def book_formats(url: str, stem: str) -> dict[str, Path]:
    """Retrouve les fichiers du catalogue en conservant leur nom exact."""
    directory = book_dir(url)
    for name, _, _, files in _cached_book_scan(directory):
        if name == stem:
            formats = {}
            for filename, fmt, _ in files:
                path = directory / filename
                if path.is_file() and not path.is_symlink():
                    if fmt not in formats or path.suffix == f'.{fmt}':
                        formats[fmt] = path
            return formats
    return {}


def chapter_states(
    url: str,
    chapters: list[str],
    tracked_data=None,
    *,
    root: Path | None = None,
    jobs_rows: list[Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """État de chaque chapitre : telecharge | en-cours | en-attente | erreur | interrompu | incertain | aucun.
    Un fichier seul ne suffit pas : il faut une trace de suivi qui le confirme."""
    _, slug = sources.series_url_and_slug(url)
    directory = book_dir(url, root=root)
    done, books = tracking(slug, tracked_data)
    scanned = _cached_book_scan(directory)
    present_files = {fname for _, _, _, files in scanned for fname, _, _ in files}
    present = {stem for stem, _, _, _ in scanned}
    covered: dict[str, tuple[bool, list[str], str]] = {}
    states: dict[str, dict[str, Any]] = {}
    for name, b in books.items():
        fmts = b.get('formats', [])
        ok = bool(fmts) and all(f'{name}.{f}' in present_files for f in fmts)
        for ch in b.get('chapters', []):
            covered[str(ch)] = (ok, fmts, name)
    if jobs_rows is None:
        with connect() as c:
            jobs = [dict(x) for x in db.series_jobs(c, url)]
    else:
        jobs = [dict(x) for x in jobs_rows]
    last: dict[str, str] = {}
    for j in jobs:
        for ch in j['selection'].split(','):
            last[ch] = j['status']
    for ch in chapters:
        label = chapter_label(num(ch))
        if ch in done:
            fmts = done[ch].get('formats', [])
            ok = all(f'{label}.{f}' in present_files for f in fmts) and bool(fmts)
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


def list_books(url: str, tracked_data=None, root: Path | None = None) -> list[dict[str, Any]]:
    """Livres regroupés par nom de base (CBZ et PDF ensemble)."""
    directory = book_dir(url, root=root)
    _, slug = sources.series_url_and_slug(url)
    scanned = _cached_book_scan(directory)
    if not scanned:
        return []
    _, tracked = tracking(slug, tracked_data)
    out = []
    for stem, size, modified, files in scanned:
        g: dict[str, Any] = {
            'name': stem,
            'files': [{'name': n, 'format': fmt, 'size': s} for n, fmt, s in files],
            'size': size,
            'modified': modified,
        }
        m = re.fullmatch(r'(chapitre|volume)-(\d+)(?:-(\d+))?', stem)
        if m:
            first = m.group(2).lstrip('0') or '0'
            number = first if not m.group(3) else f'{first}.{m.group(3)}'
            if m.group(1) == 'volume':
                number = format(volume_key(Decimal(number)), 'f')
            g.update(kind=BookKind.CHAPTER, chapters=[number])
            cbz = next((directory / n for n, fmt, _ in files if fmt == 'cbz'), None)
            if cbz is not None and cbz.is_file() and not cbz.is_symlink():
                st = cbz.stat()
                g['pages'] = _cbz_page_count(str(cbz), st.st_mtime_ns, st.st_size)
        elif stem in tracked:
            g.update(kind=BookKind.GROUPED, chapters=tracked[stem].get('chapters', []))
        elif stem.startswith('livre-chapitres-'):
            g.update(kind=BookKind.GROUPED, chapters=[])
        else:
            g.update(kind=BookKind.OTHER, chapters=[])
        out.append(g)
    return out


def series_row(row, tracked_data=None, with_books: bool = False, root: Path | None = None) -> dict[str, Any]:
    d = dict(row)
    row_root = _row_root(d)
    effective_root = root if root is not None else row_root
    d['chapters'] = json.loads(d['chapters'])
    d['source'] = source_name(d['url'])
    try:
        d['urls'] = json.loads(d.pop('chapter_urls', '{}') or '{}')
    except ValueError:
        d['urls'] = {}
    cover = d.get('cover') or ''
    d['cover'] = (
        ('/api/covers/' + cover[6:]) if cover.startswith('local:') else (covers_service.proxy_url(cover) if cover else None)
    )
    books = list_books(d['url'], tracked_data, root=effective_root)
    d['book_count'] = len(books)
    d['book_size'] = sum(x['size'] for x in books)
    if with_books:
        d['books'] = books
    return d


def list_series() -> list[dict[str, Any]]:
    """Toutes les séries (sans les adresses de chapitres), avec le titre et la source préférée de leur groupe."""
    with connect() as c:
        tracked_data = _read_tracking(c)
        raw_rows = db.list_series(c)
        groups = db.list_groups(c)
    rows = [series_row(x, tracked_data) for x in raw_rows]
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
        row = db.get_series_with_library(c, u)
        if not row:
            raise NotFoundError('Série non enregistrée.')
        tracked_data = _read_tracking(c, row['slug'])
        jobs_rows = [dict(x) for x in db.series_jobs(c, u)]
    row_dict = dict(row)
    root = _row_root(row_dict)
    d = series_row(row_dict, tracked_data, with_books=True, root=root)
    d['states'] = chapter_states(u, d['chapters'], tracked_data, root=root, jobs_rows=jobs_rows)
    return d


def series_details_many(urls: list[str]) -> list[dict[str, Any]]:
    """Fiches complètes de plusieurs séries en mutualisant la lecture SQLite et le suivi."""
    if not urls:
        return []
    with connect() as c:
        rows_by_url = db.get_series_many_with_library(c, urls)
        if any(u not in rows_by_url for u in urls):
            raise NotFoundError('Série non enregistrée.')
        tracked_data = _read_tracking(c)
        jobs_by_url = db.series_jobs_many(c, urls)
    out: list[dict[str, Any]] = []
    for u in urls:
        row_dict = dict(rows_by_url[u])
        root = _row_root(row_dict)
        d = series_row(row_dict, tracked_data, with_books=True, root=root)
        d['states'] = chapter_states(d['url'], d['chapters'], tracked_data, root=root, jobs_rows=jobs_by_url[u])
        out.append(d)
    return out


def add_series(raw_url: str, title: str | None = None, library_id: int | None = None) -> dict[str, Any]:
    """Découvre de façon synchrone les chapitres d'une série, l'enregistre et renvoie sa fiche complète.
    `library_id` ne s'applique qu'à une série nouvelle ; une série déjà enregistrée garde sa bibliothèque."""
    url, slug = canon_with_slug(raw_url)
    if library_id is not None:
        libraries.require_library(library_id)
    data = lookup_service.lookup('chapters', url)
    is_new = not is_registered(url)
    save_series(url, slug, title, data)
    if is_new and library_id is not None:
        libraries.assign_series(url, library_id)
    return series_detail(url)


def is_registered(url: str) -> bool:
    with connect() as c:
        return db.get_series(c, url) is not None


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


def delete_series(raw_url: str, delete_files: bool = False) -> dict[str, bool]:
    """Retire une série de la base (et ses fichiers si `delete_files=True`), hors tâche ou actualisation en cours."""
    from bunko.services import follow as follow_service
    from bunko.services import reader as reader_service
    from bunko.services import refresh as refresh_service

    url, slug = canon_with_slug(raw_url)
    if refresh_service.is_refreshing(url):
        raise ConflictError('Une actualisation est en cours pour cette série ; annulez-la d’abord.')
    with connect() as c:
        row = db.get_series_with_library(c, url)
        if not row:
            raise NotFoundError('Série non enregistrée.')
        if db.has_active_jobs(c, url):
            raise ConflictError('Une tâche de téléchargement est active pour cette série ; annulez-la d’abord.')
        gid = row['group_id']
        if gid is not None:
            members = db.group_member_urls(c, gid)
            if len(members) <= 2:
                db.clear_group(c, gid)
                db.delete_group(c, gid)
            else:
                db.set_series_group(c, url, None)
                db.replace_group_preferred(c, gid, url, next(x for x in members if x != url))
        cover_val = row['cover']
        row_dict = dict(row)
        root = _row_root(row_dict)
        db.delete_series_records(c, url, slug)
        remove_cover = bool(cover_val and cover_val.startswith('local:') and not db.is_cover_referenced(c, cover_val))
    follow_service.NOTES.pop(url, None)
    with refresh_service.rlock:
        refresh_service.FAILS.pop(url, None)
    if remove_cover:
        remove_cached_cover(cover_val)
    if delete_files:
        owner = sources.for_slug(slug)
        reader_service.close_zip_pool()
        for folder in (owner.books_dir(slug, root), owner.images_dir(slug, root)):
            if folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder, ignore_errors=True)
        series_folder = owner.books_dir(slug, root).parent
        try:
            if series_folder.is_dir() and not any(series_folder.iterdir()):
                series_folder.rmdir()
        except OSError:
            pass
        _scan_book_files.cache_clear()
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'series', 'url': url})
    return {'ok': True}
