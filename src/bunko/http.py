"""Requêtes HTTP génériques avec reprises, plafond mémoire et garde-fou anti-SSRF."""

import http.client
import ipaddress
import random
import socket
import threading
import time
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse


class FetchError(RuntimeError):
    """Échec d'une requête vers un site, avec un message lisible. Hérite de RuntimeError : les appelants qui attrapent
    RuntimeError continuent de le faire ; ceux qui doivent distinguer un cas testent le type (voir `caused_by`)."""


class AccessDenied(FetchError):
    """Accès refusé par le site (HTTP 403, souvent Cloudflare) : inutile d'insister sur les chapitres suivants."""


class RemoteNotFound(FetchError):
    """Page ou image introuvable (HTTP 404) : l'adresse a pu changer, une nouvelle découverte peut la retrouver."""


def caused_by(exc: BaseException | None, kind: type[BaseException]) -> bool:
    """Vrai si `exc` ou l'une des exceptions qu'elle enveloppe (`raise … from …`) est du type `kind`."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, kind):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; Bunko/1.0)', 'Accept': '*/*'}
DEFAULT_MAX_BYTES = 50_000_000


MAX_RETRY_AFTER = 120  # plafond de l'attente demandée par le site (secondes) : on ne bloque pas un lot pour plus longtemps
FORBIDDEN_RETRIES = 1  # un 403 isolé (Cloudflare, limitation passagère) est retenté ce nombre de fois avant d'abandonner


def retry_after_seconds(value: str | None, now: float | None = None) -> float | None:
    """Attente demandée par l'en-tête `Retry-After` (secondes ou date HTTP), plafonnée ; None si absent ou illisible."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        wait = float(value)
    else:
        try:
            wait = parsedate_to_datetime(value).timestamp() - (time.time() if now is None else now)
        except (TypeError, ValueError):
            return None
    return min(max(wait, 0.0), float(MAX_RETRY_AFTER))


def backoff_delay(attempt: int, retry_after: float | None = None) -> float:
    """Délai avant l'essai suivant : exponentiel avec gigue (évite que les reprises se synchronisent) ; `Retry-After` fait
    plancher quand le site le demande."""
    delay = 2 ** (attempt + 1) * random.uniform(0.75, 1.25)
    return max(delay, retry_after) if retry_after is not None else delay


DNS_TTL = 300  # secondes pendant lesquelles un nom déjà validé n'est pas résolu de nouveau
MAX_REDIRECTS = 10
MAX_IDLE_PER_HOST = 8
REQUEST_TIMEOUT = 40

_dns_cache: dict[tuple[str, int], float] = {}  # (nom, port) → échéance de la validation
_dns_lock = threading.Lock()


def _validate_public_url(url: str) -> None:
    """Refuse tout schéma non HTTP(S) et toute adresse IP résolue non globale (loopback, LAN, link-local…). Une adresse
    validée est mémorisée `DNS_TTL` secondes : un chapitre de 50 planches ne résout pas 50 fois le même nom."""
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('adresse HTTP(S) invalide')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    key = (parsed.hostname.lower(), port)
    with _dns_lock:
        if _dns_cache.get(key, 0) > time.monotonic():
            return
    infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    if not infos:
        raise OSError('nom de domaine introuvable')
    for info in infos:
        raw_ip = str(info[4][0]).split('%')[0]
        if not ipaddress.ip_address(raw_ip).is_global:
            raise ValueError(f'adresse réseau non publique refusée : {parsed.hostname}')
    with _dns_lock:
        _dns_cache[key] = time.monotonic() + DNS_TTL


class _ConnectionPool:
    """Connexions HTTP(S) gardées ouvertes par (schéma, hôte, port) : les planches d'un même site réutilisent la poignée de
    main TCP/TLS au lieu d'en refaire une par image."""

    def __init__(self) -> None:
        self._idle: dict[tuple[str, str, int], list[http.client.HTTPConnection]] = {}
        self._lock = threading.Lock()

    def acquire(self, scheme: str, host: str, port: int) -> tuple[http.client.HTTPConnection, bool]:
        """(connexion, réutilisée)."""
        with self._lock:
            idle = self._idle.get((scheme, host, port))
            if idle:
                return idle.pop(), True
        factory = http.client.HTTPSConnection if scheme == 'https' else http.client.HTTPConnection
        return factory(host, port, timeout=REQUEST_TIMEOUT), False

    def release(self, scheme: str, host: str, port: int, connection: http.client.HTTPConnection) -> None:
        with self._lock:
            idle = self._idle.setdefault((scheme, host, port), [])
            if len(idle) < MAX_IDLE_PER_HOST:
                idle.append(connection)
                return
        connection.close()

    def clear(self) -> None:
        with self._lock:
            connections = [c for idle in self._idle.values() for c in idle]
            self._idle.clear()
        for connection in connections:
            connection.close()


