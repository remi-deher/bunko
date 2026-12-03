import { signal } from '@preact/signals';
import { api, post, quiet, sendOnLeave } from './api.js';
import { deferredQueue } from './deferred.js';
import { shouldFlushProgress } from './logic.js';

/* ---------- État persistant (stocké dans la base de données) ---------- */
// `S` reste un objet simple ; `revision` change à chaque modification pour que les composants concernés se redessinent.
export const S = { progress: {}, read: {}, seen: {}, prefs: {}, reader: {}, settings: {} };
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
let sourceSettingsQueue = Promise.resolve();
export const setSetting = (key, value) => {
  S.settings[key] = value; touch();
  if (key === 'disabled_sources') sourceSettingsQueue = sourceSettingsQueue.then(() => post('/api/state/settings', { key, value })).catch(() => {});
  else quiet(post('/api/state/settings', { key, value }));
};

// Les nouveautés vues, la progression et les préréglages sont envoyés de façon différée et vidés à la fermeture.
const seenQueue = deferredQueue(400, items => sendOnLeave('/api/state/seen', { items }));
const progressQueue = deferredQueue(800, ({ last }) => sendOnLeave('/api/state/progress', last));  // seule la dernière position compte
const prefsQueue = deferredQueue(500, items => {
  for (const [url, prefs] of Object.entries(items)) sendOnLeave('/api/state/prefs', { url, ...prefs });
});
export const flushSeen = seenQueue.flush;
export const flushProgress = progressQueue.flush;
export const flushPrefs = prefsQueue.flush;
function queueSeen(url, n) { S.seen[url] = n; seenQueue.add(url, n); }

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
  if (shouldFlushProgress(progressQueue.peek('last'), url, rec)) flushProgress();
  S.progress[url] = { ...rec, ts: Date.now() };
  if (rec.chapter) (S.read[url] = S.read[url] || {})[rec.chapter] = 1;
  touch();
  progressQueue.add('last', { url, ...rec });
}

// Réglages de téléchargement d'une série, à défaut ceux du dernier choix, sinon null.
export const prefsFor = url => S.prefs[url] || S.prefs['*'] || null;

// Oublie la progression, les chapitres lus, les nouveautés vues et les réglages d'une série retirée.
export function forgetSeries(url) {
  for (const table of [S.progress, S.read, S.seen, S.prefs, S.reader]) delete table[url];
  touch();
}

export function savePrefs(url, prefs) {
  S.prefs[url] = prefs; S.prefs['*'] = prefs;
  prefsQueue.add(url, prefs);
}

// Réglages de lecture propres à des séries (objet vide : elles reviennent au réglage général).
export function saveReaderPrefs(urls, prefs) {
  for (const url of urls) { if (Object.keys(prefs).length) S.reader[url] = prefs; else delete S.reader[url]; }
  touch();
  quiet(post('/api/state/reader', { urls, prefs }));
}
