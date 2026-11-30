"""Livres, couvertures et visionneuse."""
import re
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from rayon.config import COVERS
from rayon.errors import AppError
from rayon.services import library, reader

router = APIRouter(prefix='/api')

MIME = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp', '.gif': 'image/gif',
        '.avif': 'image/avif'}


@router.get('/books')
def books(url: str):
    return library.list_books(url)


@router.get('/books/download')
def book_download(url: str, name: str, inline: bool = False):
    if Path(name).name != name or Path(name).suffix.lower() not in ('.cbz', '.pdf'):
        raise AppError(400, 'Nom de fichier invalide.')
    p = library.book_dir(url) / name
    if p.is_symlink() or not p.is_file():
        raise AppError(404, 'Livre introuvable.')
    if inline and p.suffix.lower() == '.pdf':
        return FileResponse(p, media_type='application/pdf', content_disposition_type='inline', filename=name)
    return FileResponse(p, filename=name)


@router.get('/covers/{name}')
def cover_file(name: str):
    if not re.fullmatch(r'[0-9a-f]{16}\.(?:jpg|png|webp|gif|avif)', name):
        raise AppError(404, 'Couverture introuvable.')
    p = COVERS / name
    if p.is_symlink() or not p.is_file():
        raise AppError(404, 'Couverture introuvable.')
    return FileResponse(p, media_type=MIME['.' + name.rsplit('.', 1)[1]],
                        headers={'Cache-Control': 'private, max-age=86400'})


@router.get('/reader/info')
def reader_info(url: str, kind: str, name: str):
    return reader.reader_info(url, kind, name)


@router.get('/reader/page')
def reader_page(url: str, kind: str, name: str, i: int):
    u, kind, name = reader.reader_target(url, kind, name)
    if i < 0:
        raise AppError(404, 'Page introuvable.')
    headers = {'Cache-Control': 'private, max-age=600'}
    if kind == 'book':
        data, ext = reader.book_page(u, name, i)
        return Response(data, media_type=MIME.get(ext, 'application/octet-stream'), headers=headers)
    if kind == 'images':
        path = reader.image_page(u, name, i)
        return FileResponse(path, media_type=MIME[path.suffix.lower()], headers=headers)
    data, ext = reader.preview_page(u, name, i)
    return Response(data, media_type=MIME[ext], headers=headers)
