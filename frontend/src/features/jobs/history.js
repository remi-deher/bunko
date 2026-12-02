import { signal } from '@preact/signals';
import { api, withQuery } from '../../lib/api.js';

/* ---------- Historique des téléchargements : regroupé par série, paginé, chaque série dépliée à la demande ---------- */
export const PAGE = 20;
// total : null tant que la première page n’est pas arrivée.
export const history = signal({ items: [], total: null, loading: false, error: '' });
// Séries dépliées et leurs tâches ({url: lignes | null pendant le chargement}).
export const openSeries = signal({});
let seq = 0;

/** Recharge l’historique (reset : en gardant autant de séries que déjà affichées) ou ajoute la page suivante. */
export async function loadHistory(reset = true) {
  const cur = history.value, mySeq = ++seq;
  const offset = reset ? 0 : cur.items.length;
  const limit = reset ? Math.min(100, Math.max(PAGE, cur.items.length)) : PAGE;
  history.value = { ...cur, loading: true };
  try {
    const d = await api(withQuery('/api/jobs/history', { offset, limit }));
    if (mySeq !== seq) return;
    history.value = { items: reset ? d.items : [...cur.items, ...d.items], total: d.total, loading: false, error: '' };
  } catch (err) {
    if (mySeq !== seq) return;
    history.value = { ...history.value, loading: false, error: 'Impossible de charger l’historique : ' + err.message };
  }
}

async function fetchSeries(url) {
  try {
    const rows = await api(withQuery('/api/jobs/history/series', { url }));
    if (url in openSeries.value) openSeries.value = { ...openSeries.value, [url]: rows };
  } catch (err) {
    if (url in openSeries.value) openSeries.value = { ...openSeries.value, [url]: { error: err.message } };
  }
}

/** Déplie ou replie une série ; ses tâches sont lues à chaque ouverture. */
export function toggleSeries(url) {
  const cur = { ...openSeries.value };
  if (url in cur) { delete cur[url]; openSeries.value = cur; return; }
  openSeries.value = { ...cur, [url]: null };
  fetchSeries(url);
}

/** Après la fin d’une tâche : historique et séries dépliées à jour. */
export function refreshHistory() {
  loadHistory(true);
  for (const url of Object.keys(openSeries.value)) fetchSeries(url);
}
