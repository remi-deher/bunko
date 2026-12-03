import { signal } from '@preact/signals';
import { api } from '../lib/api.js';
import { emit, on } from '../lib/bus.js';
import { activeLibraryId } from '../lib/logic.js';
import { S, revision, seedSeen, setSetting } from '../lib/store.js';
import { titleKey } from '../lib/util.js';

/* ---------- État partagé entre les pages ---------- */
export const booting = signal(true);

// Sources fournies par /api/sources : colonnes de recherche, pastilles et aperçus en dépendent, aucune n’est codée ici.
export const sources = signal([]);
export async function loadSources() {
  try { sources.value = await api('/api/sources'); } catch { sources.value = []; }
}
export const activeSources = () => {
  revision.value;
  const disabled = new Set((S.settings.disabled_sources || '').split(','));
  return sources.value.filter(src => !disabled.has(src.id));
};
export const sourceByName = name => sources.value.find(s => s.name === name);
export const shortOf = name => (sourceByName(name) || {}).short || name;

// Séries de la bibliothèque (cache de /api/series).
export const libRows = signal([]);
let libLoadedAt = 0;
export const invalidateLibrary = () => { libLoadedAt = 0; };
export async function fetchLibrary() {
  const rows = await api('/api/series');
  seedSeen(rows);
  libRows.value = rows; libLoadedAt = Date.now();
  return libRows.value;
}
// Recharge seulement si le cache a plus d’une minute ; une erreur laisse l’ancien cache.
export async function ensureLibrary() {
  if (libRows.value.length && Date.now() - libLoadedAt < 60000) return libRows.value;
  try { await fetchLibrary(); } catch { /* sans bibliothèque, les autres pages restent utilisables */ }
  return libRows.value;
}
// Une seule fiche de l’autre source porte le même titre (à la casse, aux accents et à la ponctuation près) : on la propose.
export function twinOf(row) {
  const other = libRows.value.filter(r => !r.group_id && r.source !== row.source && titleKey(r.title) === titleKey(row.title));
  return other.length === 1 ? other[0] : null;
}

// Bibliothèques (dossiers de stockage) et bibliothèque affichée : « all » ou un identifiant.
export const libraries = signal([]);
export const activeLibrary = signal('all');
export async function loadLibraries(prefetched) {
  if (Array.isArray(prefetched)) libraries.value = prefetched;
  else { try { libraries.value = await api('/api/libraries'); } catch { libraries.value = []; } }
  activeLibrary.value = activeLibraryId(S.settings.library, libraries.value);
}
on('sse:reconnected', () => { invalidateLibrary(); loadLibraries(); });
export function chooseLibrary(value) {
  activeLibrary.value = value === 'all' ? 'all' : Number(value);
  setSetting('library', String(value));
}
export const libraryName = id => (libraries.value.find(l => l.id === id) || {}).name || '';
// Bibliothèque où ranger une nouvelle série : la bibliothèque active, sinon celle par défaut (choix du serveur).
export const newSeriesLibrary = () => activeLibrary.value === 'all' ? undefined : activeLibrary.value;

// Intentions transmises d’une page à l’autre au moment de la navigation.
export const pending = {
  resume: null,  // série dont la lecture doit reprendre à l’ouverture
  title: null,   // titre issu de la recherche
  search: null,  // recherche à lancer en arrivant sur « Découvrir »
};

// Tâches actives (badge de la navigation, titre de l’onglet).
export const activeJobs = signal(0);
export const attention = signal(false);
export const pageTitle = signal('Bunko — votre bibliothèque');

export const notify = (name, detail) => emit(name, detail);
