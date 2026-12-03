"""Visionneuse : pages de livres CBZ, images enregistrées et aperçus de chapitres non téléchargés."""

import hashlib
import logging
import re
import shutil
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict
from contextlib import contextmanager
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from bunko import db
from bunko.browser import pool
from bunko.cache import TTLCache
from bunko.config import DATA
from bunko.contracts import NUM_RE, ReadKind
from bunko.db import connect
from bunko.download.selection import chapter_label
from bunko.errors import (
    CorruptedDataError,
    InvalidInputError,
    NotFoundError,
    ResourceTooLargeError,
    SourceUnavailableError,
    UnsupportedCapabilityError,
)
from bunko.image_fetch import fetch_image
from bunko.media import IMG_EXT, image_extension
from bunko.services import library as library_service
from bunko.services import settings
from bunko.services.libraries import series_paths
from bunko.services.library import book_formats, canon, source_of
from bunko.sources.contracts import CapturePreviewSource

logger = logging.getLogger(__name__)

PREVIEW: TTLCache[tuple[str, str], tuple[str, list[str]]] = TTLCache(ttl=900, maxsize=20)
# Aperçus par capture (sources à navigateur) : planches enregistrées temporairement, une seule capture à la fois.
PREVIEW_DIR = DATA / 'preview-cache'
PREVIEW_KEEP = 8  # dossiers conservés
PREVIEW_MAX_AGE = 2 * 3600
PREVIEW_CAPTURE_TIMEOUT = 240
_CAPTURE_LOCK = threading.Lock()
_ZIP_POOL: OrderedDict[tuple[str, int, int], tuple[zipfile.ZipFile, threading.Lock]] = OrderedDict()
_ZIP_POOL_LOCK = threading.Lock()
_ZIP_POOL_MAX = 8


def close_zip_pool() -> None:
    """Ferme tous les descripteurs CBZ gardés en cache."""
    with _ZIP_POOL_LOCK:
        items = list(_ZIP_POOL.values())
        _ZIP_POOL.clear()
    for zf, lock in items:
        with lock:
            zf.close()


@contextmanager
def _open_cbz(path: Path, mtime_ns: int, size: int):
    path_str = str(path)
    key = (path_str, mtime_ns, size)
    evicted: list[tuple[zipfile.ZipFile, threading.Lock]] = []
    with _ZIP_POOL_LOCK:
        if key in _ZIP_POOL:
            _ZIP_POOL.move_to_end(key)
            zf, lock = _ZIP_POOL[key]
        else:
            for stale in [k for k in _ZIP_POOL if k[0] == path_str]:
                evicted.append(_ZIP_POOL.pop(stale))
            zf = zipfile.ZipFile(path)
            lock = threading.Lock()
            _ZIP_POOL[key] = (zf, lock)
            while len(_ZIP_POOL) > _ZIP_POOL_MAX:
                _, old = _ZIP_POOL.popitem(last=False)
                evicted.append(old)
    for old_zf, old_lock in evicted:
        with old_lock:
            old_zf.close()
    with lock:
        yield zf


def images_dir(url: str) -> Path:
    return series_paths(url).images


def natural(name: str) -> list[int | str]:
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', name)]


@lru_cache(maxsize=64)
def _cbz_info_cached(path_str: str, mtime_ns: int, size: int) -> tuple[tuple[str, ...], bool, tuple[dict[str, Any], ...]]:
    with _open_cbz(Path(path_str), mtime_ns, size) as z:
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
                    if x.get('Bookmark') and (x.get('Image') or '').isdecimal() and int(x.get('Image')) < len(names)
                )
            except ET.ParseError:
                pass
    return names, rtl, marks


def cbz_info(path: Path) -> tuple[list[str], bool, list[dict[str, Any]]]:
    """Pages (triées), sens de lecture droite-à-gauche et signets d'un CBZ (mis en cache selon mtime/taille)."""
    st = Path(path).stat()
    names, rtl, marks = _cbz_info_cached(str(path), st.st_mtime_ns, st.st_size)
    return list(names), rtl, [dict(m) for m in marks]


