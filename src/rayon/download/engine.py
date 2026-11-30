"""Orchestration d'un téléchargement : chapitres (un livre par chapitre) ou livres regroupés, et suivi des livres créés."""

import sys

from PIL import Image

from rayon.download.books import make_cbz, make_pdf
from rayon.download.chapters import download_chapter
from rayon.download.images import atomic_target
from rayon.download.progress import noop
from rayon.download.selection import chapter_label, grouped_name
from rayon.download.tracking import save_library


def run_per_chapter(args, chapters, found, source, destination, slug, series_url, library, progress=noop):
    failures, successes, incomplete, preserved = [], [], [], []
    entry = library.setdefault(slug, {'url': series_url, 'completed': {}})
    entry.update(
        {
            'url': series_url,
            'lecture': args.lecture,
            'format': args.format,
            'source': str(source),
            'destination': str(destination),
        }
    )
    entry.setdefault('completed', {})
    for chapter in chapters:
        label = chapter_label(chapter)
        try:
            images, skipped = download_chapter(label, found[chapter], source, args.pause, args.ignore_error, progress)
            kept = False
            produced = []
            for fmt, writer in (('cbz', make_cbz), ('pdf', make_pdf)):
                if args.format not in (fmt, 'les-deux'):
                    continue
                target = destination / f'{label}.{fmt}'
                if target.exists() and not args.remplacer:
                    print(f'  {target.name} : existe déjà, conservé (utilisez --remplacer pour le recréer)', flush=True)
                    kept = True
                    continue
                print(f'  {target.name} : création ({len(images)} images)...', flush=True)
                atomic_target(target, lambda temp: writer(temp, images, args.lecture))
                print(f'  {target.name} : créé.', flush=True)
                produced.append(fmt)
            if skipped:
                incomplete.append(str(chapter))
            else:
                (preserved if kept else successes).append(str(chapter))
                previous = entry['completed'].get(str(chapter), {})
                if previous.get('lecture') == args.lecture and previous.get('destination') == str(destination):
                    produced = sorted(set(produced) | set(previous.get('formats', [])))
                if produced:
                    entry['completed'][str(chapter)] = {
                        'formats': produced,
                        'lecture': args.lecture,
                        'destination': str(destination),
                    }
            save_library(library)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            print(f'  Erreur {label} : {exc}', file=sys.stderr, flush=True)
            failures.append(str(chapter))
            if 'HTTP 403' in str(exc):
                break
    print('\nBilan :')
    for title, values in (
        ('Créés', successes),
        ('Incomplets', incomplete),
        ('Livres existants conservés', preserved),
        ('En erreur', failures),
    ):
        print(f'  {title} : ' + (', '.join(values) if values else 'aucun'))
    attempted = len(successes) + len(incomplete) + len(preserved) + len(failures)
    if attempted < len(chapters):
        print(f'  Non traités : {len(chapters) - attempted}')
    print(f'  Livres : {destination}')
    return 1 if failures or incomplete else 0


def run_grouped(args, chapters, found, source, destination, slug, series_url, library, progress=noop):
    size = args.taille_lot if args.regroupement == 'lots' else len(chapters)
    groups = [chapters[i : i + size] for i in range(0, len(chapters), size)]
    entry = library.setdefault(slug, {'url': series_url, 'completed': {}})
    entry.update(
        {
            'url': series_url,
            'lecture': args.lecture,
            'format': args.format,
            'source': str(source),
            'destination': str(destination),
        }
    )
    entry.setdefault('completed', {})
    books = entry.setdefault('books', {})
    created, incomplete, kept, failures = [], [], [], []
    for group in groups:
        name = grouped_name(group)
        print(f'\nLivre {name} : chapitres ' + ', '.join(map(str, group)), flush=True)
        images, bookmarks = [], []
        skipped_total = 0
        try:
            for chapter in group:
                chapter_images, skipped = download_chapter(
                    chapter_label(chapter), found[chapter], source, args.pause, args.ignore_error, progress
                )
                bookmarks.append((len(images), f'Chapitre {chapter}'))
                images.extend(chapter_images)
                skipped_total += skipped
            produced = []
            for fmt, writer in (('cbz', make_cbz), ('pdf', make_pdf)):
                if args.format not in (fmt, 'les-deux'):
                    continue
                target = destination / f'{name}.{fmt}'
                if target.exists() and not args.remplacer:
                    print(f'  {target.name} : existe déjà, conservé', flush=True)
                    kept.append(target.name)
                    continue
                print(f'  {target.name} : création ({len(images)} pages)...', flush=True)
                atomic_target(target, lambda temp: writer(temp, images, args.lecture, bookmarks))
                produced.append(fmt)
                created.append(target.name)
            if skipped_total:
                incomplete.append(f'{name} ({skipped_total} image(s) manquante(s))')
                # Un fichier remplacé par une version incomplète ne doit plus
                # être considéré comme complet dans la bibliothèque.
                previous = books.get(name)
                if previous and produced:
                    remaining = [fmt for fmt in previous.get('formats', []) if fmt not in produced]
                    if remaining:
                        previous['formats'] = remaining
                    else:
                        books.pop(name, None)
            elif produced:
                previous = books.get(name, {})
                if previous.get('lecture') == args.lecture and previous.get('destination') == str(destination):
                    produced = sorted(set(produced) | set(previous.get('formats', [])))
                books[name] = {
                    'chapters': list(map(str, group)),
                    'formats': produced,
                    'lecture': args.lecture,
                    'destination': str(destination),
                }
            save_library(library)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            print(f'  Erreur {name} : {exc}', file=sys.stderr, flush=True)
            failures.append(f'{name} : {exc}')
            if 'HTTP 403' in str(exc):
                break
    print('\nBilan :')
    for title, values in (
        ('Livres créés', created),
        ('Livres incomplets', incomplete),
        ('Livres existants conservés', kept),
        ('En erreur', failures),
    ):
        print(f'  {title} : ' + (', '.join(values) if values else 'aucun'))
    print(f'  Livres : {destination}')
    return 1 if failures or incomplete else 0
