"""Téléchargement des images d'un chapitre (découplé de `bunko.sources.base` via les protocoles de capacités)."""

import time
from pathlib import Path

from bunko import http, sources
from bunko.download.pages import save_pages
from bunko.download.progress import noop
from bunko.download.selection import label_number
from bunko.image_fetch import fetch_image
from bunko.sources.contracts import CustomChapterDownloader, HttpImageSource, ProgressCallback


def download_chapter(
    label: str,
    page: str,
    source: Path,
    pause: float,
    ignore_error: bool = False,
    progress: ProgressCallback = noop,
) -> tuple[list[Path], int]:
    """Télécharge un chapitre avec la source qui possède cette adresse ; renvoie (images, nombre ignoré)."""
    print(f'{label} : lecture de {page}', flush=True)
    progress(event='chapter', chapter=label_number(label))
    owner = sources.for_url(page)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {page}')
    if isinstance(owner, CustomChapterDownloader):
        return owner.download_chapter(label, page, source, pause, ignore_error, progress)
    if isinstance(owner, HttpImageSource):
        return download_http_chapter(owner, label, page, source, pause, ignore_error, progress)
    raise NotImplementedError(f'la source {owner.id} ne prend pas en charge le téléchargement de chapitres')


def download_http_chapter(
    owner: HttpImageSource,
    label: str,
    page: str,
    source: Path,
    pause: float,
    ignore_error: bool = False,
    progress: ProgressCallback | None = noop,
) -> tuple[list[Path], int]:
    """Téléchargement générique des sources HTTP : la source fournit les adresses d'images de la page."""
    content, content_type = http.fetch(page)
    time.sleep(pause)
    if content_type not in ('text/html', 'application/xhtml+xml'):
        raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
    image_urls = owner.chapter_image_urls(page, content)
    if not image_urls:
        raise RuntimeError('aucune image trouvée : structure du site différente ou accès bloqué')
    return download_image_urls(source / label, image_urls, page, pause, ignore_error, progress)


def download_image_urls(folder, urls, referer, pause=0, ignore_error=False, progress=None):
    """Télécharge une liste ordonnée issue du HTML, de données structurées ou d’un lecteur DOM."""

    def read_image(url):
        data = fetch_image(url, referer)
        time.sleep(pause)
        return data

    return save_pages(folder, urls, read_image, ignore_error=ignore_error, progress=progress)
