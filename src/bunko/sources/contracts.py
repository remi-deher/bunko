"""Contrats et protocoles de capacités des sources (sites de lecture)."""

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import NotRequired, Protocol, TypedDict, runtime_checkable

ProgressCallback = Callable[..., None]
DiscoveryMap = dict[Decimal, str]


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
class HttpImageSource(Protocol):
    """Source dont un chapitre est une page HTML listant directement ses adresses d'images."""

    def chapter_image_urls(self, page: str, content: bytes) -> list[str]: ...


@runtime_checkable
class CustomChapterDownloader(Protocol):
    """Source qui pilote elle-même l'acquisition des pages d'un chapitre (ex. capture navigateur)."""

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
class PreviewCapableSource(Protocol):
    """Source capable de fournir les adresses d'images d'un chapitre non téléchargé pour l'aperçu."""

    def preview_images(self, page: str) -> list[str]: ...


@runtime_checkable
class BrowserBackedSource(Protocol):
    """Source nécessitant un navigateur hors écran préchauffable."""

    def warm(self, timeout: float = 45) -> None: ...
