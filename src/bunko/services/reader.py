"""Visionneuse : pages de livres CBZ, images enregistrées et aperçus de chapitres non téléchargés."""

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from bunko import db, http, sources
from bunko.cache import TTLCache
from bunko.contracts import NUM_RE, ReadKind
from bunko.db import connect
from bunko.download.images import IMG_EXT, image_extension
from bunko.download.selection import chapter_label
from bunko.errors import (
    CorruptedDataError,
    InvalidInputError,
    NotFoundError,
    ResourceTooLargeError,
    SourceUnavailableError,
    UnsupportedCapabilityError,
)
from bunko.services.libraries import root_for_series
from bunko.services.library import book_dir, canon, source_of

PREVIEW: TTLCache[tuple[str, str], list[str]] = TTLCache(ttl=900, maxsize=20)


def images_dir(url: str) -> Path:
    _, slug = sources.series_url_and_slug(url)
    return sources.for_slug(slug).images_dir(slug, root_for_series(url))


def natural(name: str) -> list[int | str]:
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', name)]


@lru_cache(maxsize=64)
def _cbz_info_cached(path_str: str, mtime_ns: int, size: int) -> tuple[tuple[str, ...], bool, tuple[dict[str, Any], ...]]:
    with zipfile.ZipFile(path_str) as z:
        names = tuple(
            sorted(
                (i.filename for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT),
                key=natural,
            )
        )
        rtl = False
        marks: tuple[dict[str, Any], ...] = ()
        if 'ComicInfo.xml' in z.namelist() and z.getinfo('ComicInfo.xml').file_size < 1_000_000:
            try:
                root = ET.fromstring(z.read('ComicInfo.xml'))
                rtl = (root.findtext('Manga') or '') == 'YesAndRightToLeft'
                marks = tuple(
                    {'page': int(x.get('Image')), 'title': x.get('Bookmark')}
                    for x in root.iter('Page')
                    if x.get('Bookmark') and (x.get('Image') or '').isdigit()
                )
            except ET.ParseError:
                pass
    return names, rtl, marks


def cbz_info(path: Path) -> tuple[list[str], bool, list[dict[str, Any]]]:
    """Pages (triées), sens de lecture droite-à-gauche et signets d'un CBZ (mis en cache selon mtime/taille)."""
    st = Path(path).stat()
    names, rtl, marks = _cbz_info_cached(str(path), st.st_mtime_ns, st.st_size)
    return list(names), rtl, [dict(m) for m in marks]


def preview_pages(url: str, chapter: str) -> tuple[str, list[str]]:
    """Adresses d'images d'un chapitre non téléchargé (Mangas Origines seulement)."""
    src = source_of(url)
    if not src.can_preview:
        raise UnsupportedCapabilityError(
            f"L'aperçu n'est pas disponible pour {src.name} : ouvrez le chapitre sur le site source."
        )
    with connect() as c:
        row = db.get_series(c, url)
    page = (json.loads(row['chapter_urls'] or '{}') if row else {}).get(chapter)
    if not page:
        raise NotFoundError('Adresse du chapitre inconnue : actualisez la liste des chapitres.')
    cached = PREVIEW.get((url, chapter))
    if cached is not None:
        return page, cached
    try:
        images = src.preview_images(page)
    except RuntimeError as e:
        raise SourceUnavailableError(str(e))
    if not images:
        raise SourceUnavailableError('Aucune image trouvée sur la page du chapitre.')
    PREVIEW.set((url, chapter), images)
    return page, images


def reader_target(url: str, kind: str, name: str) -> tuple[str, ReadKind, str]:
    """Valide et normalise (url, type, nom) ; InvalidInputError si invalide."""
    u = canon(url)
    if kind == ReadKind.BOOK:
        if not re.fullmatch(r'[\w.-]{1,200}', name):
            raise InvalidInputError('Nom invalide.')
        return u, ReadKind.BOOK, name
    if kind in (ReadKind.IMAGES, ReadKind.PREVIEW) and re.fullmatch(NUM_RE, name):
        return u, ReadKind(kind), name
    raise InvalidInputError('Paramètres invalides.')


