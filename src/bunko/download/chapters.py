"""Téléchargement des images d'un chapitre (découplé de `bunko.sources.base` via les protocoles de capacités)."""

from pathlib import Path

from bunko import http, sources
from bunko.download.pages import save_pages
from bunko.download.progress import noop
from bunko.download.selection import label_number
from bunko.image_fetch import fetch_image
from bunko.sources.contracts import BrowserImageSource, ChapterImagesSource, CustomChapterDownloader, ProgressCallback

IMAGE_WORKERS = 4  # fils par chapitre : assez pour masquer la latence, trop peu pour fâcher un site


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
    if isinstance(owner, ChapterImagesSource):
        return download_listed_chapter(owner, label, page, source, pause, ignore_error, progress)
    raise NotImplementedError(f'la source {owner.id} ne prend pas en charge le téléchargement de chapitres')


def download_listed_chapter(
    owner: ChapterImagesSource,
    label: str,
    page: str,
    source: Path,
    pause: float,
    ignore_error: bool = False,
    progress: ProgressCallback | None = noop,
) -> tuple[list[Path], int]:
    """Téléchargement générique : la source donne les adresses des planches (`ChapterImagesSource`), récupérées ici."""
    image_urls = owner.chapter_images(page, pause)
    if not image_urls:
        raise RuntimeError('aucune image trouvée : structure du site différente ou accès bloqué')
    return download_image_urls(source / label, image_urls, page, pause, ignore_error, progress)


def download_image_urls(folder, urls, referer, pause=0, ignore_error=False, progress=None, workers=IMAGE_WORKERS):
    """Télécharge une liste ordonnée issue du HTML, de données structurées ou d’un lecteur DOM. Les planches d'un même site
    sont lues par `workers` fils, la pause `pause` espaçant les départs par hôte (et non chaque image d'un fil)."""
    if workers > 1 and urls and isinstance(sources.for_image_url(urls[0]), BrowserImageSource):
        workers = 1  # le navigateur d'une source traite une image à la fois

    def read_image(url):
        http.pace(url, pause)
        return fetch_image(url, referer)

    return save_pages(folder, urls, read_image, ignore_error=ignore_error, progress=progress, workers=workers)
