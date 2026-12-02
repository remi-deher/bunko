import { signal } from '@preact/signals';
import { ask } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { RefreshStatus } from '../../lib/contracts.js';
import { plural } from '../../lib/util.js';
import { fetchLibrary, libRows, shortOf } from '../../state/app.js';
import { groupLink, navigate } from '../../state/router.js';
import { failText, runRefresh } from '../series/store.js';

/* ---------- Ajout à la bibliothèque depuis la recherche ---------- */
// url → 'running' ou le message d’échec. Une seule actualisation à la fois (celle de la fiche ouverte les partage).
export const adding = signal({});
const mark = (url, value) => {
  const next = { ...adding.value };
  if (value) next[url] = value; else delete next[url];
  adding.value = next;
};
export const isAdding = () => Object.values(adding.value).includes('running');

export const libRow = item => libRows.value.find(r => r.url === item.url) || null;
export const countOf = (item, row = libRow(item)) => item.chapters ?? (row ? row.chapters.length : null);
export const countText = (item, row) => { const n = countOf(item, row); return n == null ? '' : plural(n, 'chapitre', 'chapitres'); };

/** Enregistre la série (liste des chapitres comprise) sans quitter la recherche. Renvoie true si elle est en bibliothèque. */
export async function addToLibrary(item) {
  if (libRow(item)) return true;
  mark(item.url, 'running');
  try {
    const st = await runRefresh(item.url, item.title, () => {});
    if (st.superseded || st.status === RefreshStatus.CANCELLED) { mark(item.url, null); return false; }
    if (st.status !== RefreshStatus.DONE) { mark(item.url, 'Ajout impossible : ' + failText(st)); return false; }
    await fetchLibrary();
    mark(item.url, null);
    return true;
  } catch (err) { mark(item.url, 'Ajout impossible : ' + err.message); return false; }
}

/** Une fiche par source (ajoutées si besoin) puis rassemblées, après confirmation : jamais automatique. */
export async function addAndGroup(items) {
  const lines = items.map(i => `• ${i.title} (${i.source})${countText(i) ? ' : ' + countText(i) : ''}${libRow(i) ? ', déjà en bibliothèque' : ''}`).join('\n');
  const r = await ask({
    title: items.some(i => !libRow(i)) ? 'Ajouter et rassembler ?' : 'Rassembler ces fiches ?',
    text: `Ces fiches seront reliées en une seule série. Rien n’est fusionné : chaque fiche garde ses chapitres et ses fichiers, et vous pourrez dissocier à tout moment.\n${lines}`,
    ok: 'Continuer',
  });
  if (!r.ok) return;
  for (const item of items) if (!(await addToLibrary(item))) return;
  try {
    const g = await post('/api/groups', { urls: items.map(i => i.url) });
    await fetchLibrary();
    navigate(groupLink(g.id));
  } catch (err) {
    await ask({ title: 'Impossible de rassembler', text: err.message, ok: 'Fermer', info: true });
  }
}

export const sourceLine = item => `${shortOf(item.source)}${countText(item) ? ' · ' + countText(item) : ''}`;
