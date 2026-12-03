"""Contrats et protocoles de capacités des sources (sites de lecture)."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import NotRequired, Protocol, TypedDict, runtime_checkable

ProgressCallback = Callable[..., None]
StopCallback = Callable[[], bool]  # vrai : interrompre (actualisation annulée)
DiscoveryMap = dict[Decimal, str]
VolumeMap = dict[Decimal, str]  # numéro de volume (tome) → adresse de sa page de lecture


class SearchHit(TypedDict):
    url: str
    title: str
    source: str
    cover: NotRequired[str]  # couverture de la carte de résultat, si la source la donne
    chapters: NotRequired[int]  # nombre de chapitres annoncé par la carte, si la source le donne


class SeriesMeta(TypedDict):
    cover: str | None
    title: str | None


def empty_meta() -> SeriesMeta:
    return {'cover': None, 'title': None}


@runtime_checkable
class ChapterImagesSource(Protocol):
    """Source qui donne les adresses des planches d'un chapitre (ou d'un volume), dans l'ordre de lecture. Le téléchargement
    et l'aperçu récupèrent eux-mêmes les images (`bunko.image_fetch.fetch_image`, avec le Referer `page`).

    `pause` : secondes d'attente après la ou les requêtes faites pour lire la liste (politesse envers le site). Voir
    `sources.web.HttpSource` (page HTML) et `sources.mangadex` (API JSON)."""

    def chapter_images(self, page: str, pause: float = 0) -> list[str]: ...


@runtime_checkable
class VolumeCapableSource(Protocol):
    """Source dont une série publie aussi des volumes (tomes entiers), en plus ou à la place de chapitres.

    La source n'expose que les numéros réels de ses volumes : c'est l'application (`sources.discover`) qui les range
    parmi les chapitres sous une clé qui ne peut pas heurter un numéro de chapitre. Une page de volume est une page de
    lecture comme celle d'un chapitre : elle se télécharge par le même protocole (`ChapterImagesSource`,
    `CustomChapterDownloader`). `Source.discover` d'une telle source renvoie les seuls chapitres, éventuellement aucun si
    la série n'a que des volumes ; elle ne lève une erreur que si la série n'a ni chapitre ni volume."""

    def discover_volumes(self, series_url: str, pause: float = 0, progress: ProgressCallback | None = None) -> VolumeMap: ...


@runtime_checkable
class BrowserImageSource(Protocol):
    """Source dont les images (couvertures) ne se récupèrent que par son navigateur : le site refuse le serveur
    (vérification Cloudflare) mais accepte la page ouverte dans le navigateur qui l'a passée. `fetch_image` y passe
    à la place de la requête HTTP directe."""

    def browser_image(self, url: str, max_bytes: int) -> bytes: ...


@runtime_checkable
class CustomChapterDownloader(Protocol):
    """Source qui pilote elle-même l'acquisition des pages d'un chapitre (capture dans un navigateur). Prioritaire sur
    `ChapterImagesSource` ; à réserver aux sites dont les images ne s'obtiennent pas par leur adresse."""

    def download_chapter(
        self,
        label: str,
        page: str,
        root: Path,
        pause: float,
        ignore_error: bool = False,
        progress: ProgressCallback | None = None,
    ) -> tuple[list[Path], int]: ...


@runtime_checkable
class CapturePreviewSource(Protocol):
    """Source dont l'aperçu d'un chapitre se capture dans son navigateur (pas d'adresses d'images utilisables) : les planches
    sont enregistrées dans `folder` ; renvoie leur nombre."""

    def preview_capture(self, page: str, folder: Path, *, height: int) -> int: ...
