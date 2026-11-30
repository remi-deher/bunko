import { signal } from '@preact/signals';
import { api, post, quiet } from './api.js';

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

// Les nouveautés vues sont envoyées par lots ; la progression est différée (défilement fréquent).
let seenQueue = {}, seenTimer = null, progTimer = null, progPending = null;
export function flushSeen() { clearTimeout(seenTimer); seenTimer = null; if (!Object.keys(seenQueue).length) return; const items = seenQueue; seenQueue = {}; quiet(post('/api/state/seen', { items })); }
function queueSeen(url, n) { S.seen[url] = n; seenQueue[url] = n; if (!seenTimer) seenTimer = setTimeout(flushSeen, 400); }
export function flushProgress() { clearTimeout(progTimer); progTimer = null; if (!progPending) return; const body = progPending; progPending = null; quiet(fetch('/api/state/progress', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })); }
addEventListener('pagehide', () => { flushProgress(); flushSeen(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) { flushProgress(); flushSeen(); } });

export const progressOf = url => S.progress[url] || null;
export const readSet = url => S.read[url] || {};
export const seenCount = (url, now) => { if (S.seen[url] === undefined) queueSeen(url, now); return S.seen[url]; };
export const markSeen = (url, n) => { if (S.seen[url] !== n) queueSeen(url, n); };

// Progression de lecture : mémorisée tout de suite, envoyée avec un délai.
export function recordProgress(url, rec) {
  S.progress[url] = { ...rec, ts: Date.now() };
  if (rec.chapter) (S.read[url] = S.read[url] || {})[rec.chapter] = 1;
  touch();
  progPending = { url, ...rec };
  if (!progTimer) progTimer = setTimeout(flushProgress, 800);
}

export function savePrefs(url, prefs) {
  S.prefs[url] = prefs; S.prefs['*'] = prefs;
  clearTimeout(savePrefs.t); savePrefs.t = setTimeout(() => quiet(post('/api/state/prefs', { url, ...prefs })), 500);
}
