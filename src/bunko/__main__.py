"""`python -m bunko` : lance le serveur local."""

import argparse
import os

import uvicorn


def main():
    parser = argparse.ArgumentParser(prog='bunko', description='Bibliothèque locale de mangas.')
    parser.add_argument('--host', default=os.environ.get('BUNKO_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('BUNKO_PORT', '8000')))
    args = parser.parse_args()
    uvicorn.run('bunko.api.app:app', host=args.host, port=args.port)


if __name__ == '__main__':
    main()