_pool = _ConnectionPool()


class HostPacer:
    """Pause par hôte : deux requêtes vers le même site démarrent au moins `pause` secondes l'une après l'autre, quel que
    soit le nombre de fils qui téléchargent en parallèle. Des hôtes différents ne s'attendent pas."""

    def __init__(self) -> None:
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, url: str, pause: float) -> None:
        if pause <= 0:
            return
        host = (urlparse(url).hostname or '').lower()
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next.get(host, 0.0))
            self._next[host] = start + pause
        if start > now:
            time.sleep(start - now)


_pacer = HostPacer()


def pace(url: str, pause: float) -> None:
    """À appeler avant chaque requête d'une série vers un site : espace les départs de `pause` secondes par hôte."""
    _pacer.wait(url, pause)


def _request(url: str, headers: dict[str, str]) -> http.client.HTTPResponse:
    """Une requête GET sur une connexion du réservoir. La réponse porte `_bunko_release` : à appeler une fois le corps lu
    (la connexion revient alors au réservoir) ou `_bunko_discard` pour la fermer."""
    parsed = urlparse(url)
    scheme = parsed.scheme
    port = parsed.port or (443 if scheme == 'https' else 80)
    host = parsed.hostname or ''
    target = (parsed.path or '/') + ('?' + parsed.query if parsed.query else '')
    for _ in range(2):
        connection, reused = _pool.acquire(scheme, host, port)
        try:
            connection.request('GET', target, headers={**headers, 'Host': parsed.netloc.rpartition('@')[2]})
            response = connection.getresponse()
        except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError, http.client.CannotSendRequest):
            connection.close()
            if reused:  # connexion fermée côté serveur pendant qu'elle dormait : on retente sur une neuve
                continue
            raise
        except BaseException:
            connection.close()
            raise
        response._bunko_release = lambda c=connection: (  # type: ignore[attr-defined]
            c.close() if response.will_close else _pool.release(scheme, host, port, c)
        )
        response._bunko_discard = connection.close  # type: ignore[attr-defined]
        return response
    raise ConnectionResetError('connexion fermée par le serveur')


def fetch(
    url: str, referer: str | None = None, retries: int = 3, max_bytes: int = DEFAULT_MAX_BYTES, user_agent: str | None = None
) -> tuple[bytes, str]:
    """(octets, type de contenu) ; FetchError (AccessDenied, RemoteNotFound) avec un message lisible en cas d'échec."""
    headers = {**HEADERS, 'User-Agent': user_agent} if user_agent else dict(HEADERS)
    if referer:
        headers['Referer'] = referer
    forbidden = 0
    for attempt in range(retries):
        try:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                _validate_public_url(current)
                response = _request(current, headers)
                if response.status in (301, 302, 303, 307, 308) and response.headers.get('Location'):
                    response.read()
                    response._bunko_release()  # type: ignore[attr-defined]
                    current = urljoin(current, response.headers['Location'])
                    continue
                break
            else:
                raise ValueError('trop de redirections')
            try:
                if response.status >= 400:
                    raise HTTPError(current, response.status, response.reason, response.headers, None)
                declared = response.headers.get('Content-Length')
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise ValueError(f'réponse trop volumineuse ({declared} octets > {max_bytes})')
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise ValueError(f'réponse trop volumineuse (> {max_bytes} octets)')
                content_type = response.headers.get_content_type()
            except BaseException:
                response._bunko_discard()  # type: ignore[attr-defined]
                raise
            response._bunko_release()  # type: ignore[attr-defined]
            return data, content_type
        except ValueError as exc:
            raise FetchError(str(exc)) from exc
        except HTTPError as exc:
            retry_after = retry_after_seconds(exc.headers.get('Retry-After')) if exc.headers else None
            if exc.code == 403 and forbidden < FORBIDDEN_RETRIES and attempt + 1 < retries:
                forbidden += 1  # refus peut-être passager : une nouvelle tentative avant de renoncer
                error = exc
            elif exc.code == 403:
                raise AccessDenied(
                    'accès refusé (HTTP 403), éventuellement par Cloudflare ; ouvrir le site dans un navigateur pour vérifier son accessibilité'
                ) from exc
            elif exc.code == 404:
                raise RemoteNotFound('page ou image introuvable (HTTP 404)') from exc
            elif exc.code != 429 and exc.code < 500:
                raise FetchError(f'erreur HTTP {exc.code}') from exc
            else:
                error = exc
        except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            if isinstance(exc, URLError) and isinstance(exc.reason, ValueError):
                raise FetchError(str(exc.reason)) from exc
            error, retry_after = exc, None
        if attempt + 1 < retries:
            time.sleep(backoff_delay(attempt, retry_after))
    raise FetchError(f'échec après {retries} tentatives : {error}')
