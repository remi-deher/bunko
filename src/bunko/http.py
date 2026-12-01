"""Requêtes HTTP génériques avec reprises, plafond mémoire et garde-fou anti-SSRF."""

import ipaddress
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; Bunko/1.0)', 'Accept': '*/*'}
DEFAULT_MAX_BYTES = 50_000_000
# MangaDex (API et couvertures) renvoie un challenge aux User-Agent qui imitent un navigateur : on s'y présente honnêtement.
HOST_USER_AGENTS = {'mangadex.org': 'Bunko/1.0'}


def user_agent_for(url: str) -> str:
    host = urlparse(url).hostname or ''
    for domain, agent in HOST_USER_AGENTS.items():
        if host == domain or host.endswith('.' + domain):
            return agent
    return HEADERS['User-Agent']


def _validate_public_url(url: str) -> None:
    """Refuse tout schéma non HTTP(S) et toute adresse IP résolue non globale (loopback, LAN, link-local…)."""
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('adresse HTTP(S) invalide')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    if not infos:
        raise OSError('nom de domaine introuvable')
    for info in infos:
        raw_ip = str(info[4][0]).split('%')[0]
        if not ipaddress.ip_address(raw_ip).is_global:
            raise ValueError(f'adresse réseau non publique refusée : {parsed.hostname}')


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, referer: str | None = None, retries: int = 3, max_bytes: int = DEFAULT_MAX_BYTES) -> tuple[bytes, str]:
    """(octets, type de contenu) ; RuntimeError avec un message lisible en cas d'échec."""
    headers = {**HEADERS, 'User-Agent': user_agent_for(url)}
    if referer:
        headers['Referer'] = referer
    opener = build_opener(_SafeRedirectHandler)
    for attempt in range(retries):
        try:
            _validate_public_url(url)
            with opener.open(Request(url, headers=headers), timeout=40) as response:
                declared = response.headers.get('Content-Length')
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise ValueError(f'réponse trop volumineuse ({declared} octets > {max_bytes})')
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise ValueError(f'réponse trop volumineuse (> {max_bytes} octets)')
                return data, response.headers.get_content_type()
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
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
            if isinstance(exc, URLError) and isinstance(exc.reason, ValueError):
                raise RuntimeError(str(exc.reason)) from exc
            error = exc
        if attempt + 1 < retries:
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f'échec après {retries} tentatives : {error}')
