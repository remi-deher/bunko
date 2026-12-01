"""Livres, couvertures et visionneuse."""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response

from bunko.contracts import BookOut, ReaderInfoOut, ReadKind
from bunko.services import covers, library, reader

router = APIRouter(prefix='/api', tags=['reader'])

MIME = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
    '.avif': 'image/avif',
}


@router.get('/books', response_model=list[BookOut])
def books(url: str):
    return library.list_books(library.canon(url))


@router.get('/books/download')
def book_download(url: str, name: str, inline: bool = False):
    p = library.resolve_book_file(url, name)
    if inline and p.suffix.lower() == '.pdf':
        return FileResponse(p, media_type='application/pdf', content_disposition_type='inline', filename=name)
    return FileResponse(p, filename=name)


@router.get('/covers/{name}')
def cover_file(name: str):
    p = covers.resolve_cover_file(name)
    return FileResponse(p, media_type=MIME[p.suffix.lower()], headers={'Cache-Control': 'private, max-age=86400'})


@router.get('/cover/{key}')
def remote_cover(key: str):
    """Couverture d'un site de lecture, récupérée et mise en cache par le serveur (les sites refusent souvent qu'une page
    d'une autre origine, sans Referer, charge leurs images). La clé vient de `covers.proxy_url` : le serveur ne télécharge
    que des couvertures qu'une source lui a elle-même fournies, jamais une adresse choisie par la requête."""
    return FileResponse(covers.remote_cover(key), media_type='image/webp', headers={'Cache-Control': 'private, max-age=86400'})


@router.get('/reader/info', response_model=ReaderInfoOut)
def reader_info(url: str, kind: str, name: str):
    return reader.reader_info(url, kind, name)


def _etag_matches(header: str | None, etag: str) -> bool:
    if not header:
        return False
    tokens = [t.strip() for t in header.split(',')]
    return '*' in tokens or etag in tokens


@router.get('/reader/page')
def reader_page(url: str, kind: str, name: str, i: int, request: Request):
    u, parsed_kind, name = reader.reader_target(url, kind, name)
    if parsed_kind == ReadKind.BOOK:
        path, mtime_ns, size, entry_name, etag = reader.book_page_meta(u, name, i)
        headers = {'Cache-Control': 'private, max-age=86400', 'ETag': etag}
        if _etag_matches(request.headers.get('if-none-match'), etag):
            return Response(status_code=304, headers=headers)
        data, ext = reader.read_book_page_bytes(path, mtime_ns, size, entry_name)
        return Response(data, media_type=MIME.get(ext, 'application/octet-stream'), headers=headers)
    if parsed_kind == ReadKind.IMAGES:
        path = reader.image_page(u, name, i)
        st = path.stat()
        etag = f'W/"i-{st.st_mtime_ns:x}-{st.st_size:x}"'
        headers = {'Cache-Control': 'private, max-age=86400', 'ETag': etag}
        if _etag_matches(request.headers.get('if-none-match'), etag):
            return Response(status_code=304, headers=headers)
        return FileResponse(path, media_type=MIME[path.suffix.lower()], headers=headers)
    data, ext = reader.preview_page(u, name, i)
    return Response(data, media_type=MIME[ext], headers={'Cache-Control': 'private, max-age=600'})
