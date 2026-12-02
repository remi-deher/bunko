import { signal } from '@preact/signals';
import { api, post, quiet, sendOnLeave } from './api.js';
import { shouldFlushProgress } from './logic.js';

/* ---------- État persistant (stocké dans la base de données) ---------- */
// `S` reste un objet simple ; `revision` change à chaque modification pour que les composants concernés se redessinent.
export const S = { progress: {}, read: {}, seen: {}, prefs: {}, settings: {} };
export const revision = signal(0);
const touch = () => { revision.value++; };

export async function loadState() {
  try { Object.assign(S, await api('/api/state')); } catch { /* base indisponible : l’interface reste utilisable sans mémoire */ return; }
  await migrateLocalStorage();
  touch();
}

// Migration unique : anciennes données gardées dans le navigateur.
async function migrateLocalStorage() {
  if (typeof localStorage === 'undefined') return;
  const old = { progress: 'bunko-progress', read: 'bunko-read', seen: 'bunko-seen', prefs: 'bunko-prefs' }, blob = {};
  let found = false;
  for (const [k, key] of Object.entries(old)) { try { const v = JSON.parse(localStorage.getItem(key)); if (v && typeof v === 'object') { blob[k] = v; found = true; } } catch { /* ignoré */ } }
  const settings = {};
  for (const [k, key] of [['theme', 'bunko-theme'], ['sort', 'bunko-sort'], ['mode', 'bunko-mode']]) {
    const raw = localStorage.getItem(key); if (raw === null) continue;
    try { settings[k] = JSON.parse(raw); } catch { settings[k] = raw; }
    found = true;
  }
  if (!found) return;
  blob.settings = settings;
  try {
    await post('/api/state/import', blob);
    Object.assign(S, await api('/api/state'));
    for (const key of [...Object.values(old), 'bunko-theme', 'bunko-sort', 'bunko-mode']) localStorage.removeItem(key);
  } catch { /* la migration sera retentée au prochain chargement */ }
}

export const setting = (key, fallback) => S.settings[key] ?? fallback;
export const setSetting = (key, value) => { S.settings[key] = value; touch(); quiet(post('/api/state/settings', { key, value })); };

const postKeepalive = sendOnLeave;

// Les nouveautés vues, la progression et les préréglages sont envoyés de façon différée et vidés à la fermeture.
let seenQueue = {}, seenTimer = null, progTimer = null, progPending = null, prefsQueue = {}, prefsTimer = null;

export function flushSeen() {
  clearTimeout(seenTimer); seenTimer = null;
  if (!Object.keys(seenQueue).length) return;
  const items = seenQueue; seenQueue = {};
  postKeepalive('/api/state/seen', { items });
}
function queueSeen(url, n) { S.seen[url] = n; seenQueue[url] = n; if (!seenTimer) seenTimer = setTimeout(flushSeen, 400); }

export function flushProgress() {
  clearTimeout(progTimer); progTimer = null;
  if (!progPending) return;
  const body = progPending; progPending = null;
  postKeepalive('/api/state/progress', body);
}

export function flushPrefs() {
  clearTimeout(prefsTimer); prefsTimer = null;
  const entries = Object.entries(prefsQueue);
  if (!entries.length) return;
  prefsQueue = {};
  for (const [url, prefs] of entries) postKeepalive('/api/state/prefs', { url, ...prefs });
}

function flushAll() { flushProgress(); flushSeen(); flushPrefs(); }
if (typeof addEventListener === 'function') addEventListener('pagehide', flushAll);
if (typeof document !== 'undefined') document.addEventListener('visibilitychange', () => { if (document.hidden) flushAll(); });

export const progressOf = url => S.progress[url] || null;
export const readSet = url => S.read[url] || {};
export const seenCount = (url, now) => S.seen[url] === undefined ? now : S.seen[url];
export const markSeen = (url, n) => { if (S.seen[url] !== n) queueSeen(url, n); };
export function seedSeen(rows) {
  for (const r of rows) {
    if (r?.url && Array.isArray(r.chapters) && S.seen[r.url] === undefined) queueSeen(r.url, r.chapters.length);
  }
}

// Progression de lecture : mémorisée tout de suite, vidée immédiatement si l'on change de chapitre ou de série.
export function recordProgress(url, rec) {
  if (shouldFlushProgress(progPending, url, rec)) {
    flushProgress();
  }
  S.progress[url] = { ...rec, ts: Date.now() };
  if (rec.chapter) (S.read[url] = S.read[url] || {})[rec.chapter] = 1;
  touch();
  progPending = { url, ...rec };
  if (!progTimer) progTimer = setTimeout(flushProgress, 800);
}

// Réglages de téléchargement d'une série, à défaut ceux du dernier choix, sinon null.
export const prefsFor = url => S.prefs[url] || S.prefs['*'] || null;

// Oublie la progression, les chapitres lus, les nouveautés vues et les réglages d'une série retirée.
export function forgetSeries(url) {
  for (const table of [S.progress, S.read, S.seen, S.prefs]) delete table[url];
  touch();
}

export function savePrefs(url, prefs) {
  S.prefs[url] = prefs; S.prefs['*'] = prefs;
  prefsQueue[url] = prefs;
  if (!prefsTimer) prefsTimer = setTimeout(flushPrefs, 500);
}
