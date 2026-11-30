"""Recherche : sources indépendantes, navigateur persistant pour celles qui en ont besoin, cache court."""

import threading
import time

from rayon import sources
from rayon.browser.client import BrowserWorker
from rayon.errors import AppError
from rayon.services import lookup as lookup_service

WORKERS = {x.id: BrowserWorker(x) for x in sources.all() if x.needs_browser}
SEARCH_CACHE = {}
SEARCH_TTL = 300
cache_lock = threading.Lock()


def check_query(q):
    if not 2 <= len(q.strip()) <= 100:
        raise AppError(400, 'Saisissez au moins deux caractères.')
    return q.strip()


def search_all(q):
    """Toutes les sources d'un coup (route historique)."""
    data = lookup_service.lookup('search', check_query(q))
    data.setdefault('sources', [])
    return data


def search_source(source, q, fresh=False):
    """(résultats, venant du cache) pour une source ; les navigateurs persistants servent les sources qui en ont besoin."""
    key = (source, q.casefold())
    now = time.monotonic()
    with cache_lock:
        hit = SEARCH_CACHE.get(key)
    if hit and not fresh and now - hit[0] < SEARCH_TTL:
        return hit[1], True
    src = sources.by_id(source)
    results = WORKERS[source].call('search', q) if source in WORKERS else src.search(q)
    with cache_lock:
        SEARCH_CACHE[key] = (time.monotonic(), results)
        for k in sorted(SEARCH_CACHE, key=lambda k: SEARCH_CACHE[k][0])[: max(0, len(SEARCH_CACHE) - 200)]:
            SEARCH_CACHE.pop(k, None)
    return results, False


def list_sources():
    """Sources disponibles : l'interface construit colonnes de recherche, pastilles et aperçus à partir de cette liste."""
    return [
        {'id': x.id, 'name': x.name, 'short': x.short or x.name, 'needs_browser': x.needs_browser, 'can_preview': x.can_preview}
        for x in sources.all()
    ]


def search_one(source, q, fresh=False):
    """Une source à la fois : l'interface affiche chaque colonne dès qu'elle est prête."""
    src = sources.by_id(source)
    if src is None:
        raise AppError(404, 'Source inconnue.')
    q = check_query(q)
    t = time.monotonic()
    try:
        results, cached = search_source(source, q, fresh)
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
        'results': results,
        'error': None,
        'cached': cached,
        'ms': int((time.monotonic() - t) * 1000),
    }


def warmup():
    """Préchauffe les navigateurs des sources qui en ont besoin pendant que l'utilisateur saisit sa recherche."""
    for w in WORKERS.values():
        threading.Thread(target=w.warm, daemon=True).start()
    return {'ok': True}


def kill_workers():
    for w in WORKERS.values():
        w._kill()
