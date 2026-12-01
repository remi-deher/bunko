"""Récupération des images (couvertures, planches) : un seul endroit pour les en-têtes que chaque source impose."""

from collections.abc import Callable

from bunko import http, sources
from bunko.sources.contracts import BrowserImageSource


def _browser_image(source_id: str, url: str, max_bytes: int) -> bytes:
    from bunko.browser import pool  # chargé à la demande : le téléchargeur, en sous-processus, n'en a pas besoin

    return pool.fetch_image(source_id, url, max_bytes)


# Lecture d'une image par le navigateur persistant d'une source (source, adresse, taille maximale) → octets ; remplaçable
# dans les tests.
browser_fetcher: Callable[[str, str, int], bytes] | None = _browser_image


def fetch_image(url: str, page: str | None = None, *, retries: int = 3, max_bytes: int = http.DEFAULT_MAX_BYTES) -> bytes:
    """Octets d'une image. La source qui possède le domaine impose son User-Agent et son Referer (`page`, à défaut l'accueil
    du site) ; une source qui ne se laisse lire que par son navigateur (`BrowserImageSource`) y passe ; une adresse d'un
    domaine inconnu est récupérée avec les en-têtes par défaut. RuntimeError si elle échoue."""
    owner = sources.for_image_url(url)
    if isinstance(owner, BrowserImageSource):
        if browser_fetcher is None:
            raise RuntimeError('le navigateur de la source n’est pas disponible')
        return browser_fetcher(owner.id, url, max_bytes)
    options: dict = {}
    if retries != 3:
        options['retries'] = retries
    if max_bytes != http.DEFAULT_MAX_BYTES:
        options['max_bytes'] = max_bytes
    if owner is not None and owner.user_agent:
        options['user_agent'] = owner.user_agent
    referer = owner.image_referer(url, page) if owner is not None else page
    data, _ = http.fetch(url, referer=referer, **options)
    return data
