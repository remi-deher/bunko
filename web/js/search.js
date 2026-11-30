import { api, post, quiet } from './api.js';
import { coverEl } from './components.js';
import { ensureLibrary } from './library.js';
import { app, groupLink, seriesLink } from './state.js';
import { $, el, plural, setText, titleKey } from './util.js';

/* ---------- Recherche : une requête par source, résultats regroupés par titre ---------- */
let searchSeq = 0, lastQuery = '', lastWarm = 0;
// Un navigateur de source met ~8 s à démarrer : on le prépare dès que l’utilisateur arrive sur la page.
export function warmSearch() { if (Date.now() - lastWarm < 120000) return; lastWarm = Date.now(); quiet(post('/api/search/warmup')); }
$('#query').addEventListener('focus', warmSearch);

/* ---------- Recherches récentes (mémorisées dans ce navigateur) ---------- */
const RECENT_KEY = 'bunko-recent';
const readRecent = () => { try { const v = JSON.parse(localStorage.getItem(RECENT_KEY)); return Array.isArray(v) ? v.filter(x => typeof x === 'string').slice(0, 6) : []; } catch { return []; } };
function remember(q) { try { localStorage.setItem(RECENT_KEY, JSON.stringify([q, ...readRecent().filter(x => x.toLowerCase() !== q.toLowerCase())].slice(0, 6))); } catch { /* stockage indisponible */ } }
function renderRecent() {
  const box = $('#recent'), list = readRecent(); box.replaceChildren();
  if (!list.length) { box.append(el('span', 'Aucune recherche pour l’instant.', 'muted')); return; }
  for (const q of list) { const b = el('button', '↺ ' + q); b.type = 'button'; b.onclick = () => { setMode('title'); $('#query').value = q; $('#query-clear').hidden = false; $('#search-form').requestSubmit(); }; box.append(b); }
}
renderRecent();

/* ---------- Mode : par titre / par lien ---------- */
function setMode(m) {
  const url = m === 'url';
  $('#mode-title').setAttribute('aria-pressed', String(!url)); $('#mode-url').setAttribute('aria-pressed', String(url));
  $('#search-form').hidden = url; $('#url-form').hidden = !url; $('#disc-hint').hidden = url;
  setText('#url-status', ''); $(url ? '#url' : '#query').focus();
}
$('#mode-title').onclick = () => setMode('title');
$('#mode-url').onclick = () => setMode('url');
$('#query').addEventListener('input', () => { $('#query-clear').hidden = !$('#query').value; });
$('#query-clear').onclick = () => { $('#query').value = ''; $('#query-clear').hidden = true; $('#query').focus(); resetView(); };
$('#url').addEventListener('input', () => setText('#url-status', ''));
// « / » place le curseur dans la recherche de la page Découvrir.
document.addEventListener('keydown', e => {
  if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || $('#view-decouvrir').hidden) return;
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName)) return;
  e.preventDefault(); setMode('title');
});

function resetView() {
  searchSeq++;
  $('#search-sources').replaceChildren(); setText('#search-status', '');
  $('#results-wrap').hidden = true; $('#disc-start').hidden = false;
}

$('#search-form').addEventListener('submit', e => {
  e.preventDefault();
  const q = $('#query').value.trim(), key = q.toLowerCase(), seq = ++searchSeq;
  if (q.length < 2) return;
  const fresh = key === lastQuery;  // même requête relancée : on contourne la mémoire courte
  lastQuery = key; warmSearch(); remember(q); renderRecent();
  const search = { q, state: {}, errors: {}, groups: new Map(), info: {}, filter: 'all' };
  $('#disc-start').hidden = true; $('#results-wrap').hidden = false;
  setText('#search-status', 'Recherche en cours…');
  renderResults(search);
  ensureLibrary().then(() => { if (seq === searchSeq) renderResults(search); });  // repère les séries déjà en bibliothèque ou groupées
  for (const [id, name] of app.searchSources) fetchSource(search, id, name, seq, fresh);
});

