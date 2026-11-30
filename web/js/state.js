import { api } from './api.js';
import { progressOf, readSet } from './store.js';
import { setText, titleKey } from './util.js';

// Bus d'événements léger : permet aux vues de se notifier sans imports circulaires.
const bus = new EventTarget();
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, fn) => bus.addEventListener(name, e => fn(e.detail));

// État d'exécution partagé entre les vues (une seule fiche affichée, bibliothèque chargée, sources).
export const app = {
  current: null,        // fiche affichée
  pendingResume: null,  // série dont la lecture doit reprendre à l’ouverture
  pendingTitle: null,   // titre issu de la recherche
  pendingSearch: null,  // recherche à lancer en arrivant sur « Découvrir »
  chapterStates: {},    // états des chapitres de la fiche affichée
  stateFilter: 'all',   // filtre d’état de la liste de chapitres
  freshList: [],        // chapitres ajoutés depuis la dernière visite
  libRows: [],          // séries de la bibliothèque (cache de /api/series)
  libraries: [],        // bibliothèques (dossiers de stockage), de /api/libraries
  library: 'all',       // bibliothèque affichée : « all » ou son identifiant
  libLoadedAt: 0,
  sources: [],          // sources fournies par /api/sources
  searchSources: [],    // [id, nom] des colonnes de recherche
};

// Fiche unifiée : progression et chapitres lus sont agrégés sur les fiches du groupe.
export const memberUrls = cur => !cur ? [] : cur.group ? cur.members.map(m => m.url) : [cur.url];
export function curProgress() {
  let best = null;
  for (const u of memberUrls(app.current)) { const p = progressOf(u); if (p && (!best || p.ts > best.ts)) best = { ...p, url: u }; }
  return best;
}
export function curReadSet() { const out = {}; for (const u of memberUrls(app.current)) Object.assign(out, readSet(u)); return out; }
export const detailPath = cur => cur.group ? '/api/group/detail?' + new URLSearchParams({ id: cur.id }) : '/api/series/detail?' + new URLSearchParams({ url: cur.url });
export const sameSeries = (a, b) => a.group ? !!b.group && a.id === b.id : !b.group && a.url === b.url;
export const groupLink = id => '#/groupe/' + id;
// Sources fournies par /api/sources : colonnes de recherche, pastilles et aperçus en dépendent, aucune n’est codée ici.
export const sourceByName = name => app.sources.find(s => s.name === name);
export const shortOf = name => (sourceByName(name) || {}).short || name;
export async function loadSources() {
  try { app.sources = await api('/api/sources'); } catch { app.sources = []; }
  app.searchSources = app.sources.map(s => [s.id, s.name]);
  setText('#source-names', app.sources.map(s => s.name).join(' · '));
}
// Source (et adresse) permettant l’aperçu du chapitre n, ou null.
export function previewOf(n) {
  if (app.current.group) {
    for (const [name, v] of Object.entries(app.current.by_source[n] || {})) if ((sourceByName(name) || {}).can_preview && v.chapter_url) return { source: name, url: v.url };
    return null;
  }
  return (sourceByName(app.current.source) || {}).can_preview && app.current.urls && app.current.urls[n] ? { source: app.current.source, url: app.current.url } : null;
}

export const seriesLink = url => '#/serie/' + encodeURIComponent(url);
export const stateOf = n => app.chapterStates[n] || { state: 'aucun' };
// Une seule fiche de l’autre source porte le même titre (à la casse, aux accents et à la ponctuation près) : on la propose.
export function twinOf(row) {
  const other = app.libRows.filter(r => !r.group_id && r.source !== row.source && titleKey(r.title) === titleKey(row.title));
  return other.length === 1 ? other[0] : null;
}
export async function fetchLibrary() {
  app.libRows = await api('/api/series'); app.libLoadedAt = Date.now();
  emit('library:loaded');
}
