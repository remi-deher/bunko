import { computed, signal } from '@preact/signals';
import { api, post, withQuery } from '../../lib/api.js';
import { emit, on } from '../../lib/bus.js';
import { ChapterState, EventType, RefreshStatus } from '../../lib/contracts.js';
import { S, markSeen, progressOf, readSet } from '../../lib/store.js';
import { sseConnected } from '../../lib/sse.js';
import { num, plural } from '../../lib/util.js';
import { invalidateLibrary, newSeriesLibrary, pageTitle, pending, sourceByName } from '../../state/app.js';

/* ---------- Fiche affichée (une seule à la fois) ---------- */
export const current = signal(null);         // données de /api/series/detail ou /api/group/detail
export const loadState = signal({ kind: 'idle' });  // idle | loading | error | ready
export const selected = signal(new Set());   // chapitres cochés
export const freshList = signal([]);         // chapitres ajoutés depuis la dernière visite
export const chapterCount = computed(() => current.value ? current.value.chapters.length : 0);

let loadToken = 0, detailCtrl = null, openingRefresh = false;

function nextDetailSignal() {
  detailCtrl?.abort();
  detailCtrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  return detailCtrl?.signal;
}

export function leaveSeries() {
  loadToken++;
  detailCtrl?.abort(); detailCtrl = null;
  if (openingRefresh) { openingRefresh = false; cancelRefresh(); }
}

export const detailPath = cur => cur.group ? withQuery('/api/group/detail', { id: cur.id }) : withQuery('/api/series/detail', { url: cur.url });
export const sameSeries = (a, b) => a.group ? !!b.group && a.id === b.id : !b.group && a.url === b.url;
export const memberUrls = cur => !cur ? [] : cur.group ? cur.members.map(m => m.url) : [cur.url];
export const stateOf = n => (current.value && current.value.states && current.value.states[n]) || { state: ChapterState.NONE };

// Progression et chapitres lus sont agrégés sur toutes les fiches d’un groupe.
export function curProgress() {
  let best = null;
  for (const u of memberUrls(current.value)) { const p = progressOf(u); if (p && (!best || p.ts > best.ts)) best = { ...p, url: u }; }
  return best;
}
export function curReadSet() { const out = {}; for (const u of memberUrls(current.value)) Object.assign(out, readSet(u)); return out; }

// Source (et adresse) permettant l’aperçu du chapitre n, ou null.
export function previewOf(n) {
  const cur = current.value;
  if (cur.group) {
    for (const [name, v] of Object.entries(cur.by_source[n] || {})) if ((sourceByName(name) || {}).can_preview && v.chapter_url) return { source: name, url: v.url };
    return null;
  }
  return (sourceByName(cur.source) || {}).can_preview && cur.urls && cur.urls[n] ? { source: cur.source, url: cur.url } : null;
}

/* ---------- Sélection ---------- */
export const setSelection = list => { selected.value = new Set(list); };
export function toggleChapter(n, on) { const s = new Set(selected.value); on ? s.add(n) : s.delete(n); selected.value = s; }
export const addToSelection = list => { selected.value = new Set([...selected.value, ...list]); };

/* ---------- Actualisation (états intermédiaires en direct via SSE, repli par interrogation, annulation) ---------- */
let refreshId = null;
const waiters = new Map();
on(EventType.REFRESH_UPDATED, st => { const wake = waiters.get(st.id); if (wake) wake(st); });

// Lance l’actualisation d’une fiche ; onUpdate(état) à chaque étape ; renvoie l’état final (done | error | cancelled).
export async function runRefresh(url, title, onUpdate) {
  let st = await post('/api/series/refresh', { url, title, library_id: newSeriesLibrary() });
  const id = st.id;
  refreshId = id; onUpdate(st);
  try {
    while (st.status === RefreshStatus.RUNNING) {
      const pushed = await new Promise(resolve => {
        const timer = setTimeout(() => { waiters.delete(id); resolve(null); }, sseConnected.value ? 3000 : 1000);
        waiters.set(id, next => { clearTimeout(timer); waiters.delete(id); resolve(next); });
      });
      if (refreshId !== id) return { status: RefreshStatus.CANCELLED, superseded: true };
      if (pushed) st = pushed;
      else {
        try { st = await api('/api/series/refresh/' + id); } catch (e) { st = { ...st, status: RefreshStatus.ERROR, error: e.message, retry_after: 0 }; }
      }
      onUpdate(st);
    }
  } finally { waiters.delete(id); }
  return st;
}
export async function cancelRefresh() {
  const id = refreshId; if (!id) return;
  refreshId = null;
  try { await post(`/api/series/refresh/${id}/cancel`); } catch { /* déjà terminée */ }
}
export function failText(st) {
  return st.error.replace(/\s*$/, () => /[.!?]$/.test(st.error.trim()) ? '' : '.') + (st.failures >= 3 ? ' Plusieurs essais ont échoué : laissez passer un peu de temps avant de réessayer.' : '');
}

/* ---------- Ouverture ---------- */
function reset() {
  current.value = null; selected.value = new Set(); freshList.value = [];
}

