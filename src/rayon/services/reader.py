"""Visionneuse : pages de livres CBZ, images enregistrées et aperçus de chapitres non téléchargés."""

import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

from rayon import sources
from rayon.db import connect
from rayon.download import http
from rayon.download.images import IMG_EXT, image_extension
from rayon.download.selection import chapter_label
from rayon.errors import AppError
from rayon.services.library import book_dir, canon, source_of

PREVIEW = {}


def images_dir(url):
    _, slug = sources.series_url_and_slug(url)
    return sources.for_slug(slug).images_dir(slug)


def natural(name):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', name)]


def cbz_info(path):
    """Pages (triées), sens de lecture droite-à-gauche et signets d'un CBZ."""
    with zipfile.ZipFile(path) as z:
        names = sorted(
            (i.filename for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT), key=natural
        )
        rtl = False
        marks = []
        if 'ComicInfo.xml' in z.namelist() and z.getinfo('ComicInfo.xml').file_size < 1_000_000:
            try:
                root = ET.fromstring(z.read('ComicInfo.xml'))
                rtl = (root.findtext('Manga') or '') == 'YesAndRightToLeft'
                marks = [
                    {'page': int(x.get('Image')), 'title': x.get('Bookmark')}
                    for x in root.iter('Page')
                    if x.get('Bookmark') and (x.get('Image') or '').isdigit()
                ]
            except ET.ParseError:
                pass
    return names, rtl, marks


def preview_pages(url, chapter):
    """Adresses d'images d'un chapitre non téléchargé (Mangas Origines seulement)."""
    src = source_of(url)
    if not src.can_preview:
        raise AppError(501, f"L'aperçu n'est pas disponible pour {src.name} : ouvrez le chapitre sur le site source.")
    with connect() as c:
        row = c.execute('SELECT chapter_urls FROM series WHERE url=?', (url,)).fetchone()
    page = (json.loads(row['chapter_urls'] or '{}') if row else {}).get(chapter)
    if not page:
        raise AppError(404, 'Adresse du chapitre inconnue : actualisez la liste des chapitres.')
    hit = PREVIEW.get((url, chapter))
    if hit and time.time() - hit[0] < 900:
        return page, hit[1]
    try:
        images = src.preview_images(page)
    except RuntimeError as e:
        raise AppError(502, str(e))
    if not images:
        raise AppError(502, 'Aucune image trouvée sur la page du chapitre.')
    if len(PREVIEW) > 20:
        PREVIEW.clear()
    PREVIEW[(url, chapter)] = (time.time(), images)
    return page, images


def reader_target(url, kind, name):
    """Valide et normalise (url, type, nom) ; 400 si invalide."""
    u = canon(url)
    if kind == 'book':
        if not re.fullmatch(r'[\w.-]{1,200}', name):
            raise AppError(400, 'Nom invalide.')
        return u, kind, name
    if kind in ('images', 'preview') and re.fullmatch(r'\d+(?:\.\d+)?', name):
        return u, kind, name
    raise AppError(400, 'Paramètres invalides.')


def _is_image(p):
    return p.suffix.lower() in IMG_EXT and p.is_file() and not p.is_symlink()


def reader_info(url, kind, name):
    u, kind, name = reader_target(url, kind, name)
    out = {
        'kind': kind,
        'name': name,
        'pages': 0,
        'rtl': False,
        'bookmarks': [],
        'pdf': None,
        'partial': False,
        'source_url': None,
    }
    if kind == 'book':
        d = book_dir(u)
        cbz, pdf = d / f'{name}.cbz', d / f'{name}.pdf'
        if pdf.is_file() and not pdf.is_symlink():
            out['pdf'] = '/api/books/download?' + urlencode({'url': u, 'name': pdf.name, 'inline': 'true'})
        if cbz.is_file() and not cbz.is_symlink():
            try:
                names, out['rtl'], out['bookmarks'] = cbz_info(cbz)
                out['pages'] = len(names)
            except (zipfile.BadZipFile, OSError):
                raise AppError(500, 'Ce fichier CBZ est illisible.')
        elif not out['pdf']:
            raise AppError(404, 'Livre introuvable.')
    elif kind == 'images':
        d = images_dir(u) / chapter_label(Decimal(name))
        if not d.is_dir():
            raise AppError(404, 'Images du chapitre introuvables.')
        out['pages'] = len([p for p in d.iterdir() if _is_image(p)])
        out['partial'] = True
    else:
        page, imgs = preview_pages(u, name)
        out['pages'] = len(imgs)
        out['source_url'] = page
    if kind != 'preview':
        with connect() as c:
            row = c.execute('SELECT chapter_urls FROM series WHERE url=?', (u,)).fetchone()
        if row and kind == 'images':
            out['source_url'] = json.loads(row['chapter_urls'] or '{}').get(name)
    return out


def book_page(url, name, i):
    """Page `i` d'un CBZ : (octets, extension du fichier image)."""
    p = book_dir(url) / f'{name}.cbz'
    if p.is_symlink() or not p.is_file():
        raise AppError(404, 'Livre introuvable.')
    try:
        names, _, _ = cbz_info(p)
        if i >= len(names):
            raise AppError(404, 'Page introuvable.')
        with zipfile.ZipFile(p) as z:
            if z.getinfo(names[i]).file_size > 60_000_000:
                raise AppError(413, 'Image trop volumineuse.')
            data = z.read(names[i])
    except (zipfile.BadZipFile, OSError, KeyError):
        raise AppError(500, 'Ce fichier CBZ est illisible.')
    return data, Path(names[i]).suffix.lower()


def image_page(url, name, i):
    """Chemin de la page `i` d'un chapitre dont les images sont enregistrées."""
    d = images_dir(url) / chapter_label(Decimal(name))
    files = sorted((x for x in d.iterdir() if _is_image(x)), key=lambda x: natural(x.name)) if d.is_dir() else []
    if i >= len(files):
        raise AppError(404, 'Page introuvable.')
    return files[i]


def preview_page(url, name, i):
    """Page `i` d'un aperçu, téléchargée depuis la source : (octets, extension)."""
    page, imgs = preview_pages(url, name)
    if i >= len(imgs):
        raise AppError(404, 'Page introuvable.')
    try:
        data, _ = http.fetch(imgs[i], referer=page)
    except RuntimeError as e:
        raise AppError(502, str(e))
    ext = image_extension(data)
    if not ext:
        raise AppError(502, "La source n'a pas renvoyé une image.")
    return data, ext