def _prune_preview_cache(keep: Path) -> None:
    """Supprime les anciens aperçus capturés (trop vieux, ou au-delà des plus récents)."""
    try:
        dirs = sorted(
            (d for d in PREVIEW_DIR.iterdir() if d.is_dir() and d != keep), key=lambda d: d.stat().st_mtime, reverse=True
        )
    except OSError:
        return
    now = time.time()
    for i, d in enumerate(dirs):
        if i >= PREVIEW_KEEP - 1 or now - d.stat().st_mtime > PREVIEW_MAX_AGE:
            shutil.rmtree(d, ignore_errors=True)


def _captured_files(folder: Path) -> list[str]:
    return (
        [str(p) for p in sorted((x for x in folder.iterdir() if _is_image(x)), key=lambda x: natural(x.name))]
        if folder.is_dir()
        else []
    )


def _collect_text(stats: dict | None) -> str:
    if not stats:
        return 'sans chiffres'
    return f'{stats.get("seconds")} s, {stats.get("steps")} pas, fenêtre {stats.get("height")} px'


def _capture_preview(src, url: str, chapter: str, page: str) -> list[str]:
    """Planches d'un chapitre lues par le navigateur de la source (EpsilonSoft), gardées en cache temporaire."""
    folder = PREVIEW_DIR / hashlib.sha1(f'{url}|{chapter}'.encode()).hexdigest()[:20]
    asked = time.monotonic()
    with _CAPTURE_LOCK:
        waited = time.monotonic() - asked  # une capture (ou un préchargement) passait avant
        files = _captured_files(folder)
        if files:
            folder.touch()
            return files
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        _prune_preview_cache(folder)
        shutil.rmtree(folder, ignore_errors=True)
        try:
            height = int(settings.load_all()['preview_height'])
            stats = pool.capture(src.id, page, folder, timeout=PREVIEW_CAPTURE_TIMEOUT, height=height)
        except RuntimeError as e:
            shutil.rmtree(folder, ignore_errors=True)
            raise SourceUnavailableError(str(e))
        files = _captured_files(folder)
        if not files:
            shutil.rmtree(folder, ignore_errors=True)
        logger.info(
            'Aperçu %s, chapitre %s : %d planches en %.1f s (attente %.1f s ; collecte %s)',
            src.name,
            chapter,
            len(files),
            time.monotonic() - asked,
            waited,
            _collect_text(stats),
        )
    if not files:
        raise SourceUnavailableError('Aucune image trouvée sur la page du chapitre.')
    return files


def preview_pages(url: str, chapter: str) -> tuple[str, list[str]]:
    """Images d'un chapitre non téléchargé : adresses (Mangas Origines) ou fichiers capturés (EpsilonSoft)."""
    src = source_of(url)
    if not src.can_preview:
        raise UnsupportedCapabilityError(
            f"L'aperçu n'est pas disponible pour {src.name} : ouvrez le chapitre sur le site source."
        )
    cached = PREVIEW.get((url, chapter))
    if cached is not None:
        return cached
    with connect() as c:
        row = db.get_series(c, url)
    page = (row['chapter_urls'] if row else {}).get(chapter)
    if not page:
        raise NotFoundError('Adresse du chapitre inconnue : actualisez la liste des chapitres.')
    if isinstance(src, CapturePreviewSource):
        images = _capture_preview(src, url, chapter, page)
    else:
        try:
            images = src.chapter_images(page)
        except RuntimeError as e:
            raise SourceUnavailableError(str(e))
    if not images:
        raise SourceUnavailableError('Aucune image trouvée sur la page du chapitre.')
    PREVIEW.set((url, chapter), (page, images))
    return page, images


