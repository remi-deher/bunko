"""`python -m rayon` : lance le serveur local."""

import argparse

import uvicorn


def main():
    parser = argparse.ArgumentParser(prog='rayon', description='Bibliothèque locale de mangas.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run('rayon.api.app:app', host=args.host, port=args.port)


if __name__ == '__main__':
    main()
