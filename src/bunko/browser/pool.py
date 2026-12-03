"""Navigateurs persistants des sources qui en ont besoin (`needs_browser`) : un worker par source, partagé par la recherche,
l'actualisation des chapitres, l'aperçu capturé et la lecture d'images. Les services passent par ces fonctions au lieu de
s'échanger le registre des workers."""

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from bunko import sources
from bunko.browser.client import BrowserWorker
from bunko.browser.commands import WorkerCommand
from bunko.contracts.settings import DEFAULT_PREVIEW_HEIGHT

WORKERS: dict[str, BrowserWorker] = {x.id: BrowserWorker(x) for x in sources.all() if x.needs_browser}

IMAGE_TIMEOUT = 60


def worker_for(source_id: str) -> BrowserWorker | None:
    """Worker de la source, ou None si elle n'utilise pas de navigateur."""
    return WORKERS.get(source_id)


def worker_for_url(url: str) -> BrowserWorker | None:
    """Worker de la source qui possède cette adresse (série ou chapitre), ou None."""
    source = sources.for_url(url)
    return WORKERS.get(source.id) if source is not None else None


def _require(source_id: str) -> BrowserWorker:
    worker = WORKERS.get(source_id)
    if worker is None:
        raise RuntimeError('le navigateur de la source n’est pas disponible')
    return worker


def search(source_id: str, q: str) -> list[dict[str, Any]]:
    return _require(source_id).call(WorkerCommand.SEARCH, q)


def capture(
    source_id: str, page: str, folder: Path, timeout: float, *, height: int = DEFAULT_PREVIEW_HEIGHT, priority=None
) -> dict | None:
    """Planches d'un chapitre capturées par le navigateur de la source, écrites dans `folder` (aperçu) ; renvoie les
    chiffres de la capture (planches, durée, pas de défilement, hauteur de fenêtre) si la source les donne."""
    options = {'priority': priority} if priority is not None else {}
    results = _require(source_id).call(
        WorkerCommand.CAPTURE, json.dumps({'page': page, 'folder': str(folder), 'height': height}), timeout=timeout, **options
    )
    return (results[0] if results else {}).get('stats')


def fetch_image(source_id: str, url: str, max_bytes: int) -> bytes:
    """Image lue par le navigateur de la source (Cloudflare refuse le serveur seul). Le worker l'écrit dans un fichier
    temporaire plutôt que de la faire passer par le canal de messages."""
    worker = _require(source_id)
    fd, name = tempfile.mkstemp(prefix='bunko-image-')
    os.close(fd)
    path = Path(name)
    try:
        worker.call(WorkerCommand.IMAGE, json.dumps({'url': url, 'path': name, 'max_bytes': max_bytes}), timeout=IMAGE_TIMEOUT)
        data = path.read_bytes()
    finally:
        path.unlink(missing_ok=True)
    if len(data) > max_bytes:
        raise RuntimeError('image trop volumineuse')
    return data


def release_profile(url: str) -> None:
    """Laisse le profil Chrome (et son cookie Cloudflare) au téléchargement de cette série si le navigateur est inactif."""
    worker = worker_for_url(url)
    if worker is not None:
        worker.release_profile()


def warm_all(*, exclude: frozenset[str] | set[str] = frozenset()) -> None:
    """Préchauffe chaque navigateur en arrière-plan (pendant que l'utilisateur saisit sa recherche)."""
    for source_id, worker in WORKERS.items():
        if source_id not in exclude:
            threading.Thread(target=worker.warm, daemon=True).start()


def stop_all() -> None:
    """Ferme les navigateurs à l'arrêt du serveur."""
    for worker in WORKERS.values():
        worker.stop()
