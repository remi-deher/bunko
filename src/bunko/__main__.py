"""`python -m bunko` : lance le serveur local, ou `bunko import-legacy FICHIER` pour reprendre un ancien suivi."""

import argparse
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(prog='bunko', description='Bibliothèque locale de mangas.')
    parser.add_argument('--host', default=os.environ.get('BUNKO_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('BUNKO_PORT', '8000')))
    sub = parser.add_subparsers(dest='command')
    legacy = sub.add_parser('import-legacy', help="importe le suivi JSON d'anciens scripts (sans rien écraser)")
    legacy.add_argument('fichier', type=Path, help='fichier JSON de suivi à importer')
    args = parser.parse_args()
    if args.command == 'import-legacy':
        from bunko.errors import AppError
        from bunko.services.legacy import import_legacy_file

        try:
            series, chapters = import_legacy_file(args.fichier)
        except AppError as exc:
            print(exc.detail, file=sys.stderr)
            return 1
        print(f'{series} série(s) ajoutée(s) ; {chapters} chapitre(s) suivi(s) au total.')
        return 0
    import uvicorn

    uvicorn.run('bunko.api.app:app', host=args.host, port=args.port)
    return 0


if __name__ == '__main__':
    sys.exit(main())
