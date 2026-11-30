"""Registre des sources. Ajouter un site = ajouter un module `sources/<site>.py` qui appelle `register(MaSource())`."""

import importlib
import pkgutil
from urllib.parse import ParseResult, urlparse

from .base import Source
from .contracts import (
    BrowserBackedSource,
    CustomChapterDownloader,
    DiscoveryMap,
    HttpImageSource,
    PreviewCapableSource,
    ProgressCallback,
    SearchHit,
    SeriesMeta,
)

__all__ = [
    'BrowserBackedSource',
    'CustomChapterDownloader',
    'DiscoveryMap',
    'HttpImageSource',
    'PreviewCapableSource',
    'ProgressCallback',
    'SearchHit',
    'SeriesMeta',
    'Source',
    'all',
    'by_id',
    'discover',
    'for_slug',
    'for_url',
    'parse_series_url',
    'register',
    'series_url_and_slug',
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


def discover(series_url: str, pause: float = 0, progress: ProgressCallback | None = None) -> DiscoveryMap:
    """{numéro: url du chapitre} d'une série, avec la source qui la possède."""
    owner = for_url(series_url)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {series_url}')
    return owner.discover(series_url, pause, progress)


for _m in pkgutil.iter_modules(__path__):
    if not _m.name.startswith('_') and _m.name not in ('base', 'contracts'):
        importlib.import_module(f'{__name__}.{_m.name}')
