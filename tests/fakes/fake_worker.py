"""Faux `lookup.py serve` : même protocole (une ligne JSON en entrée, `RESULT:` en sortie)."""

import json, sys, time


def reply(**kw):
    print('RESULT:' + json.dumps(kw), flush=True)


reply(id=0, ready=True)
for line in sys.stdin:
    r = json.loads(line)
    q = r.get('q', '')
    if q == 'slow':
        time.sleep(30)
    elif q == 'die':
        sys.exit(1)
    elif q == 'err':
        reply(id=r['id'], error='bloqué')
    elif q == 'stale':
        reply(id=r['id'] - 1, results=[{'title': 'périmé'}])
        reply(id=r['id'], results=[{'title': 'frais'}])
    else:
        reply(id=r['id'], results=[{'title': q}])
