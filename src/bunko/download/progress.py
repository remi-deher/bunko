"""Progression d'un téléchargement : événements structurés plutôt que lignes de texte à interpréter.

Un rappel `progress(**événement)` reçoit :
  event='chapter', chapter='10.5'            début d'un chapitre
  event='image', image=3, images=20          image enregistrée (ou déjà présente)
Le moteur en ligne de commande les écrit en `PROGRESS:{json}` avec `--progress-json` ; l'application les relit.
"""

from typing import Any

from bunko.processes import PROGRESS_PREFIX, emit_ipc

PREFIX = PROGRESS_PREFIX


def noop(**event: Any) -> None:
    """Rappel par défaut : ignore la progression."""


def emit_json(**event: Any) -> None:
    emit_ipc(PROGRESS_PREFIX, event)


def apply_event(state: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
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
