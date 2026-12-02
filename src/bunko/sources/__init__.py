"""Registre des sources. Ajouter un site = ajouter un module `sources/<site>.py` qui appelle `register(MaSource())`."""

import importlib
import pkgutil
from urllib.parse import ParseResult, urlparse

from bunko.errors import InvalidInputError
from bunko.naming import VOLUME_BASE, volume_key

from .base import Source
from .contracts import (
    BrowserImageSource,
    CapturePreviewSource,
    ChapterImagesSource,
    CustomChapterDownloader,
    DiscoveryMap,
    ProgressCallback,
    SearchHit,
    SeriesMeta,
    StopCallback,
    VolumeCapableSource,
    VolumeMap,
)

__all__ = [
    'BrowserImageSource',
    'CapturePreviewSource',
    'ChapterImagesSource',
    'CustomChapterDownloader',
    'DiscoveryMap',
    'ProgressCallback',
    'SearchHit',
    'SeriesMeta',
    'StopCallback',
    'Source',
    'VolumeCapableSource',
    'VolumeMap',
    'all',
    'by_id',
    'canon',
    'canon_with_slug',
    'discover',
    'for_image_url',
    'for_slug',
    'for_url',
    'parse_series_url',
    'register',
    'series_url_and_slug',
    'source_name',
    'source_of',
    'url_hint',
]

_registry: dict[str, Source] = {}


def register(source: Source) -> Source:
    if not source.id or not source.name:
        raise ValueError('une source doit avoir un id et un nom')
    if source.id in _registry:
        raise ValueError(f'source déjà enregistrée : {source.id}')
    _registry[source.id] = source
    return source


def all() -> list[Source]:
    return sorted(_registry.values(), key=lambda s: (s.order, s.id))


def by_id(source_id: str) -> Source | None:
    return _registry.get(source_id)


def for_url(url: str) -> Source | None:
    host = urlparse(url).hostname
    return next((s for s in all() if host in s.hosts), None)


def for_image_url(url: str) -> Source | None:
    """Source dont le domaine d'images est celui de cette adresse (sous-domaines compris), sinon None."""
    return next((s for s in all() if s.serves_image(url)), None)


def for_slug(slug: str) -> Source | None:
    """Source d'un slug : préfixe reconnu, sinon source historique (sans préfixe)."""
    prefixed = [s for s in all() if s.slug_prefix and slug.startswith(s.slug_prefix)]
    return prefixed[0] if prefixed else next((s for s in all() if not s.slug_prefix), None)


def parse_series_url(parsed: ParseResult) -> tuple[str, str] | None:
    for s in all():
        if parsed.hostname in s.hosts:
            found = s.parse_url(parsed)
            if found:
                return found
    return None


def url_hint() -> str:
    return ' ou '.join(s.url_hint for s in all() if s.url_hint)


def series_url_and_slug(value: str) -> tuple[str, str]:
    """(url canonique, slug) d'une adresse de série ; ValueError si aucune source ne la reconnaît."""
    parsed = urlparse(value)
    try:
        invalid = (
            parsed.scheme not in ('http', 'https')
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or parsed.port
        )
    except ValueError:
        invalid = True
    if invalid:
        raise ValueError('URL de série invalide')
    found = parse_series_url(parsed)
    if found:
        return found
    raise ValueError('indiquez une URL de série ' + url_hint())


def discover(
    series_url: str, pause: float = 0, progress: ProgressCallback | None = None, stop: StopCallback | None = None
) -> DiscoveryMap:
    """{numéro: url du chapitre} d'une série, avec la source qui la possède. Les volumes d'une source qui en expose
    (`VolumeCapableSource`) sont rangés avec les chapitres sous leur clé de volume (`bunko.naming.volume_key`)."""
    owner = for_url(series_url)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {series_url}')
    found = owner.discover(series_url, pause, progress, stop)
    if not isinstance(owner, VolumeCapableSource):
        return found
    # Un numéro de chapitre ne peut pas entrer dans la plage réservée aux volumes.
    found = {number: url for number, url in found.items() if number < VOLUME_BASE}
    for number, url in owner.discover_volumes(series_url, pause, progress).items():
        found[volume_key(number)] = url
    if not found:
        raise RuntimeError('aucun chapitre ni volume trouvé sur la page de la série')
    return found


def source_of(url: str) -> Source:
    source = for_url(url)
    if source is None:
        raise InvalidInputError('Source inconnue pour cette adresse.')
    return source


def source_name(url: str) -> str:
    source = for_url(url)
    return source.name if source else (urlparse(url).hostname or '?')


def canon(url: str) -> str:
    """Adresse canonique d'une série ; InvalidInputError si elle n'est reconnue par aucune source."""
    try:
        return series_url_and_slug(url)[0]
    except ValueError as e:
        raise InvalidInputError(str(e))


def canon_with_slug(url: str) -> tuple[str, str]:
    """(adresse canonique, slug) d'une série ; InvalidInputError si invalide."""
    try:
        return series_url_and_slug(url)
    except ValueError as e:
        raise InvalidInputError(str(e))


for _m in pkgutil.iter_modules(__path__):
    if not _m.name.startswith('_') and _m.name not in ('base', 'contracts', 'web'):
        importlib.import_module(f'{__name__}.{_m.name}')
