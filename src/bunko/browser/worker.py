"""Worker de recherche et de découverte, lancé en sous-processus : `python -m bunko.browser.worker search|chapters|serve …`."""

import contextlib
import io
import json
import signal
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bunko import sources
from bunko.browser.commands import WorkerCommand
from bunko.config import env_int
from bunko.contracts.settings import DEFAULT_PREVIEW_HEIGHT
from bunko.naming import canon_chapter
from bunko.processes import PROGRESS_PREFIX, RESULT_PREFIX, emit_ipc
from bunko.sources.contracts import CapturePreviewSource, SeriesMeta, StopCallback, empty_meta

# Sortie réelle : pendant la recherche, stdout est redirigé pour que les sources ne polluent pas le protocole.
_out = sys.stdout


def progress(**kw: Any) -> None:
    emit_ipc(PROGRESS_PREFIX, kw, file=_out)


def meta(url: str) -> SeriesMeta:
    """Couverture et titre de la série ; chacun vaut None si introuvable (jamais bloquant)."""
    owner = sources.for_url(url)
    return owner.meta(url) if owner else empty_meta()


def cover(url: str) -> str | None:
    return meta(url)['cover']


def search(q: str) -> dict[str, Any]:
    """Toutes les sources l'une après l'autre (usage en ligne de commande)."""
    results = []
    errors = []
    status: dict[str, dict[str, Any]] = {x.id: {'name': x.name, 'ok': True, 'count': 0, 'error': None} for x in sources.all()}
    for x in sources.all():
        try:
            results += x.search(q)
        except Exception as e:
            errors.append(x.name + ' : ' + str(e))
            status[x.id].update(ok=False, error=str(e))
    for r in results:
        for v in status.values():
            if v['name'] == r['source']:
                v['count'] += 1
    return {'results': results, 'errors': errors, 'sources': list(status.values())}


def chapter_listing(url: str, progress_fn: Callable[..., None], stop: StopCallback | None = None) -> dict[str, Any]:
    """Liste des chapitres (et volumes) d'une série, avec son titre et sa couverture : réponse de la commande `chapters`,
    en processus ponctuel comme dans le navigateur déjà ouvert d'une source."""
    url, slug = sources.series_url_and_slug(url)
    progress_fn(phase='open')
    found = sources.discover(url, progress=progress_fn, stop=stop)
    progress_fn(phase='finish')
    return {
        'url': url,
        'slug': slug,
        'chapters': [canon_chapter(x) for x in sorted(found)],
        **meta(url),
        'urls': {canon_chapter(k): v for k, v in found.items()},
    }


def save_image(owner: Any, q: str) -> dict[str, Any]:
    """Commande `image` : le navigateur de la source lit l'image `url` et l'écrit dans le fichier `path` (le fichier évite de
    faire passer l'image par le canal de messages). `q` : {"url", "path", "max_bytes"} en JSON."""
    args = json.loads(q)
    data = owner.browser_image(args['url'], args['max_bytes'])
    Path(args['path']).write_bytes(data)
    return {'bytes': len(data)}


def serve(source_id: str) -> None:
    """Processus persistant d'une source à navigateur : le navigateur déjà chaud sert recherche, aperçu et chapitres.
    Entrée : une ligne JSON {"id","cmd":"search|warm|capture|image|chapters|cancel","q"} ; sortie : RESULT et PROGRESS.
    `cancel` interrompt la liste de chapitres en cours sans fermer le navigateur.
    Se termine seul après IDLE secondes sans demande (le navigateur est alors fermé)."""
    import select

    owner = sources.by_id(source_id)
    if owner is None:
        raise SystemExit('source inconnue : ' + source_id)
    idle = env_int('BUNKO_SEARCH_IDLE')
    busy = threading.Lock()
    gate = threading.Lock()
    cancelled: dict[str, int | None] = {'id': None}

    def reply(**kw: Any) -> None:
        emit_ipc(RESULT_PREFIX, kw, file=_out)

    def run(req: dict[str, Any]) -> None:
        rid = req.get('id')

        def step(**kw: Any) -> None:
            emit_ipc(PROGRESS_PREFIX, {'id': rid, **kw}, file=_out)

        def stopped() -> bool:
            with gate:
                return cancelled['id'] == rid

        failed: Exception | None = None
        out: dict[str, Any] = {'results': []}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                cmd = req.get('cmd')
                if cmd == WorkerCommand.WARM:
                    owner.warm()
                elif cmd == WorkerCommand.CAPTURE:
                    args = json.loads(req['q'])
                    if not isinstance(owner, CapturePreviewSource):
                        raise RuntimeError('cette source ne capture pas d’aperçu')
                    pages = owner.preview_capture(args['page'], args['folder'], height=args.get('height', DEFAULT_PREVIEW_HEIGHT))
                    out = {'results': [{'pages': pages, 'stats': getattr(owner, 'last_capture', None)}]}
                elif cmd == WorkerCommand.IMAGE:
                    out = {'results': [save_image(owner, req['q'])]}
                elif cmd == WorkerCommand.CHAPTERS:
                    out = {'results': [chapter_listing(req['q'], step, stopped)]}
                elif cmd == WorkerCommand.SEARCH:
                    out = {'results': owner.search(req['q'])}
                else:
                    raise RuntimeError(f'commande inconnue : {cmd}')
        except Exception as e:
            failed = e
        with gate:
            if cancelled['id'] == rid:
                cancelled['id'] = None
        busy.release()
        if failed is not None:
            reply(id=rid, error=str(failed))
        else:
            reply(id=rid, **out)

    reply(id=0, ready=True)
    while True:
        ready, _, _ = select.select([sys.stdin], [], [], 1 if busy.locked() else idle)
        if not ready:
            if busy.locked():
                continue
            return
        line = sys.stdin.readline()
        if not line:
            return
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if req.get('cmd') == WorkerCommand.CANCEL:
            with gate:
                cancelled['id'] = req.get('target')
            continue
        if not busy.acquire(blocking=False):
            reply(id=req.get('id'), error='navigateur occupé')
            continue
        threading.Thread(target=run, args=(req,), daemon=True).start()


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))  # laisse atexit fermer le navigateur
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            if sys.argv[1] == 'serve':
                serve(sys.argv[2])
                sys.exit(0)
            if sys.argv[1] == 'search':
                result = search(sys.argv[2])
            else:
                result = chapter_listing(sys.argv[2], progress)
        emit_ipc(RESULT_PREFIX, result)
    except Exception as e:
        emit_ipc(RESULT_PREFIX, {'error': str(e)})
        sys.exit(1)
