"""Registre des sources. Ajouter un site = ajouter un module `sources/<site>.py` qui appelle `register(MaSource())`."""
import importlib
import pkgutil
from urllib.parse import urlparse

from .base import Source

_registry = {}


def register(source):
    if not source.id or not source.name:
        raise ValueError('une source doit avoir un id et un nom')
    if source.id in _registry:
        raise ValueError(f'source déjà enregistrée : {source.id}')
    _registry[source.id] = source
    return source


def all():
    return sorted(_registry.values(), key=lambda s: (s.order, s.id))


def by_id(source_id):
    return _registry.get(source_id)


def for_url(url):
    host = urlparse(url).hostname
    return next((s for s in all() if host in s.hosts), None)


def for_slug(slug):
    """Source d'un slug : préfixe reconnu, sinon source historique (sans préfixe)."""
    prefixed = [s for s in all() if s.slug_prefix and slug.startswith(s.slug_prefix)]
    return prefixed[0] if prefixed else next((s for s in all() if not s.slug_prefix), None)


def parse_series_url(parsed):
    for s in all():
        if parsed.hostname in s.hosts:
            found = s.parse_url(parsed)
            if found:
                return found
    return None


def url_hint():
    return ' ou '.join(s.url_hint for s in all() if s.url_hint)


for _m in pkgutil.iter_modules(__path__):
    if not _m.name.startswith('_') and _m.name != 'base':
        importlib.import_module(f'{__name__}.{_m.name}')
