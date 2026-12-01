"""Récupération des images (couvertures, planches) : un seul endroit pour les en-têtes que chaque source impose."""

from bunko import http, sources


def fetch_image(url: str, page: str | None = None, *, retries: int = 3, max_bytes: int = http.DEFAULT_MAX_BYTES) -> bytes:
    """Octets d'une image. La source qui possède le domaine impose son User-Agent et son Referer (`page`, à défaut l'accueil
    du site) ; une adresse d'un domaine inconnu est récupérée avec les en-têtes par défaut. RuntimeError si elle échoue."""
    owner = sources.for_image_url(url)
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
