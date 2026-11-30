"""Requêtes HTTP génériques avec reprises (partagées par les sources, les couvertures, le lecteur et le téléchargeur)."""

import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; Bunko/1.0)', 'Accept': '*/*'}


def fetch(url: str, referer: str | None = None, retries: int = 3) -> tuple[bytes, str]:
    """(octets, type de contenu) ; RuntimeError avec un message lisible en cas d'échec."""
    headers = dict(HEADERS)
    if referer:
        headers['Referer'] = referer
    for attempt in range(retries):
        try:
            with urlopen(Request(url, headers=headers), timeout=40) as response:
                return response.read(), response.headers.get_content_type()
        except HTTPError as exc:
            if exc.code == 403:
                raise RuntimeError(
                    'accès refusé (HTTP 403), éventuellement par Cloudflare ; ouvrir le site dans un navigateur pour vérifier son accessibilité'
                ) from exc
            if exc.code == 404:
                raise RuntimeError('page ou image introuvable (HTTP 404)') from exc
            if exc.code != 429 and exc.code < 500:
                raise RuntimeError(f'erreur HTTP {exc.code}') from exc
            error: Exception = exc
        except (URLError, TimeoutError, OSError) as exc:
            error = exc
        if attempt + 1 < retries:
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f'échec après {retries} tentatives : {error}')
