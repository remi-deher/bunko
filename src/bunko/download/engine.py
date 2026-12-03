"""Orchestration d'un téléchargement : chapitres (un livre par chapitre) ou livres regroupés, et suivi des livres créés."""

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image

from bunko import comicinfo
from bunko.contracts.enums import Grouping
from bunko.download.books import make_cbz, make_pdf
from bunko.download.chapters import download_chapter
from bunko.download.images import atomic_target
from bunko.download.options import DownloadOptions
from bunko.download.progress import noop
from bunko.download.selection import book_stem, chapter_label, grouped_name
from bunko.download.tracking import load_metadata, save_library
from bunko.http import AccessDenied, RemoteNotFound, caused_by
from bunko.naming import unit_title

BOOK_WRITERS = (('cbz', make_cbz), ('pdf', make_pdf))
DOWNLOAD_ERRORS = (RuntimeError, OSError, ValueError, Image.DecompressionBombError)


def _prepare_entry(
    library: dict[str, Any], slug: str, series_url: str, opts: DownloadOptions, source: Path, destination: Path
) -> dict[str, Any]:
    entry = library.setdefault(slug, {'url': series_url, 'completed': {}})
    entry.update(
        {
            'url': series_url,
            'lecture': str(opts.lecture),
            'format': str(opts.format),
            'source': str(source),
            'destination': str(destination),
        }
    )
    entry.setdefault('completed', {})
    return entry


def _write_book_formats(
    stem: str,
    images: list[Path],
    destination: Path,
    opts: DownloadOptions,
    bookmarks: list[tuple[int, str]] | None = None,
    *,
    fields: dict[str, str] | None = None,
    unit: str = 'images',
    kept_hint: str = '',
) -> tuple[list[str], list[str]]:
    """Crée les fichiers CBZ/PDF demandés pour `stem` ; renvoie (formats produits, noms de fichiers existants conservés)."""
    produced: list[str] = []
    kept: list[str] = []
    for fmt, writer in BOOK_WRITERS:
        if fmt not in opts.formats:
            continue
        target = destination / f'{stem}.{fmt}'
        if target.exists() and not opts.replace:
            print(f'  {target.name} : existe déjà, conservé{kept_hint}', flush=True)
            kept.append(target.name)
            continue
        print(f'  {target.name} : création ({len(images)} {unit})...', flush=True)
        extra = (fields,) if fmt == 'cbz' else ()  # seuls les CBZ portent un ComicInfo.xml
        atomic_target(target, lambda temp, w=writer, e=extra: w(temp, images, opts.lecture, bookmarks, *e))
        if unit == 'images':
            print(f'  {target.name} : créé.', flush=True)
        produced.append(fmt)
    return produced, kept


def _merge_formats(previous: dict[str, Any], produced: list[str], opts: DownloadOptions, destination: Path) -> list[str]:
    if previous.get('lecture') == opts.lecture and previous.get('destination') == str(destination):
        return sorted(set(produced) | set(previous.get('formats', [])))
    return produced


def _book_fields(metadata, stem: str, chapters) -> dict[str, str]:
    """Champs `ComicInfo.xml` d'un livre : valeurs automatiques, puis retouches enregistrées de la série et du livre."""
    title, series, books = metadata
    return comicinfo.merge(comicinfo.defaults(title, list(map(str, chapters))), series, books.get(stem))


def _print_summary(rows: Sequence[tuple[str, list[str]]], destination: Path, *, untried: int = 0) -> None:
    print('\nBilan :')
    for title, values in rows:
        print(f'  {title} : ' + (', '.join(values) if values else 'aucun'))
    if untried > 0:
        print(f'  Non traités : {untried}')
    print(f'  Livres : {destination}')


def _download_with_rediscover(label, chapter, found, source, opts, progress, state):
    try:
        return download_chapter(label, found[chapter], source, opts.pause, opts.ignore_error, progress)
    except DOWNLOAD_ERRORS as exc:
        rediscover = state.get('rediscover')
        if not caused_by(exc, RemoteNotFound) or rediscover is None:  # adresse périmée : une redécouverte, une fois
            raise
        state['rediscover'] = None
        fresh = rediscover()
        found.update(fresh)
        if chapter not in fresh:
            raise
        return download_chapter(label, found[chapter], source, opts.pause, opts.ignore_error, progress)


