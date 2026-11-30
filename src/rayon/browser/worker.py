"""Worker de recherche et de découverte, lancé en sous-processus : `python -m rayon.browser.worker search|chapters|serve …`."""

import contextlib
import io
import json
import os
import signal
import sys

from rayon import sources

# Sortie réelle : pendant la recherche, stdout est redirigé pour que les sources ne polluent pas le protocole.
_out = sys.stdout


def progress(**kw):
    print('PROGRESS:' + json.dumps(kw), file=_out, flush=True)


def meta(url):
    """Couverture et titre de la série ; chacun vaut None si introuvable (jamais bloquant)."""
    owner = sources.for_url(url)
    return owner.meta(url) if owner else {'cover': None, 'title': None}


def cover(url):
    return meta(url)['cover']


def search(q):
    """Toutes les sources l'une après l'autre (usage en ligne de commande)."""
    results = []
    errors = []
    status = {x.id: {'name': x.name, 'ok': True, 'count': 0, 'error': None} for x in sources.all()}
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


def serve(source_id):
    """Processus persistant d'une source à navigateur : le navigateur déjà chaud sert plusieurs recherches.
    Entrée : une ligne JSON {"id","cmd":"search|warm","q"} ; sortie : une ligne RESULT:{"id",...}.
    Se termine seul après IDLE secondes sans demande (le navigateur est alors fermé)."""
    import select

    owner = sources.by_id(source_id)
    if owner is None:
        raise SystemExit('source inconnue : ' + source_id)
    IDLE = int(os.environ.get('RAYON_SEARCH_IDLE', '600'))

    def reply(**kw):
        print('RESULT:' + json.dumps(kw, ensure_ascii=False), file=_out, flush=True)

    reply(id=0, ready=True)
    while True:
        r, _, _ = select.select([sys.stdin], [], [], IDLE)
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
                    'chapters': [str(x) for x in sorted(found)],
                    **meta(url),
                    'urls': {str(k): v for k, v in found.items()},
                }
        print('RESULT:' + json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print('RESULT:' + json.dumps({'error': str(e)}, ensure_ascii=False))
        sys.exit(1)
