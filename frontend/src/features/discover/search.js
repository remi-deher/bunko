import { signal } from '@preact/signals';
import { api, post, quiet, withQuery } from '../../lib/api.js';
import { fmtDecimal, plural, titleKey } from '../../lib/util.js';
import { ensureLibrary, libRows, sources } from '../../state/app.js';

/* ---------- Recherche : une requête par source, résultats regroupés par titre ---------- */
// search.value : null (accueil) ou { q, state: {id: 'ok'|'ko'}, errors, info, groups: Map, rev }
export const search = signal(null);
let seq = 0, lastQuery = '', lastWarm = 0;
const sourceCtrls = new Map();

function abortAllSearches() {
  for (const c of sourceCtrls.values()) c.abort();
  sourceCtrls.clear();
}

// Un navigateur de source met ~8 s à démarrer : on le prépare dès que l’utilisateur arrive sur la page.
export function warmSearch() { if (Date.now() - lastWarm < 120000) return; lastWarm = Date.now(); quiet(post('/api/search/warmup')); }

/* Recherches récentes (mémorisées dans ce navigateur) */
const RECENT_KEY = 'bunko-recent';
export function readRecent() { try { const v = JSON.parse(localStorage.getItem(RECENT_KEY)); return Array.isArray(v) ? v.filter(x => typeof x === 'string').slice(0, 6) : []; } catch { return []; } }
export function clearRecent() { try { localStorage.removeItem(RECENT_KEY); } catch { /* stockage indisponible */ } }
function remember(q) { try { localStorage.setItem(RECENT_KEY, JSON.stringify([q, ...readRecent().filter(x => x.toLowerCase() !== q.toLowerCase())].slice(0, 6))); } catch { /* stockage indisponible */ } }

const searchSources = () => sources.value.map(s => [s.id, s.name]);
const bump = s => { if (search.value === s) search.value = { ...s }; };

export function resetSearch() { seq++; abortAllSearches(); search.value = null; }

export function runSearch(q) {
  q = q.trim();
  if (q.length < 2) return;
  abortAllSearches();
  const key = q.toLowerCase(), mySeq = ++seq;
  const fresh = key === lastQuery;  // même requête relancée : on contourne la mémoire courte
  lastQuery = key; warmSearch(); remember(q);
  const s = { q, state: {}, errors: {}, info: {}, groups: new Map() };
  search.value = s;
  ensureLibrary().then(() => { if (mySeq === seq) bump(search.value); });  // repère les séries déjà en bibliothèque ou groupées
  for (const [id, name] of searchSources()) fetchSource(id, name, mySeq, fresh);
}

function fetchSource(id, name, mySeq, fresh) {
  sourceCtrls.get(id)?.abort();
  const ctrl = new AbortController();
  sourceCtrls.set(id, ctrl);
  return api(withQuery(`/api/search/${id}`, { q: search.value.q, fresh: fresh || undefined }), { signal: ctrl.signal })
    .catch(err => err?.name === 'AbortError' ? null : ({ name, ok: false, count: 0, results: [], error: err.message }))
    .then(d => {
      if (sourceCtrls.get(id) === ctrl) sourceCtrls.delete(id);
      if (d && mySeq === seq) applySource(search.value, id, d);
    });
}

// Relance une seule source (en panne) sans toucher aux résultats des autres.
export function retrySource(id) {
  const s = search.value; if (!s) return;
  const name = (searchSources().find(([i]) => i === id) || [])[1];
  delete s.state[id]; delete s.errors[id]; delete s.info[id];
  for (const [k, g] of s.groups) { g.items = g.items.filter(i => i.source !== name); if (!g.items.length) s.groups.delete(k); }
  bump(s);
  fetchSource(id, name, seq, true);
}

function applySource(s, id, d) {
  s.info[id] = d.ok ? `${plural(d.count, 'résultat', 'résultats')}${d.ms === undefined ? '' : d.cached ? ' · instantané' : ` · ${fmtDecimal(d.ms / 1000)} s`}` : 'indisponible';
  s.state[id] = d.ok ? 'ok' : 'ko'; s.errors[id] = d.error;
  if (d.ok) for (const item of d.results) {
    const key = titleKey(item.title); if (!key) continue;
    let g = s.groups.get(key);
    if (!g) { g = { title: item.title, items: [] }; s.groups.set(key, g); }
    if (!g.items.some(x => x.url === item.url)) g.items.push(item);
  }
  bump(s);
}

// Groupes triés : plusieurs sources d’abord, puis titres commençant par la recherche, puis ordre alphabétique.
export function sortedGroups(s) {
  const qk = titleKey(s.q);
  const groups = [...s.groups.values()].map(g => ({
    ...g, sources: [...new Set(g.items.map(i => i.source))], inLib: g.items.map(i => libRows.value.find(r => r.url === i.url)),
  }));
  return groups.sort((a, b) => ((b.sources.length > 1) - (a.sources.length > 1))
    || (titleKey(b.title).startsWith(qk) - titleKey(a.title).startsWith(qk))
    || a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }));
}
export const RESULT_FILTERS = [
  { key: 'all', label: 'Toutes', test: () => true }, { key: 'multi', label: 'Plusieurs sources', test: g => g.sources.length > 1 },
  { key: 'new', label: 'Pas encore ajoutées', test: g => !g.inLib.some(Boolean) }, { key: 'lib', label: 'Déjà en bibliothèque', test: g => g.inLib.some(Boolean) },
];
