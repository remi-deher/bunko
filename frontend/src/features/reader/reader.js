import { signal } from '@preact/signals';
import { api } from '../../lib/api.js';
import { resolveReaderMode } from '../../lib/logic.js';
import { flushProgress, recordProgress, S } from '../../lib/store.js';
import { current, previewOf, stateOf } from '../series/store.js';

/* ---------- Lecteur : livre téléchargé, images enregistrées ou aperçu en ligne ---------- */
// req : { kind: 'book' | 'images' | 'preview', name, chapter, title, page, url }
export const reader = signal(null);  // { req, info, error, page, mode }
let opener = null;

export const pageUrl = (req, i, retry = 0) => rq('page', req, retry ? { i, retry } : { i });
const rq = (path, req, extra) => `/api/reader/${path}?` + new URLSearchParams({ url: req.url || current.value.url, kind: req.kind, name: req.name, ...extra });

export async function openReader(req, from) {
  req = { ...req, url: req.url || current.value?.url };
  opener = from || null;
  const saved = S.settings.mode;
  reader.value = { req, info: null, error: '', page: req.page || 0, mode: saved || 'scroll' };
  try {
    const info = await api(rq('info', req));
    if (reader.value?.req !== req) return;
    const bookmark = req.kind === 'book' && req.chapter
      ? info.bookmarks.find(mark => mark.title === `Chapitre ${req.chapter}`)
      : null;
    const start = req.page ?? bookmark?.page ?? 0;
    const page = Math.max(0, Math.min(info.pages - 1, start));
    reader.value = { ...reader.value, info, page, mode: resolveReaderMode(S.settings.mode, info.rtl) };
    if (info.pages || info.pdf) saveProgress();
  } catch (err) {
    if (reader.value?.req === req) reader.value = { ...reader.value, error: 'Lecture impossible : ' + err.message };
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
export const setMode = mode => { reader.value = { ...reader.value, mode }; };

export function chapterReaderRequest(chapter) {
  const state = stateOf(chapter);
  if (state.book) return { kind: 'book', name: state.book, chapter, url: state.owner_url };
  if (state.state === 'telecharge' || state.state === 'incertain') {
    return { kind: 'images', name: chapter, chapter, url: state.owner_url };
  }
  const preview = previewOf(chapter);
  return preview ? { kind: 'preview', name: chapter, chapter, url: preview.url } : null;
}

export function neighbour(d) {
  const r = reader.value, cur = current.value;
  if (!r?.req.chapter || !cur) return null;
  const idx = cur.chapters.indexOf(r.req.chapter);
  const chapter = idx < 0 ? null : cur.chapters[idx + d];
  return chapter ? chapterReaderRequest(chapter) : null;
}

export function openNeighbour(d) {
  const req = neighbour(d);
  if (!req) return;
  flushProgress();
  openReader(req, opener);
}