def run_per_chapter(
    opts: DownloadOptions,
    chapters,
    found,
    source,
    destination,
    slug,
    series_url,
    library,
    progress=noop,
    rediscover=None,
    prefix=None,
) -> int:
    metadata = load_metadata(series_url)
    failures: list[str] = []
    successes: list[str] = []
    incomplete: list[str] = []
    preserved: list[str] = []
    state = {'rediscover': rediscover}
    entry = _prepare_entry(library, slug, series_url, opts, source, destination)
    for chapter in chapters:
        label = chapter_label(chapter)
        try:
            images, skipped = _download_with_rediscover(label, chapter, found, source, opts, progress, state)
            stem = book_stem(label, prefix)
            produced, kept = _write_book_formats(
                stem,
                images,
                destination,
                opts,
                fields=_book_fields(metadata, stem, [chapter]),
                unit='images',
                kept_hint=' (utilisez --remplacer pour le recréer)',
            )
            if skipped:
                incomplete.append(str(chapter))
            else:
                (preserved if kept else successes).append(str(chapter))
                merged = _merge_formats(entry['completed'].get(str(chapter), {}), produced, opts, destination)
                if merged:
                    entry['completed'][str(chapter)] = {
                        'formats': merged,
                        'lecture': str(opts.lecture),
                        'destination': str(destination),
                    }
            save_library(library)
        except DOWNLOAD_ERRORS as exc:
            print(f'  Erreur {label} : {exc}', file=sys.stderr, flush=True)
            failures.append(str(chapter))
            if caused_by(exc, AccessDenied):  # le site refuse : inutile d'essayer les suivants
                break
    attempted = len(successes) + len(incomplete) + len(preserved) + len(failures)
    _print_summary(
        (
            ('Créés', successes),
            ('Incomplets', incomplete),
            ('Livres existants conservés', preserved),
            ('En erreur', failures),
        ),
        destination,
        untried=len(chapters) - attempted,
    )
    return 1 if failures or incomplete else 0


def run_grouped(
    opts: DownloadOptions,
    chapters,
    found,
    source,
    destination,
    slug,
    series_url,
    library,
    progress=noop,
    rediscover=None,
    prefix=None,
) -> int:
    metadata = load_metadata(series_url)
    size = opts.batch_size if opts.grouping == Grouping.BATCHES else len(chapters)
    groups = [chapters[i : i + size] for i in range(0, len(chapters), size)]
    state = {'rediscover': rediscover}
    entry = _prepare_entry(library, slug, series_url, opts, source, destination)
    books = entry.setdefault('books', {})
    created: list[str] = []
    incomplete: list[str] = []
    kept: list[str] = []
    failures: list[str] = []
    for group in groups:
        name = grouped_name(group, prefix)
        print(f'\nLivre {name} : chapitres ' + ', '.join(map(str, group)), flush=True)
        images: list[Path] = []
        bookmarks: list[tuple[int, str]] = []
        skipped_total = 0
        try:
            for chapter in group:
                chapter_images, skipped = _download_with_rediscover(
                    chapter_label(chapter), chapter, found, source, opts, progress, state
                )
                bookmarks.append((len(images), unit_title(chapter)))
                images.extend(chapter_images)
                skipped_total += skipped
            fields = _book_fields(metadata, name, group)
            produced, kept_files = _write_book_formats(name, images, destination, opts, bookmarks, fields=fields, unit='pages')
            kept.extend(kept_files)
            created.extend(f'{name}.{fmt}' for fmt in produced)
            if skipped_total:
                incomplete.append(f'{name} ({skipped_total} image(s) manquante(s))')
                # Un fichier remplacé par une version incomplète ne doit plus être considéré comme complet.
                previous = books.get(name)
                if previous and produced:
                    remaining = [fmt for fmt in previous.get('formats', []) if fmt not in produced]
                    if remaining:
                        previous['formats'] = remaining
                    else:
                        books.pop(name, None)
                        entry.setdefault('removed_books', []).append(name)
            elif produced:
                books[name] = {
                    'chapters': list(map(str, group)),
                    'formats': _merge_formats(books.get(name, {}), produced, opts, destination),
                    'lecture': str(opts.lecture),
                    'destination': str(destination),
                }
            save_library(library)
        except DOWNLOAD_ERRORS as exc:
            print(f'  Erreur {name} : {exc}', file=sys.stderr, flush=True)
            failures.append(f'{name} : {exc}')
            if caused_by(exc, AccessDenied):  # le site refuse : inutile d'essayer les suivants
                break
    _print_summary(
        (
            ('Livres créés', created),
            ('Livres incomplets', incomplete),
            ('Livres existants conservés', kept),
            ('En erreur', failures),
        ),
        destination,
    )
    return 1 if failures or incomplete else 0
