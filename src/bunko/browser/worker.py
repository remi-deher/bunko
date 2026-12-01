"""Worker de recherche et de découverte, lancé en sous-processus : `python -m bunko.browser.worker search|chapters|serve …`."""

import contextlib
import io
import json
import os
import signal
import sys
from typing import Any

from bunko import sources
from bunko.naming import canon_chapter
from bunko.processes import PROGRESS_PREFIX, RESULT_PREFIX, emit_ipc
from bunko.sources.contracts import SeriesMeta, empty_meta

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


def serve(source_id: str) -> None:
    """Processus persistant d'une source à navigateur : le navigateur déjà chaud sert plusieurs recherches.
    Entrée : une ligne JSON {"id","cmd":"search|warm|capture","q"} ; sortie : une ligne RESULT:{"id",...}.
    Se termine seul après IDLE secondes sans demande (le navigateur est alors fermé)."""
    import select

    owner = sources.by_id(source_id)
    if owner is None:
        raise SystemExit('source inconnue : ' + source_id)
    idle = int(os.environ.get('BUNKO_SEARCH_IDLE', '600'))

    def reply(**kw: Any) -> None:
        emit_ipc(RESULT_PREFIX, kw, file=_out)

    reply(id=0, ready=True)
    while True:
        r, _, _ = select.select([sys.stdin], [], [], idle)
        if not r:
            return
        line = sys.stdin.readline()
        if not line:
            return
        try:
            req = json.loads(line)
            rid = req.get('id')
        except ValueError:
            continue
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                if req.get('cmd') == 'warm':
                    owner.warm()
                    out = {'results': []}
                elif req.get('cmd') == 'capture':
                    args = json.loads(req['q'])
                    out = {'results': [{'pages': owner.preview_capture(args['page'], args['folder'])}]}  # type: ignore[attr-defined]
                else:
                    out = {'results': owner.search(req['q'])}
            reply(id=rid, **out)
        except Exception as e:
            reply(id=rid, error=str(e))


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
                url, slug = sources.series_url_and_slug(sys.argv[2])
                progress(phase='open')
                found = sources.discover(url, progress=progress)
                progress(phase='finish')
                result = {
                    'url': url,
                    'slug': slug,
                    'chapters': [canon_chapter(x) for x in sorted(found)],
                    **meta(url),
                    'urls': {canon_chapter(k): v for k, v in found.items()},
                }
        emit_ipc(RESULT_PREFIX, result)
    except Exception as e:
        emit_ipc(RESULT_PREFIX, {'error': str(e)})
        sys.exit(1)