def _is_image(p: Path) -> bool:
    return p.suffix.lower() in IMG_EXT and p.is_file() and not p.is_symlink()


def reader_info(url: str, kind: str, name: str) -> dict[str, Any]:
    u, parsed_kind, name = reader_target(url, kind, name)
    out: dict[str, Any] = {
        'kind': parsed_kind,
        'name': name,
        'pages': 0,
        'rtl': False,
        'bookmarks': [],
        'pdf': None,
        'partial': False,
        'source_url': None,
    }
    if parsed_kind == ReadKind.BOOK:
        d = book_dir(u)
        cbz, pdf = d / f'{name}.cbz', d / f'{name}.pdf'
        if pdf.is_file() and not pdf.is_symlink():
            out['pdf'] = '/api/books/download?' + urlencode({'url': u, 'name': pdf.name, 'inline': 'true'})
        if cbz.is_file() and not cbz.is_symlink():
            try:
                names, out['rtl'], out['bookmarks'] = cbz_info(cbz)
                out['pages'] = len(names)
            except (zipfile.BadZipFile, OSError):
                raise CorruptedDataError('Ce fichier CBZ est illisible.')
        elif not out['pdf']:
            raise NotFoundError('Livre introuvable.')
    elif parsed_kind == ReadKind.IMAGES:
        d = images_dir(u) / chapter_label(Decimal(name))
        if not d.is_dir():
            raise NotFoundError('Images du chapitre introuvables.')
        out['pages'] = len([p for p in d.iterdir() if _is_image(p)])
        out['partial'] = True
    else:
        page, imgs = preview_pages(u, name)
        out['pages'] = len(imgs)
        out['source_url'] = page
    if parsed_kind != ReadKind.PREVIEW:
        with connect() as c:
            row = db.get_series(c, u)
        if row and parsed_kind == ReadKind.IMAGES:
            out['source_url'] = json.loads(row['chapter_urls'] or '{}').get(name)
    return out


def book_page(url: str, name: str, i: int) -> tuple[bytes, str]:
    """Page `i` d'un CBZ : (octets, extension du fichier image)."""
    if i < 0:
        raise NotFoundError('Page introuvable.')
    p = book_dir(url) / f'{name}.cbz'
    if p.is_symlink() or not p.is_file():
        raise NotFoundError('Livre introuvable.')
    try:
        names, _, _ = cbz_info(p)
        if i >= len(names):
            raise NotFoundError('Page introuvable.')
        with zipfile.ZipFile(p) as z:
            if z.getinfo(names[i]).file_size > 60_000_000:
                raise ResourceTooLargeError('Image trop volumineuse.')
            data = z.read(names[i])
    except (zipfile.BadZipFile, OSError, KeyError):
        raise CorruptedDataError('Ce fichier CBZ est illisible.')
    return data, Path(names[i]).suffix.lower()


def image_page(url: str, name: str, i: int) -> Path:
    """Chemin de la page `i` d'un chapitre dont les images sont enregistrées."""
    if i < 0:
        raise NotFoundError('Page introuvable.')
    d = images_dir(url) / chapter_label(Decimal(name))
    files = sorted((x for x in d.iterdir() if _is_image(x)), key=lambda x: natural(x.name)) if d.is_dir() else []
    if i >= len(files):
        raise NotFoundError('Page introuvable.')
    return files[i]


def preview_page(url: str, name: str, i: int) -> tuple[bytes, str]:
    """Page `i` d'un aperçu, téléchargée depuis la source : (octets, extension)."""
    if i < 0:
        raise NotFoundError('Page introuvable.')
    page, imgs = preview_pages(url, name)
    if i >= len(imgs):
        raise NotFoundError('Page introuvable.')
    try:
        data, _ = http.fetch(imgs[i], referer=page)
    except RuntimeError as e:
        raise SourceUnavailableError(str(e))
    ext = image_extension(data)
    if not ext:
        raise SourceUnavailableError("La source n'a pas renvoyé une image.")
    return data, ext