function fetchSource(search, id, name, seq, fresh) {
  const params = { q: search.q, ...(fresh ? { fresh: 'true' } : {}) };
  return api(`/api/search/${id}?` + new URLSearchParams(params))
    .catch(err => ({ name, ok: false, count: 0, results: [], error: err.message }))
    .then(d => { if (seq === searchSeq) applySource(search, id, d); });  // sinon : une recherche plus récente a pris la place
}
// Relance une seule source (en panne) sans toucher aux résultats des autres.
function retrySource(search, id) {
  const name = (app.searchSources.find(([i]) => i === id) || [])[1], seq = searchSeq;
  delete search.state[id]; delete search.errors[id]; delete search.info[id];
  for (const [k, g] of search.groups) { g.items = g.items.filter(i => i.source !== name); if (!g.items.length) search.groups.delete(k); }
  renderResults(search);
  fetchSource(search, id, name, seq, true);
}

export function applySource(search, id, d) {
  search.info[id] = d.ok ? `${plural(d.count, 'résultat', 'résultats')}${d.ms === undefined ? '' : d.cached ? ' · instantané' : ` · ${(d.ms / 1000).toFixed(1).replace('.', ',')} s`}` : 'indisponible';
  search.state[id] = d.ok ? 'ok' : 'ko'; search.errors[id] = d.error;
  if (d.ok) for (const item of d.results) {
    const key = titleKey(item.title); if (!key) continue;
    let g = search.groups.get(key);
    if (!g) { g = { title: item.title, items: [] }; search.groups.set(key, g); }
    if (!g.items.some(x => x.url === item.url)) g.items.push(item);
  }
  renderResults(search);
}

export const groupSources = g => [...new Set(g.items.map(i => i.source))];
const FILTERS = [
  ['all', 'Toutes', () => true], ['multi', 'Plusieurs sources', g => g.sources.length > 1],
  ['new', 'Pas encore ajoutées', g => !g.inLib.some(Boolean)], ['lib', 'Déjà en bibliothèque', g => g.inLib.some(Boolean)],
];

function renderSources(search) {
  const box = $('#search-sources'); box.replaceChildren();
  for (const [id, name] of app.searchSources) {
    const st = search.state[id], pill = el('div', undefined, 'src-pill ' + (!st ? 'load' : st));
    pill.append(el('i'), el('b', name), el('span', st ? search.info[id] : 'recherche…', 'st'));
    box.append(pill);
  }
}

