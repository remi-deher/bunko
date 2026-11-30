"""Progression d'un téléchargement : événements structurés plutôt que lignes de texte à interpréter.

Un rappel `progress(**événement)` reçoit :
  event='chapter', chapter='10.5'            début d'un chapitre
  event='image', image=3, images=20          image enregistrée (ou déjà présente)
Le moteur en ligne de commande les écrit en `PROGRESS:{json}` avec `--progress-json` ; l'application les relit.
"""

import json

PREFIX = 'PROGRESS:'


def noop(**event):
    """Rappel par défaut : ignore la progression."""


def emit_json(**event):
    print(PREFIX + json.dumps(event), flush=True)


def apply_event(state, event):
    """Fusionne un événement dans l'état de progression d'une tâche (chapitre courant, image courante)."""
    kind = event.get('event')
    if kind == 'chapter':
        state['chapter'] = event.get('chapter')
        state['started'] = state.get('started', 0) + 1
        state['image'] = None
        state['images'] = None
    elif kind == 'image':
        state['image'] = event.get('image')
        state['images'] = event.get('images')
    return state
