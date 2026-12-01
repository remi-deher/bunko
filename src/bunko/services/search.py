"""Recherche : sources indépendantes, navigateur persistant pour celles qui en ont besoin, cache court."""

import json
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bunko import image_fetch, sources
from bunko.browser.client import BrowserWorker
from bunko.cache import TTLCache
from bunko.errors import InvalidInputError, NotFoundError
from bunko.services import covers
from bunko.services import lookup as lookup_service

WORKERS: dict[str, BrowserWorker] = {x.id: BrowserWorker(x) for x in sources.all() if x.needs_browser}
SEARCH_TTL = 300
SEARCH_CACHE: TTLCache[tuple[str, str], list[dict[str, Any]]] = TTLCache(ttl=SEARCH_TTL, maxsize=200)


def fetch_browser_image(source_id: str, url: str, max_bytes: int) -> bytes:
    """Image lue par le navigateur persistant de la source (Cloudflare refuse le serveur seul). Le worker l'écrit dans un
    fichier temporaire plutôt que de la faire passer par le canal de messages."""
    worker = WORKERS.get(source_id)
    if worker is None:
        raise RuntimeError('le navigateur de la source n’est pas disponible')
    fd, name = tempfile.mkstemp(prefix='bunko-image-')
    os.close(fd)
    path = Path(name)
    try:
        worker.call('image', json.dumps({'url': url, 'path': name, 'max_bytes': max_bytes}), timeout=60)
        data = path.read_bytes()
    finally:
        path.unlink(missing_ok=True)
    if len(data) > max_bytes:
        raise RuntimeError('image trop volumineuse')
    return data


image_fetch.browser_fetcher = fetch_browser_image


def check_query(q: str) -> str:
    cleaned = q.strip()
    if not 2 <= len(cleaned) <= 100:
        raise InvalidInputError('Saisissez au moins deux caractères.')
    return cleaned


def search_all(q: str) -> dict[str, Any]:
    """Toutes les sources d'un coup, en mutualisant le cache et les workers navigateur persistants."""
    cleaned = check_query(q)
    if lookup_service.has_custom_lookup():
        data = lookup_service.lookup('search', cleaned)
        data.setdefault('sources', [])
        return data
    all_sources = sources.all()
    if not all_sources:
        return {'results': [], 'errors': [], 'sources': []}
    with ThreadPoolExecutor(max_workers=len(all_sources)) as pool:
        per_source = list(pool.map(lambda s: search_one(s.id, cleaned), all_sources))
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    summaries: list[dict[str, Any]] = []
    for item in per_source:
        results.extend(item['results'])
        if not item['ok'] and item['error']:
            errors.append(f'{item["name"]} : {item["error"]}')
        summaries.append({'name': item['name'], 'ok': item['ok'], 'count': item['count'], 'error': item['error']})
    return {'results': results, 'errors': errors, 'sources': summaries}


def search_source(source: str, q: str, fresh: bool = False) -> tuple[list[dict[str, Any]], bool]:
    """(résultats, venant du cache) pour une source ; les navigateurs persistants servent les sources qui en ont besoin."""
    key = (source, q.casefold())
    if not fresh:
        cached = SEARCH_CACHE.get(key)
        if cached is not None:
            return cached, True
    src = sources.by_id(source)
    assert src is not None
    results = WORKERS[source].call('search', q) if source in WORKERS else src.search(q)
    SEARCH_CACHE.set(key, results)
    return results, False


def list_sources() -> list[dict[str, Any]]:
    """Sources disponibles : l'interface construit colonnes de recherche, pastilles et aperçus à partir de cette liste."""
    return [
        {'id': x.id, 'name': x.name, 'short': x.short or x.name, 'needs_browser': x.needs_browser, 'can_preview': x.can_preview}
        for x in sources.all()
    ]


def search_one(source: str, q: str, fresh: bool = False) -> dict[str, Any]:
    """Une source à la fois : l'interface affiche chaque colonne dès qu'elle est prête."""
    src = sources.by_id(source)
    if src is None:
        raise NotFoundError('Source inconnue.')
    cleaned = check_query(q)
    t = time.monotonic()
    try:
        results, cached = search_source(source, cleaned, fresh)
    except Exception as e:
        return {
            'name': src.name,
            'ok': False,
            'count': 0,
            'results': [],
            'error': str(e),
            'cached': False,
            'ms': int((time.monotonic() - t) * 1000),
        }
    return {
        'name': src.name,
        'ok': True,
        'count': len(results),
        'results': [{**r, 'cover': covers.proxy_url(r['cover'])} if r.get('cover') else r for r in results],
        'error': None,
        'cached': cached,
        'ms': int((time.monotonic() - t) * 1000),
    }


def warmup() -> dict[str, bool]:
    """Préchauffe les navigateurs des sources qui en ont besoin pendant que l'utilisateur saisit sa recherche."""
    for w in WORKERS.values():
        threading.Thread(target=w.warm, daemon=True).start()
    return {'ok': True}


def kill_workers() -> None:
    for w in WORKERS.values():
        w._kill()
