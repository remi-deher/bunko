"""Ligne de commande : `python -m bunko.download <url de série> --selection 1-10 ...`."""

import argparse
import signal
import sys
from decimal import Decimal
from pathlib import Path

from bunko import sources
from bunko.contracts.enums import Format, Grouping, Lecture
from bunko.download.engine import run_grouped, run_per_chapter
from bunko.download.options import DEFAULT_PAUSE, DownloadOptions
from bunko.download.progress import emit_json, noop
from bunko.download.selection import explicit_selection_numbers, parse_selection
from bunko.download.tracking import load_cached_chapter_urls, load_library


def build_parser() -> argparse.ArgumentParser:
    """Arguments de `python -m bunko.download` (les options du téléchargement : voir `DownloadOptions.to_argv`)."""
    parser = argparse.ArgumentParser(description='Télécharge des séries et crée des livres par chapitre ou regroupés.')
    parser.add_argument('serie', help='URL de la série')
    parser.add_argument('--debut', type=int, help='premier chapitre inclus')
    parser.add_argument('--fin', type=int, help='dernier chapitre inclus')
    parser.add_argument('--chapitres', type=int, nargs='+', help='liste de chapitres précis, par exemple : 77 105 111')
    parser.add_argument('--selection', help='chapitres et plages, par exemple : 1-10,12,14.5')
    parser.add_argument('--dossier', type=Path, help='dossier des images (par défaut, propre à la série)')
    parser.add_argument('--destination', type=Path, help='dossier des livres (par défaut, propre à la série)')
    parser.add_argument('--nom-livres', help='préfixe des noms de livres (rangement pour Komga ou Kavita)')
    parser.add_argument('--format', choices=tuple(Format), default=Format.BOTH, help='formats à créer (défaut : les-deux)')
    parser.add_argument(
        '--regroupement',
        choices=tuple(Grouping),
        default=Grouping.CHAPTER,
        help='un fichier par chapitre, un seul livre, ou des livres par lots',
    )
    parser.add_argument('--taille-lot', type=int, help='nombre de chapitres par livre avec --regroupement lots')
    parser.add_argument(
        '--lecture',
        choices=tuple(Lecture),
        default=Lecture.WEBTOON,
        help='webtoon : défilement vertical ; manga : pages, sens droite vers gauche (défaut : webtoon)',
    )
    parser.add_argument('--pause', type=float, default=DEFAULT_PAUSE, help='secondes entre les requêtes réussies (défaut : 0,5)')
    parser.add_argument('--remplacer', action='store_true', help='recréer les livres existants')
    parser.add_argument(
        '--ignore-error',
        action='store_true',
        help='ignorer les images en erreur et créer un livre incomplet avec les pages restantes',
    )
    parser.add_argument(
        '--progress-json', action='store_true', help="écrire la progression en lignes PROGRESS:{json} (utilisé par l'application)"
    )
    parser.add_argument(
        '--rafraichir', action='store_true', help='forcer la redécouverte de la série même si les adresses sont en cache'
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        options = DownloadOptions.from_cli(args)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        series_url, slug = sources.series_url_and_slug(args.serie)
    except ValueError as exc:
        parser.error(str(exc))
    if sum((args.chapitres is not None, args.selection is not None, args.debut is not None or args.fin is not None)) > 1:
        parser.error('--chapitres, --selection et --debut/--fin sont exclusifs')
    if (
        args.debut is not None
        and args.debut < 0
        or args.fin is not None
        and args.fin < 0
        or args.debut is not None
        and args.fin is not None
        and args.fin < args.debut
        or args.chapitres
        and any(n < 0 for n in args.chapitres)
    ):
        parser.error('la plage doit être positive et ordonnée')
    owner = sources.for_slug(slug)
    source = args.dossier or owner.images_dir(slug)
    destination = args.destination or owner.books_dir(slug)
    print(f'Série : {series_url}', flush=True)
    explicit_needed: list[Decimal] | None = None
    if not args.rafraichir:
        if args.selection is not None:
            explicit_needed = explicit_selection_numbers(args.selection)
        elif args.chapitres is not None:
            explicit_needed = list(dict.fromkeys(map(Decimal, args.chapitres)))
    try:
        cached = load_cached_chapter_urls(series_url) if explicit_needed else {}
        used_cache = bool(explicit_needed and cached and all(ch in cached for ch in explicit_needed))
        found = cached if used_cache else sources.discover(series_url, options.pause)
        library = load_library(slug)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f'Erreur lors de la découverte ou de la lecture de la bibliothèque : {exc}', file=sys.stderr)
        return 1
    if used_cache:
        print(f'{len(found)} chapitre(s) connu(s) en cache.', flush=True)
    else:
        print(f'{len(found)} chapitre(s) trouvé(s) sur le site.', flush=True)
    if args.selection is not None:
        try:
            chapters = parse_selection(args.selection, found)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    elif args.chapitres is not None:
        requested = list(dict.fromkeys(map(Decimal, args.chapitres)))
        missing = [number for number in requested if number not in found]
        if missing:
            print('Chapitres demandés introuvables : ' + ', '.join(map(str, missing)), file=sys.stderr)
            return 1
        chapters = requested
    else:
        chapters = [n for n in sorted(found) if (args.debut is None or n >= args.debut) and (args.fin is None or n <= args.fin)]
    if not chapters:
        print('Aucun chapitre trouvé dans la plage demandée.', file=sys.stderr)
        return 1
    print(f'Images : {source}\nLivres : {destination}\nLecture : {options.lecture}', flush=True)
    progress = emit_json if args.progress_json else noop
    rediscover = (lambda: sources.discover(series_url, options.pause)) if used_cache else None
    if options.grouping != Grouping.CHAPTER:
        run_books, chapters = run_grouped, sorted(chapters)
    else:
        run_books = run_per_chapter
    return run_books(
        options, chapters, found, source, destination, slug, series_url, library, progress, rediscover, prefix=args.nom_livres
    )


def run():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nInterrompu ; relancez la même commande pour reprendre.', file=sys.stderr)
        sys.exit(130)