def reader_target(url: str, kind: str, name: str) -> tuple[str, ReadKind, str]:
    """Valide et normalise (url, type, nom) ; InvalidInputError si invalide."""
    u = canon(url)
    if kind == ReadKind.BOOK:
        if not name or name in ('.', '..') or Path(name).name != name or '\0' in name:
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
        formats = book_formats(u, name)
        cbz, pdf = formats.get('cbz'), formats.get('pdf')
        if pdf:
            out['pdf'] = '/api/books/download?' + urlencode({'url': u, 'name': pdf.name, 'inline': 'true'})
        if cbz:
            try:
                names, out['rtl'], out['bookmarks'] = cbz_info(cbz)
                out['pages'] = len(names)
            except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                if not pdf:
                    raise CorruptedDataError('Ce fichier CBZ est illisible.') from exc
                logger.warning('CBZ illisible, utilisation du PDF : %s', cbz)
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
            out['source_url'] = row['chapter_urls'].get(name)
    return out


def _page(items: list, i: int):
    """Élément `i` d'une liste de pages ; NotFoundError hors bornes."""
    if not 0 <= i < len(items):
        raise NotFoundError('Page introuvable.')
    return items[i]


def book_page_meta(url: str, name: str, i: int) -> tuple[Path, int, int, str, str]:
    """Valide l'accès à la page `i` d'un CBZ et renvoie `(chemin, mtime_ns, size, nom_interne, etag)` sans lire l'image."""
    p = book_formats(url, name).get('cbz')
    if not p:
        raise NotFoundError('Livre introuvable.')
    try:
        st = p.stat()
        names, _, _ = _cbz_info_cached(str(p), st.st_mtime_ns, st.st_size)
    except (zipfile.BadZipFile, OSError):
        raise CorruptedDataError('Ce fichier CBZ est illisible.')
    entry = _page(list(names), i)
    etag = f'W/"b-{st.st_mtime_ns:x}-{st.st_size:x}-{i}"'
    return p, st.st_mtime_ns, st.st_size, entry, etag


def read_book_page_bytes(path: Path, mtime_ns: int, size: int, entry_name: str) -> tuple[bytes, str]:
    try:
        with _open_cbz(path, mtime_ns, size) as z:
            if z.getinfo(entry_name).file_size > 60_000_000:
                raise ResourceTooLargeError('Image trop volumineuse.')
            data = z.read(entry_name)
    except (zipfile.BadZipFile, OSError, KeyError):
        raise CorruptedDataError('Ce fichier CBZ est illisible.')
    return data, Path(entry_name).suffix.lower()


@lru_cache(maxsize=64)
def _sorted_images(folder: str, mtime_ns: int) -> tuple[Path, ...]:
    """Images d'un dossier en ordre naturel. `mtime_ns` ne sert que de clé : il change quand le contenu change."""
    return tuple(sorted((x for x in Path(folder).iterdir() if _is_image(x)), key=lambda x: natural(x.name)))


def image_page(url: str, name: str, i: int) -> Path:
    """Chemin de la page `i` d'un chapitre dont les images sont enregistrées. La liste triée est mise en cache
    tant que le dossier n'est pas modifié : le lecteur demande les pages l'une après l'autre."""
    d = images_dir(url) / chapter_label(Decimal(name))
    try:
        files = list(_sorted_images(str(d), d.stat().st_mtime_ns))
    except OSError:
        files = []
    return _page(files, i)


def preview_page(url: str, name: str, i: int) -> tuple[bytes, str]:
    """Page `i` d'un aperçu, téléchargée depuis la source : (octets, extension)."""
    if i < 0:  # avant de lancer une capture ou d'interroger la source
        raise NotFoundError('Page introuvable.')
    page, imgs = preview_pages(url, name)
    image = _page(imgs, i)
    if isinstance(source_of(url), CapturePreviewSource):  # fichier capturé, pas une adresse
        try:
            data = Path(image).read_bytes()
        except OSError:
            raise NotFoundError('Aperçu expiré : rouvrez le chapitre.')
    else:
        try:
            data = fetch_image(image, page)
        except RuntimeError as e:
            raise SourceUnavailableError(str(e))
    ext = image_extension(data)
    if not ext:
        raise SourceUnavailableError("La source n'a pas renvoyé une image.")
    return data, ext


def _release_files(_url: str, delete_files: bool) -> None:
    """Ferme les CBZ ouverts avant la suppression des fichiers d'une série."""
    if delete_files:
        close_zip_pool()


library_service.series_removing.append(_release_files)
