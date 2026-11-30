"""Faux lookup.py : imite les lignes PROGRESS/RESULT. FAKE_LOOKUP : ok | slow | fail | empty | short."""

import json, os, signal, sys, time

mode = os.environ.get('FAKE_LOOKUP', 'ok')
signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))


def p(**k):
    print('PROGRESS:' + json.dumps(k), flush=True)


url = sys.argv[2]
p(phase='open')
if mode == 'slow':
    p(phase='challenge')
    time.sleep(60)
if mode == 'fail':
    p(phase='challenge')
    time.sleep(0.3)
    print('RESULT:' + json.dumps({'error': 'découverte EpsilonSoft impossible : l’accès n’a pas été obtenu'}))
    sys.exit(1)
p(phase='pages', found=2)
time.sleep(0.3)
n = {'ok': 20, 'short': 3, 'empty': 0}[mode]
ch = [str(i) for i in range(1, n + 1)]
print(
    'RESULT:'
    + json.dumps({'url': url, 'slug': 'x', 'chapters': ch, 'cover': None, 'urls': {c: url + '/chapter/chapter-' + c for c in ch}})
)
