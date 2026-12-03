import { signal } from '@preact/signals';
import { api, withQuery } from '../../lib/api.js';
import { ReadKind } from '../../lib/contracts.js';
import { hasLocalImages } from '../../lib/labels.js';
import { chapterName, isDoubleMode, resolveReaderMode, spreadStart } from '../../lib/logic.js';
import { flushProgress, recordProgress, S, setSetting } from '../../lib/store.js';
import { sourceByName } from '../../state/app.js';
import { current, previewOf, stateOf } from '../series/store.js';

/* ---------- Lecteur : livre téléchargé, images enregistrées ou aperçu en ligne ---------- */
// req : { kind: 'book' | 'images' | 'preview', name, chapter, title, page, url }
export const reader = signal(null);  // { req, info, error, page, mode }
let opener = null;

export const pageUrl = (req, i, retry = 0) => rq('page', req, retry ? { i, retry } : { i });
const rq = (path, req, extra) => withQuery(`/api/reader/${path}`, { url: req.url || current.value.url, kind: req.kind, name: req.name, ...extra });

export async function openReader(req, from) {
  req = { ...req, url: req.url || current.value?.url };
  opener = from || null;
  const saved = S.settings.mode;
  reader.value = { req, info: null, error: '', page: req.page || 0, mode: saved || 'scroll', cover: S.settings.cover !== 'off' };
  try {
    const info = await api(rq('info', req, { progressive: true }));
    if (reader.value?.req !== req) return;
    const bookmark = req.kind === ReadKind.BOOK && req.chapter
      ? info.bookmarks.find(mark => mark.title === chapterName(req.chapter))
      : null;
    const start = req.page ?? bookmark?.page ?? 0;
    const page = Math.max(0, Math.min(info.pages - 1, start));
    reader.value = { ...reader.value, info, page, mode: resolveReaderMode(S.settings.mode, info.rtl) };
    if (info.pages || info.pdf) saveProgress();
    if (info.collecting) updateCapture(req);
    else if (!info.capture_error) prefetchNeighbours();
  } catch (err) {
    if (reader.value?.req === req) reader.value = { ...reader.value, error: 'Lecture impossible : ' + err.message };
  }
}

async function updateCapture(req) {
  while (reader.value?.req === req && reader.value.info?.collecting) {
    await new Promise(resolve => setTimeout(resolve, 1000));
    if (reader.value?.req !== req) return;
    try {
      const info = await api(rq('info', req, { progressive: true, progress: true }));
      if (reader.value?.req !== req) return;
      reader.value = { ...reader.value, info };
      if (!info.collecting && !info.capture_error) prefetchNeighbours();
    } catch (err) {
      if (reader.value?.req === req) reader.value = { ...reader.value, error: 'Actualisation de l’aperçu impossible : ' + err.message };
      return;
    }
  }
}

export function closeReader() {
  const r = reader.value; if (!r) return;
  flushProgress();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  reader.value = null;
  const chap = r.req.chapter;
  const target = opener && opener.isConnected ? opener : chap ? document.querySelector(`[data-chapter="${CSS.escape(chap)}"] [data-reader]`) : null;
  opener = null;
  if (target) setTimeout(() => target.focus(), 0);
}

export function saveProgress() {
  const r = reader.value; if (!r || !current.value) return;
  const { req } = r, rec = { kind: req.kind, name: req.name, chapter: req.chapter || null, title: req.title || null, page: r.page || 0 };
  recordProgress(req.url || current.value.url, rec);  // fiche qui détient le fichier lu (fiche unifiée : l’une des sources)
}

export function setPage(i) {
  const r = reader.value; if (!r || !r.info || !r.info.pages) return;
  const page = Math.max(0, Math.min(r.info.pages - 1, i));
  if (page === r.page) return;
  reader.value = { ...r, page };
  saveProgress();
}
export function setMode(mode) {
  const r = reader.value; if (!r) return;
  const page = isDoubleMode(mode) && r.info?.pages ? spreadStart(r.page, r.cover) : r.page;
  reader.value = { ...r, mode, page };
}
export function setCover(on) {
  const r = reader.value; if (!r) return;
  setSetting('cover', on ? 'on' : 'off');
  reader.value = { ...r, cover: on, page: isDoubleMode(r.mode) && r.info?.pages ? spreadStart(r.page, on) : r.page };
}

// Façon de lire un chapitre depuis une source d’une fiche unifiée : fichier téléchargé, images enregistrées ou aperçu en ligne.
function optionFor(chapter, source, entry) {
  if (entry.book) return { kind: ReadKind.BOOK, name: entry.book, chapter, url: entry.url, source, local: true };
  if (hasLocalImages(entry.state)) return { kind: ReadKind.IMAGES, name: chapter, chapter, url: entry.url, source, local: true };
  if ((sourceByName(source) || {}).can_preview && entry.chapter_url) return { kind: ReadKind.PREVIEW, name: chapter, chapter, url: entry.url, source, local: false };
  return null;
}
/** Toutes les façons de lire ce chapitre (une par source qui le propose) ; vide hors fiche unifiée. */
export function readOptions(chapter) {
  const cur = current.value;
  if (!cur || !cur.group) return [];
  return Object.entries(cur.by_source[chapter] || {}).map(([source, entry]) => optionFor(chapter, source, entry)).filter(Boolean);
}

export function chapterReaderRequest(chapter) {
  const cur = current.value;
  if (cur && cur.group && cur.read_from) {  // source de lecture choisie pour le groupe, si elle propose ce chapitre
    const chosen = readOptions(chapter).find(o => o.url === cur.read_from);
    if (chosen) return chosen;
  }
  const state = stateOf(chapter);
  if (state.book) return { kind: ReadKind.BOOK, name: state.book, chapter, url: state.owner_url };
  if (hasLocalImages(state.state)) {
    return { kind: ReadKind.IMAGES, name: chapter, chapter, url: state.owner_url };
  }
  const preview = previewOf(chapter);
  return preview ? { kind: ReadKind.PREVIEW, name: chapter, chapter, url: preview.url, source: preview.source } : null;
}

export function neighbour(d) {
  const r = reader.value, cur = current.value;
  if (!r?.req.chapter || !cur) return null;
  const idx = cur.chapters.indexOf(r.req.chapter);
  const chapter = idx < 0 ? null : cur.chapters[idx + d];
  return chapter ? chapterReaderRequest(chapter) : null;
}

// Aperçus voisins préparés en arrière-plan, le suivant puis le précédent : leur capture (environ une minute pour
// EpsilonSoft) est faite pendant la lecture. Le serveur les garde en cache ; un voisin déjà préparé n'est pas redemandé.
const prefetched = new Set();
async function prefetchNeighbours() {
  const requests = [neighbour(1), neighbour(-1)].filter(n => n && n.kind === ReadKind.PREVIEW);
  for (const n of requests) {
    const url = rq('info', n, { progressive: true, background: true });
    if (prefetched.has(url)) continue;
    prefetched.add(url);
    try { await api(url, { priority: 'low' }); } catch { prefetched.delete(url); /* réessayé à la prochaine ouverture */ }
  }
}

export function openNeighbour(d) {
  const req = neighbour(d);
  if (!req) return;
  flushProgress();
  openReader(req, opener);
}