// Début d'ouverture d'une fiche : null si `target` est déjà affichée (seul le titre de l'onglet est remis), sinon le jeton
// qui identifie cette ouverture (une ouverture plus récente l'invalide) et le signal qui annule sa requête.
function beginOpening(target) {
  const cur = current.value;
  if (cur && sameSeries(target, cur) && loadState.value.kind === 'ready') { pageTitle.value = `${cur.title} — Bunko`; return null; }
  const opening = { token: ++loadToken, signal: nextDetailSignal() };
  reset();
  loadState.value = { kind: 'loading', message: 'Chargement de la fiche…' };
  return opening;
}

export async function openSeries(url) {
  const opening = beginOpening({ url });
  if (!opening) return;
  const { token, signal } = opening;
  try {
    let data;
    try { data = await api(detailPath({ url }), { signal }); }
    catch (err) { if (err?.name === 'AbortError') return; data = null; }
    if (token !== loadToken) return;
    if (!data || !data.chapters.length) data = await fetchChapters(url, token);
    if (!data || token !== loadToken) return;
    pending.title = null;
    showSeries(data);
  } catch (err) {
    if (err?.name === 'AbortError') return;
    if (token === loadToken) loadState.value = { kind: 'error', url, message: 'Impossible de charger cette série : ' + err.message, retryAfter: 0 };
  }
}

export async function openGroup(id) {
  const opening = beginOpening({ group: true, id });
  if (!opening) return;
  const { token, signal } = opening;
  try {
    const data = await api(detailPath({ group: true, id }), { signal });
    if (token === loadToken) showSeries(data);
  } catch (err) {
    if (err?.name === 'AbortError') return;
    if (token === loadToken) loadState.value = { kind: 'error', message: 'Impossible de charger cette fiche : ' + err.message, back: true };
  }
}

// Première récupération des chapitres d’une série inconnue : progression, annulation, réessai espacé.
async function fetchChapters(url, token) {
  openingRefresh = true;
  loadState.value = { kind: 'loading', message: 'Ouverture de la série…', cancellable: true };
  let st;
  try {
    st = await runRefresh(url, pending.title, s => {
      if (token === loadToken) loadState.value = { kind: 'loading', message: s.message, phase: s.phase, cancellable: true };
    });
  } finally {
    if (token === loadToken) openingRefresh = false;
  }
  if (token !== loadToken || st.superseded) return null;
  const signal = nextDetailSignal();
  if (st.status === RefreshStatus.DONE) return api(detailPath({ url }), { signal });
  if (st.status === RefreshStatus.ERROR) loadState.value = { kind: 'error', url, message: 'Impossible de charger cette série : ' + failText(st), retryAfter: st.retry_after || 0 };
  return null;
}
export async function cancelOpening(url) {
  openingRefresh = false;
  await cancelRefresh();
  loadState.value = { kind: 'error', url, message: 'Attente annulée. Rien n’a été modifié.', retryAfter: 0, cancelled: true };
}
export function retryOpening(url) { current.value = null; loadState.value = { kind: 'idle' }; openSeries(url); }

export function showSeries(data, keepSelection) {
  const keep = keepSelection ? [...selected.value].filter(n => data.chapters.includes(n)) : [];
  current.value = data;
  selected.value = new Set(keep);
  pageTitle.value = `${data.title} — Bunko`;
  const fresh = [];
  for (const m of data.group ? data.members : [{ url: data.url, chapter_list: data.chapters }]) {
    const prev = S.seen[m.url], diff = prev === undefined ? 0 : m.chapter_list.length - prev;
    if (diff > 0 && diff < m.chapter_list.length) fresh.push(...m.chapter_list.slice(-diff));
    markSeen(m.url, m.chapter_list.length);
  }
  if (!keepSelection) freshList.value = [...new Set(fresh)].sort((a, b) => num(a) - num(b));
  loadState.value = { kind: 'ready' };
}

// Relit la fiche `target` et l'affiche si elle l'est toujours, sans perdre la sélection ; renvoie ses données.
export async function refetch(target) {
  const d = await api(detailPath(target));
  if (current.value && sameSeries(current.value, d)) showSeries(d, true);
  return d;
}

// Recharge la fiche affichée (fin d’une tâche, nouveaux chapitres, changement de groupe) ; une erreur est ignorée.
export async function reloadCurrent() {
  if (!current.value) return;
  try { await refetch(current.value); } catch { /* silencieux : sera retenté */ }
}

on('series:refresh', reloadCurrent);
on('sse:reconnected', reloadCurrent);
on('groups:changed', () => {
  const cur = current.value; if (!cur) return;
  if (cur.group) { loadState.value = { kind: 'idle' }; openGroup(cur.id); } else reloadCurrent();
});
// Nouveaux chapitres détectés par le suivi : la fiche se recharge, une notification est envoyée si l’onglet est caché.
on(EventType.SERIES_NEW_CHAPTERS, d => {
  invalidateLibrary();
  reloadCurrent();
  const n = d.chapters.length, text = `${d.title} : ${plural(n, 'nouveau chapitre', 'nouveaux chapitres')} (${n > 3 ? d.chapters.slice(0, 3).join(', ') + '…' : d.chapters.join(', ')})`;
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    try { new Notification('Nouveaux chapitres', { body: text }); } catch { /* notification refusée */ }
  }
});
export const notifyJobsChanged = () => emit('jobs:refresh');