export function renderResults(search) {
  const area = $('#results'); area.replaceChildren();
  const done = app.searchSources.every(([id]) => search.state[id]);
  area.setAttribute('aria-busy', String(!done));
  renderSources(search);
  const alerts = [];
  for (const [id, name] of app.searchSources) if (search.state[id] === 'ko') {
    const box = el('div', undefined, 'alert disc-alert'); box.setAttribute('role', 'alert');
    const retry = el('button', 'Réessayer', 'secondary'); retry.type = 'button'; retry.onclick = () => retrySource(search, id);
    box.append(el('span', `${name} n’a pas répondu : ${search.errors[id] || 'erreur inconnue'}. Ce n’est pas une absence de résultat ; réessayez.`), retry);
    alerts.push(box);
  }
  const qk = titleKey(search.q);
  const groups = [...search.groups.values()].map(g => {
    const inLib = g.items.map(i => app.libRows.find(r => r.url === i.url));
    return Object.assign(g, { sources: groupSources(g), inLib });
  });
  // Séries présentes sur plusieurs sources d’abord, puis titres commençant par la recherche, puis ordre alphabétique.
  groups.sort((a, b) => ((b.sources.length > 1) - (a.sources.length > 1))
    || (titleKey(b.title).startsWith(qk) - titleKey(a.title).startsWith(qk))
    || a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }));
  const nBoth = groups.filter(g => g.sources.length > 1).length, failed = alerts.length;
  const chips = $('#disc-chips'); chips.replaceChildren();
  for (const [k, label, fn] of FILTERS) {
    const b = el('button', label, 'lib-chip'); b.type = 'button'; b.setAttribute('aria-pressed', String(search.filter === k));
    b.append(el('em', String(groups.filter(fn).length)));
    b.onclick = () => { search.filter = k; renderResults(search); };
    chips.append(b);
  }
  const shown = groups.filter(FILTERS.find(f => f[0] === search.filter)[2]);
  setText('#results-title', done ? `${plural(groups.length, 'série', 'séries')} pour « ${search.q} »` : `Recherche de « ${search.q} »…`);
  area.append(...alerts);
  shown.forEach((g, i) => { const row = renderResult(g); row.style.animationDelay = Math.min(i, 12) * 40 + 'ms'; area.append(row); });
  if (!done) for (const [id] of app.searchSources) if (!search.state[id]) { const s = el('div', undefined, 'skel'); s.setAttribute('aria-hidden', 'true'); area.append(s); }
  if (done && !shown.length && !failed) {
    const e = el('div', undefined, 'empty disc-empty');
    e.append(el('b', groups.length ? 'Aucune série dans ce filtre' : `Aucun résultat pour « ${search.q} »`), el('span', groups.length ? 'Essayez un autre filtre.' : 'Vérifiez l’orthographe ou essayez un titre plus court.'));
    area.append(e);
  }
  setText('#search-status', (done ? '' : 'Recherche en cours… ') + plural(groups.length, 'série', 'séries')
    + (nBoth ? ` · ${nBoth} sur plusieurs sources` : '') + (failed ? ` ; ${plural(failed, 'source n’a', 'sources n’ont')} pas répondu` : '') + '.');
}

function renderResult(g) {
  const { sources, inLib } = g, both = sources.length > 1;
  const row = el('article', undefined, 'result' + (both ? ' both' : ''));
  const main = el('div', undefined, 'result-main'), tags = el('div', undefined, 'result-tags');
  main.append(el('h3', g.title), tags);
  for (const src of sources) tags.append(el('span', src, 'source-tag'));
  if (both) tags.append(el('span', '✓ Sur plusieurs sources', 'both-tag'));
  const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
  if (inLib.some(Boolean)) tags.append(el('span', groupIds.size ? '✓ Groupée dans votre bibliothèque' : '✓ Dans votre bibliothèque', 'both-tag'));
  const actions = el('div', undefined, 'result-actions'), known = inLib.some(Boolean);
  if (groupIds.size === 1 && inLib.every(r => r && r.group_id)) {  // toutes les fiches du résultat sont dans le même groupe : une seule entrée
    const a = el('a', 'Ouvrir la fiche unifiée', 'linkbtn'); a.href = groupLink([...groupIds][0]);
    a.setAttribute('aria-label', `Ouvrir la fiche unifiée de ${g.title}`);
    actions.append(a);
  } else g.items.forEach((item, i) => {
    const grouped = inLib[i] && inLib[i].group_id;
    const text = grouped ? `${item.source} (fiche unifiée)` : both ? `Ouvrir sur ${item.source}` : known ? 'Ouvrir la fiche' : 'Voir la fiche';
    const a = el('a', text, known ? 'linkbtn' : 'linkbtn primary'); a.href = grouped ? groupLink(grouped) : seriesLink(item.url);
    a.setAttribute('aria-label', `Ouvrir la fiche de ${item.title} (${item.source})`);
    a.addEventListener('click', () => { app.pendingTitle = item.title; });
    actions.append(a);
  });
  main.append(actions);
  row.append(coverEl({ title: g.title }), main);
  return row;
}

$('#url-form').addEventListener('submit', e => {
  e.preventDefault();
  const v = $('#url').value.trim();
  try { const u = new URL(v); if (!/^https?:$/.test(u.protocol)) throw 0; } catch { setText('#url-status', 'Ce lien n’est pas une adresse valide.'); return; }
  setText('#url-status', ''); app.pendingTitle = null;
  location.hash = seriesLink(v);
});
