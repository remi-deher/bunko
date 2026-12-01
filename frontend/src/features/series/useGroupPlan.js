import { useEffect, useState } from 'preact/hooks';
import { post } from '../../lib/api.js';

/**
 * Répartition par source d'un téléchargement de groupe, calculée par le serveur (`POST /api/jobs/plan`, qui applique les
 * mêmes règles que la création des tâches) : { plan, order, skipped, srcOf }, ou { error }.
 * null hors fiche unifiée, sans chapitre, ou tant que la réponse pour la sélection affichée n'est pas arrivée.
 * `redo` : chapitres déjà téléchargés à refaire depuis une autre source.
 */
export function useGroupPlan(cur, chapters, redo = []) {
  const [answer, setAnswer] = useState(null);
  const active = !!cur?.group && chapters.length > 0;
  const key = active ? JSON.stringify([cur.id, cur.preferred, chapters, redo]) : '';
  useEffect(() => {
    if (!active) return undefined;
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const srcOf = Object.fromEntries(cur.members.map(m => [m.url, m.source]));
    // Une sélection change à chaque case cochée : on attend un court instant avant d'interroger le serveur.
    const timer = setTimeout(() => {
      post('/api/jobs/plan', { group: cur.id, chapters, prefer: cur.preferred, redo }, ctrl ? { signal: ctrl.signal } : undefined)
        .then(d => setAnswer({ key, value: { ...d, srcOf } }))
        .catch(err => { if (err?.name !== 'AbortError') setAnswer({ key, value: { error: err.message } }); });
    }, 150);
    return () => { clearTimeout(timer); ctrl?.abort(); };
  }, [key, cur]);  // `cur` change aussi quand la fiche est rechargée (états des chapitres)
  return answer && answer.key === key ? answer.value : null;
}
