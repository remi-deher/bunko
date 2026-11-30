"""Faux téléchargeur (bunko.download) pour les tests : imite ses lignes de sortie et ses événements PROGRESS."""

import sys, time, json, os

sel = sys.argv[sys.argv.index('--selection') + 1].split(',')
mode = os.environ.get('FAKE_MODE', 'ok')
for i, ch in enumerate(sel):
    w, _, f = ch.partition('.')
    print(f'chapitre-{int(w):03d}' + (f'-{f}' if f else '') + ' : lecture de https://exemple/x', flush=True)
    print('PROGRESS:' + json.dumps({'event': 'chapter', 'chapter': ch}), flush=True)
    for k in range(1, 4):
        print(f'  {k:03d}/003 : enregistrée', flush=True)
        print('PROGRESS:' + json.dumps({'event': 'image', 'image': k, 'images': 3}), flush=True)
        time.sleep(0.05)
    if mode == 'slow':
        time.sleep(30)
    if mode == 'fail' and i == 1:
        print('  Erreur chapitre : HTTP 500', file=sys.stderr, flush=True)
        sys.exit(1)
