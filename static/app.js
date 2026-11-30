'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;
const setText = (sel, text) => { $(sel).textContent = text; };

async function api(url, opts) {
  let r;
  try { r = await fetch(url, opts); } catch { throw Error('Le serveur local ne répond pas.'); }
  let d = null;
  try { d = await r.json(); } catch { /* réponse non JSON */ }
  if (!r.ok) throw Error((d && d.detail) || `Erreur ${r.status}.`);
  return d;
}
const post = (url, data) => api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });

function empty(parent, title, desc, action) {
  parent.replaceChildren();
  const d = el('div', undefined, 'empty');
  d.append(el('b', title), el('span', desc));
  if (action) {
    if (action.href) { const a = el('a', action.text, 'linkbtn'); a.href = action.href; d.append(a); }
    else { const b = el('button', action.text, 'secondary'); b.type = 'button'; b.onclick = action.onclick; d.append(b); }
  }
  parent.append(d);
}
/* ---------- État persistant (stocké dans la base de données) ---------- */
const S = { progress: {}, read: {}, seen: {}, prefs: {}, settings: {} };
const quiet = p => p.catch(() => { /* la prochaine action réessaiera */ });
async function loadState() {
  try { Object.assign(S, await api('/api/state')); } catch { /* base indisponible : l’interface reste utilisable sans mémoire */ return; }
  // Migration unique : anciennes données gardées dans le navigateur
  const old = { progress: 'rayon-progress', read: 'rayon-read', seen: 'rayon-seen', prefs: 'rayon-prefs' }, blob = {};
  let found = false;
  for (const [k, key] of Object.entries(old)) { try { const v = JSON.parse(localStorage.getItem(key)); if (v && typeof v === 'object') { blob[k] = v; found = true; } } catch { /* ignoré */ } }
  const settings = {};
  for (const [k, key] of [['theme', 'rayon-theme'], ['sort', 'rayon-sort'], ['mode', 'rayon-mode']]) {
    const raw = localStorage.getItem(key); if (raw === null) continue;
    try { settings[k] = JSON.parse(raw); } catch { settings[k] = raw; }
    found = true;
  }
  if (!found) return;
  blob.settings = settings;
  try {
    await post('/api/state/import', blob);
    Object.assign(S, await api('/api/state'));
    for (const key of [...Object.values(old), 'rayon-theme', 'rayon-sort', 'rayon-mode']) localStorage.removeItem(key);
  } catch { /* la migration sera retentée au prochain chargement */ }
}
const setSetting = (key, value) => { S.settings[key] = value; quiet(post('/api/state/settings', { key, value })); };
// Les nouveautés vues sont envoyées par lots ; la progression est différée (défilement fréquent).
let seenQueue = {}, seenTimer = null, progTimer = null, progPending = null;
function flushSeen() { clearTimeout(seenTimer); seenTimer = null; if (!Object.keys(seenQueue).length) return; const items = seenQueue; seenQueue = {}; quiet(post('/api/state/seen', { items })); }
function queueSeen(url, n) { S.seen[url] = n; seenQueue[url] = n; if (!seenTimer) seenTimer = setTimeout(flushSeen, 400); }
function flushProgress() { clearTimeout(progTimer); progTimer = null; if (!progPending) return; const body = progPending; progPending = null; quiet(fetch('/api/state/progress', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })); }
addEventListener('pagehide', () => { flushProgress(); flushSeen(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) { flushProgress(); flushSeen(); } });
const norm = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function fmtDuration(sec) {
  if (sec < 60) return 'moins d’une minute';
  if (sec < 3600) return Math.round(sec / 60) + ' min';
  return Math.floor(sec / 3600) + ' h ' + String(Math.round((sec % 3600) / 60)).padStart(2, '0') + ' min';
}

/* ---------- Thème (auto / clair / sombre) ---------- */
const THEMES = ['auto', 'light', 'dark'], THEME_LABEL = { auto: 'auto', light: 'clair', dark: 'sombre' };
function applyTheme(t) {
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  $('#theme-btn').textContent = '◐ Thème : ' + THEME_LABEL[t];
}
$('#theme-btn').onclick = () => { const next = THEMES[(THEMES.indexOf(S.settings.theme || 'auto') + 1) % 3]; setSetting('theme', next); applyTheme(next); };

/* ---------- Titre de l’onglet (tâches actives, fin de tâche) ---------- */
let pageTitle = 'Rayon — votre bibliothèque', activeJobs = 0, attention = false;
function renderTitle() { document.title = (attention ? '✓ ' : '') + (activeJobs ? `(${activeJobs}) ` : '') + pageTitle; }
function setPageTitle(t) { pageTitle = t; renderTitle(); }
document.addEventListener('visibilitychange', () => { if (!document.hidden) { attention = false; renderTitle(); } });

/* ---------- Mémoire locale : progression, chapitres lus, nouveautés, préréglages ---------- */
const progressOf = url => S.progress[url] || null;
function saveProgress() {
  if (!reader.req || !current) return;
  const r = reader.req, rec = { kind: r.kind, name: r.name, chapter: r.chapter || null, title: r.title || null, page: reader.page || 0 };
  const url = r.url || current.url;  // fiche qui détient le fichier lu (fiche unifiée : l’une des deux sources)
  S.progress[url] = { ...rec, ts: Date.now() };
  if (r.chapter) (S.read[url] = S.read[url] || {})[r.chapter] = 1;
  progPending = { url, ...rec };
  if (!progTimer) progTimer = setTimeout(flushProgress, 800);
}
const readSet = url => S.read[url] || {};
// Fiche unifiée : progression et chapitres lus sont agrégés sur les fiches du groupe.
const memberUrls = cur => !cur ? [] : cur.group ? cur.members.map(m => m.url) : [cur.url];
function curProgress() {
  let best = null;
  for (const u of memberUrls(current)) { const p = progressOf(u); if (p && (!best || p.ts > best.ts)) best = { ...p, url: u }; }
  return best;
}
function curReadSet() { const out = {}; for (const u of memberUrls(current)) Object.assign(out, readSet(u)); return out; }
const detailPath = cur => cur.group ? '/api/group/detail?' + new URLSearchParams({ id: cur.id }) : '/api/series/detail?' + new URLSearchParams({ url: cur.url });
const sameSeries = (a, b) => a.group ? !!b.group && a.id === b.id : !b.group && a.url === b.url;
const groupLink = id => '#/groupe/' + id;
// Sources fournies par /api/sources : colonnes de recherche, pastilles et aperçus en dépendent, aucune n’est codée ici.
let SOURCES = [], SEARCH_SOURCES = [];
const sourceByName = name => SOURCES.find(s => s.name === name);
const shortOf = name => (sourceByName(name) || {}).short || name;
async function loadSources() {
  try { SOURCES = await api('/api/sources'); } catch { SOURCES = []; }
  SEARCH_SOURCES = SOURCES.map(s => [s.id, s.name]);
  setText('#source-names', SOURCES.map(s => s.name).join(' · '));
}
// Source (et adresse) permettant l’aperçu du chapitre n, ou null.
function previewOf(n) {
  if (current.group) {
    for (const [name, v] of Object.entries(current.by_source[n] || {})) if ((sourceByName(name) || {}).can_preview && v.chapter_url) return { source: name, url: v.url };
    return null;
  }
  return (sourceByName(current.source) || {}).can_preview && current.urls && current.urls[n] ? { source: current.source, url: current.url } : null;
}
const seenCount = (url, now) => { if (S.seen[url] === undefined) queueSeen(url, now); return S.seen[url]; };
const markSeen = (url, n) => { if (S.seen[url] !== n) queueSeen(url, n); };

function fmtSize(n) {
  if (n >= 1e9) return (n / 1e9).toFixed(1).replace('.', ',') + ' Go';
  if (n >= 1e6) return (n / 1e6).toFixed(1).replace('.', ',') + ' Mo';
  return Math.max(1, Math.round(n / 1e3)) + ' Ko';
}
const fmtDate = t => new Date(t * 1000).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' });
const num = x => Number(x);

/* ---------- Routage par ancre ---------- */
let current = null;       // fiche affichée
let pendingResume = null; // série dont la lecture doit reprendre à l’ouverture
let pendingTitle = null;  // titre issu de la recherche
const routes = ['decouvrir', 'bibliotheque', 'serie', 'groupe', 'telechargements'];
const viewOf = r => r === 'groupe' ? 'serie' : r;

function go() {
  const hash = location.hash.replace(/^#\/?/, '');
  const [name, ...rest] = hash.split('/');
  const route = routes.includes(name) ? name : 'decouvrir';
  for (const v of ['decouvrir', 'bibliotheque', 'serie', 'telechargements']) $(`#view-${v}`).hidden = v !== viewOf(route);
  $$('nav a').forEach(a => a.toggleAttribute('aria-current', a.dataset.route === (viewOf(route) === 'serie' ? 'bibliotheque' : route)));
  if (a11yFocus) $(`#view-${viewOf(route)} h1`).focus({ preventScroll: true });
  a11yFocus = true;
  window.scrollTo(0, 0);
  setPageTitle({ decouvrir: 'Rayon — votre bibliothèque', bibliotheque: 'Bibliothèque — Rayon', telechargements: 'Téléchargements — Rayon', serie: 'Série — Rayon', groupe: 'Série — Rayon' }[route]);
  if (route === 'decouvrir') {
    warmSearch();
    if (pendingSearch) { $('#query').value = pendingSearch; pendingSearch = null; $('#search-form').requestSubmit(); }
  }
  if (route === 'bibliotheque') loadSeriesList();
  if (route === 'telechargements') refreshJobs(true);
  if (route === 'serie') {
    let url = '';
    try { url = decodeURIComponent(rest.join('/')); } catch { /* lien invalide */ }
    if (!url) { setText('#serie-state', 'Lien de série invalide.'); $('#serie-body').hidden = true; return; }
    openSeries(url);
  }
  if (route === 'groupe') {
    const id = Number(rest[0]);
    if (!id) { setText('#serie-state', 'Lien de groupe invalide.'); $('#serie-body').hidden = true; return; }
    openGroup(id);
  }
}
let a11yFocus = false;
const seriesLink = url => '#/serie/' + encodeURIComponent(url);
addEventListener('hashchange', go);

/* ---------- Recherche : une requête par source, résultats regroupés par titre ---------- */
let searchSeq = 0, lastQuery = '', lastWarm = 0, pendingSearch = null;
// Un navigateur de source met ~8 s à démarrer : on le prépare dès que l’utilisateur arrive sur la page.
function warmSearch() { if (Date.now() - lastWarm < 120000) return; lastWarm = Date.now(); quiet(post('/api/search/warmup')); }
$('#query').addEventListener('focus', warmSearch);
// Deux fiches sont « la même série » si leurs titres sont identiques à la casse, aux accents et à la ponctuation près.
// « Overgeared » et « Overgeared (Remake) » restent donc deux séries distinctes.
const titleKey = t => norm(t).replace(/[^a-z0-9]+/g, ' ').trim();

$('#search-form').addEventListener('submit', e => {
  e.preventDefault();
  const q = $('#query').value.trim(), key = q.toLowerCase(), seq = ++searchSeq;
  const fresh = key === lastQuery;  // même requête relancée : on contourne la mémoire courte
  lastQuery = key; warmSearch();
  const chips = $('#search-sources'); chips.replaceChildren();
  const search = { q, state: {}, errors: {}, groups: new Map(), chips: {} };
  for (const [id, name] of SEARCH_SOURCES) { const chip = el('span', `${name} : recherche…`, 'chip'); chips.append(chip); search.chips[id] = chip; }
  setText('#search-status', 'Recherche en cours…');
  renderResults(search);
  ensureLibrary().then(() => { if (seq === searchSeq) renderResults(search); });  // repère les séries déjà en bibliothèque ou groupées
  for (const [id, name] of SEARCH_SOURCES) {
    const params = { q, ...(fresh ? { fresh: 'true' } : {}) };
    api(`/api/search/${id}?` + new URLSearchParams(params))
      .catch(err => ({ name, ok: false, count: 0, results: [], error: err.message }))
      .then(d => { if (seq === searchSeq) applySource(search, id, d); });  // sinon : une recherche plus récente a pris la place
  }
});

function applySource(search, id, d) {
  const sec = d.ms === undefined ? '' : d.cached ? ' · instantané' : ` · ${(d.ms / 1000).toFixed(1).replace('.', ',')} s`;
  const chip = search.chips[id];
  chip.className = 'chip ' + (d.ok ? 'ok' : 'ko');
  chip.textContent = d.ok ? `${d.name} : ${plural(d.count, 'résultat', 'résultats')}${sec}` : `${d.name} : indisponible`;
  search.state[id] = d.ok ? 'ok' : 'ko'; search.errors[id] = d.error;
  if (d.ok) for (const item of d.results) {
    const key = titleKey(item.title); if (!key) continue;
    let g = search.groups.get(key);
    if (!g) { g = { title: item.title, items: [] }; search.groups.set(key, g); }
    if (!g.items.some(x => x.url === item.url)) g.items.push(item);
  }
  renderResults(search);
}

async function ensureLibrary() {
  if (libRows.length && Date.now() - libLoadedAt < 60000) return;
  try { libRows = await api('/api/series'); libLoadedAt = Date.now(); } catch { /* sans bibliothèque, les résultats restent utilisables */ }
}
const groupSources = g => [...new Set(g.items.map(i => i.source))];
function renderResults(search) {
  const area = $('#results'); area.replaceChildren();
  const done = SEARCH_SOURCES.every(([id]) => search.state[id]);
  area.setAttribute('aria-busy', String(!done));
  for (const [id, name] of SEARCH_SOURCES) if (search.state[id] === 'ko') {
    const box = el('p', `${name} n’a pas répondu : ${search.errors[id] || 'erreur inconnue'}. Ce n’est pas une absence de résultat ; réessayez plus tard.`, 'alert');
    box.setAttribute('role', 'alert'); area.append(box);
  }
  const qk = titleKey(search.q), groups = [...search.groups.values()];
  const multi = g => groupSources(g).length > 1;
  // Séries présentes sur plusieurs sources d’abord, puis titres commençant par la recherche, puis ordre alphabétique.
  groups.sort((a, b) => (multi(b) - multi(a))
    || (titleKey(b.title).startsWith(qk) - titleKey(a.title).startsWith(qk))
    || a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }));
  const list = el('div', undefined, 'result-list');
  for (const g of groups) {
    const sources = groupSources(g), both = sources.length > 1;
    const row = el('div', undefined, 'result' + (both ? ' both' : ''));
    const label = el('div', undefined, 'result-main'); label.append(el('strong', g.title));
    const tags = el('div', undefined, 'result-tags');
    for (const src of sources) tags.append(el('span', src, 'source-tag'));
    if (both) tags.append(el('span', 'Sur plusieurs sources', 'both-tag'));
    const inLib = g.items.map(i => libRows.find(r => r.url === i.url));
    const groupIds = new Set(inLib.map(r => r && r.group_id).filter(Boolean));
    if (inLib.some(Boolean)) tags.append(el('span', groupIds.size ? 'Groupée dans votre bibliothèque' : 'Dans votre bibliothèque', 'both-tag'));
    label.append(tags);
    const actions = el('div', undefined, 'result-actions');
    if (groupIds.size === 1 && inLib.every(r => r && r.group_id)) {  // toutes les fiches du résultat sont dans le même groupe : une seule entrée
      const a = el('a', 'Ouvrir la fiche unifiée', 'linkbtn'); a.href = groupLink([...groupIds][0]);
      a.setAttribute('aria-label', `Ouvrir la fiche unifiée de ${g.title}`);
      actions.append(a);
    } else g.items.forEach((item, i) => {
      const grouped = inLib[i] && inLib[i].group_id;
      const label2 = grouped ? `${item.source} (fiche unifiée)` : both ? `Ouvrir sur ${item.source}` : 'Ouvrir la fiche';
      const a = el('a', label2, 'linkbtn'); a.href = grouped ? groupLink(grouped) : seriesLink(item.url);
      a.setAttribute('aria-label', `Ouvrir la fiche de ${item.title} (${item.source})`);
      a.addEventListener('click', () => { pendingTitle = item.title; });
      actions.append(a);
    });
    row.append(label, actions); list.append(row);
  }
  if (list.children.length) area.append(list);
  if (!done) {
    const waiting = SEARCH_SOURCES.filter(([id]) => !search.state[id]).map(([, n]) => n).join(' et ');
    area.append(el('p', `${waiting} : recherche en cours…`, 'muted'));
  } else if (!groups.length && !SEARCH_SOURCES.some(([id]) => search.state[id] === 'ko')) {
    area.append(el('p', `Aucun résultat pour « ${search.q} ».`, 'muted'));
  }
  const failed = SEARCH_SOURCES.filter(([id]) => search.state[id] === 'ko').length, nBoth = groups.filter(multi).length;
  setText('#search-status', (done ? '' : 'Recherche en cours… ') + plural(groups.length, 'série', 'séries')
    + (nBoth ? ` · ${nBoth} sur plusieurs sources` : '') + (failed ? ` ; ${plural(failed, 'source n’a', 'sources n’ont')} pas répondu` : '') + '.');
}

$('#url-form').addEventListener('submit', e => {
  e.preventDefault();
  const v = $('#url').value.trim();
  try { const u = new URL(v); if (!/^https?:$/.test(u.protocol)) throw 0; } catch { setText('#url-status', 'Ce lien n’est pas une adresse valide.'); return; }
  setText('#url-status', ''); pendingTitle = null;
  location.hash = seriesLink(v);
});

/* ---------- Bibliothèque ---------- */
function coverEl(series, big) {
  const box = el('div', undefined, 'cover' + (big ? ' big' : ''));
  const placeholder = () => { box.replaceChildren(); const p = el('span', (series.title || '?').trim().charAt(0).toUpperCase(), 'cover-ph'); p.setAttribute('aria-hidden', 'true'); box.append(p); };
  if (series.cover) {
    const img = new Image();
    img.alt = `Couverture de ${series.title}`; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer';
    img.addEventListener('error', placeholder); img.src = series.cover; box.append(img);
  } else placeholder();
  return box;
}
let libRows = [], libLoadedAt = 0;
async function loadSeriesList() {
  setText('#series-status', 'Chargement…');
  try {
    libRows = await api('/api/series'); libLoadedAt = Date.now();
    setText('#series-status', '');
    renderLibrary();
  } catch (err) { setText('#series-status', 'Impossible de charger la bibliothèque : ' + err.message); }
}
// Une entrée par série ; les fiches reliées par un groupe sont réunies en une seule carte.
function libEntries() {
  const groups = new Map(), out = [];
  libRows.forEach((row, i) => {
    if (!row.group_id) { out.push({ rows: [row], i }); return; }
    let e = groups.get(row.group_id);
    if (!e) { e = { rows: [], i, group: row.group_id, title: row.group_title, preferred: row.group_preferred }; groups.set(row.group_id, e); out.push(e); }
    e.rows.push(row);
  });
  for (const e of out) {
    const primary = (e.group && e.rows.find(r => r.url === e.preferred)) || e.rows[0];
    e.primary = primary; e.title = (e.group && e.title) || primary.title;
    e.cover = primary.cover || (e.rows.find(r => r.cover) || {}).cover || null;
    e.chapters = new Set(e.rows.flatMap(r => r.chapters)).size;
    e.fresh = e.rows.reduce((n, r) => n + Math.max(0, r.chapters.length - seenCount(r.url, r.chapters.length)), 0);
    e.books = e.rows.reduce((n, r) => n + r.book_count, 0); e.size = e.rows.reduce((n, r) => n + r.book_size, 0);
    e.sources = [...new Set(e.rows.map(r => r.source))];
    e.prog = e.rows.map(r => ({ r, p: progressOf(r.url) })).filter(x => x.p).sort((x, y) => y.p.ts - x.p.ts)[0] || null;
  }
  return out;
}
// Une seule fiche de l’autre source porte le même titre (à la casse, aux accents et à la ponctuation près) : on la propose.
function twinOf(row) {
  const other = libRows.filter(r => !r.group_id && r.source !== row.source && titleKey(r.title) === titleKey(row.title));
  return other.length === 1 ? other[0] : null;
}
function renderLibrary() {
  const area = $('#series'), all = libEntries(), total = all.length;
  $('#lib-tools').hidden = !total;
  if (!total) { setText('#series-count', ''); empty(area, 'Votre bibliothèque est vide', 'Recherchez une série pour commencer.', { text: 'Trouver une série', href: '#/decouvrir' }); return; }
  const q = norm($('#lib-search').value.trim()), filter = $('#lib-filter').value, sort = $('#lib-sort').value;
  const items = all.filter(x => (!q || norm(x.title).includes(q)) && (filter === 'all'
      || (filter === 'new' && x.fresh > 0) || (filter === 'reading' && x.prog)
      || (filter === 'books' && x.books > 0) || (filter === 'nobooks' && !x.books)));
  const cmp = {
    recent: (a, b) => a.i - b.i,
    az: (a, b) => a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }),
    unread: (a, b) => (b.fresh - a.fresh) || ((b.prog ? b.prog.p.ts : 0) - (a.prog ? a.prog.p.ts : 0)) || a.i - b.i,
    chapters: (a, b) => b.chapters - a.chapters,
  }[sort];
  items.sort(cmp);
  setText('#series-count', items.length === total ? plural(total, 'série enregistrée', 'séries enregistrées') : `${items.length} sur ${plural(total, 'série', 'séries')}`);
  if (!items.length) { empty(area, 'Aucune série ne correspond', 'Modifiez la recherche ou les filtres.', { text: 'Réinitialiser', onclick: () => { $('#lib-search').value = ''; $('#lib-filter').value = 'all'; renderLibrary(); } }); return; }
  area.replaceChildren();
  for (const e of items) {
    const card = el('article', undefined, 'card');
    const cover = coverEl({ title: e.title, cover: e.cover });
    if (e.fresh > 0) cover.append(el('span', `+${e.fresh} ${e.fresh > 1 ? 'chapitres' : 'chapitre'}`, 'new-badge'));
    const info = el('div', undefined, 'card-info');
    const h = el('h2'); const a = el('a', e.title); a.href = e.group ? groupLink(e.group) : seriesLink(e.primary.url); h.append(a);
    info.append(h);
    const tags = el('div', undefined, 'result-tags'); for (const src of e.sources) tags.append(el('span', src, 'source-tag'));
    info.append(tags);
    info.append(el('p', e.chapters ? plural(e.chapters, 'chapitre', 'chapitres') : 'Chapitres à charger', 'muted'));
    info.append(el('p', e.books ? `${plural(e.books, 'livre', 'livres')} · ${fmtSize(e.size)}` : 'Aucun livre créé', 'muted'));
    card.append(cover, info);
    if (!e.group) {
      const twin = twinOf(e.primary);
      if (twin) {
        const b = el('button', `Même série sur ${twin.source} ? Rassembler`, 'suggest'); b.type = 'button';
        b.setAttribute('aria-label', `Rassembler ${e.title} avec la fiche ${twin.source}`);
        b.onclick = () => linkSeries(e.primary, twin);
        card.append(b);
      }
    }
    if (e.prog) {
      const { r, p } = e.prog;
      const b = el('button', p.chapter ? `▶ Reprendre · chapitre ${p.chapter}` : '▶ Reprendre la lecture', 'secondary resume'); b.type = 'button';
      b.setAttribute('aria-label', `Reprendre la lecture de ${e.title}`);
      b.onclick = () => { pendingResume = e.group ? e.primary.url : r.url; pendingTitle = r.title; location.hash = e.group ? groupLink(e.group) : seriesLink(r.url); };
      card.append(b);
    }
    area.append(card);
  }
}
$('#lib-search').addEventListener('input', renderLibrary);
$('#lib-filter').addEventListener('change', renderLibrary);
$('#lib-sort').addEventListener('change', () => { setSetting('sort', $('#lib-sort').value); renderLibrary(); });

/* ---------- Actualisation (états intermédiaires, annulation, réessai limité) ---------- */
// ui : { update(state), started(id) } ; renvoie l'état final (done | error | cancelled).
const refreshRun = { id: null };
async function runRefresh(url, title, ui) {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  let st = await post('/api/series/refresh', { url, title });
  refreshRun.id = st.id; ui.update(st);
  while (st.status === 'running') {
    await sleep(1000);
    if (refreshRun.id !== st.id) return { status: 'cancelled', superseded: true };
    try { st = await api('/api/series/refresh/' + st.id); } catch (e) { st = { ...st, status: 'error', error: e.message, retry_after: 0 }; }
    ui.update(st);
  }
  return st;
}
async function cancelRefresh() {
  const id = refreshRun.id; if (!id) return;
  refreshRun.id = null;
  try { await post(`/api/series/refresh/${id}/cancel`); } catch { /* déjà terminée */ }
}
function countdown(button, label, seconds) {
  clearInterval(button._t);
  let left = seconds;
  const tick = () => { button.disabled = left > 0; button.textContent = left > 0 ? `${label} (dans ${left} s)` : label; if (left-- <= 0) clearInterval(button._t); };
  tick(); if (seconds > 0) button._t = setInterval(tick, 1000);
}
let lastLivePhase = '';
function announce(st) { if (st.phase !== lastLivePhase) { lastLivePhase = st.phase; setText('#refresh-live', st.message); } }
function failText(st) {
  return st.error.replace(/\s*$/, m => /[.!?]$/.test(st.error.trim()) ? '' : '.') + (st.failures >= 3 ? ' Plusieurs essais ont échoué : laissez passer un peu de temps avant de réessayer.' : '');
}

/* ---------- Fiche série ---------- */
const selected = new Set();
let chapterStates = {};
let loadToken = 0;

async function openSeries(url) {
  if (current && !current.group && current.url === url && !$('#serie-body').hidden) { if (pendingResume === url) { pendingResume = null; resumeReading(); } setPageTitle(`${current.title} — Rayon`); return; }
  const token = ++loadToken;
  current = null; selected.clear(); stateFilter = 'all'; freshList = []; $('#redo').checked = false; $('#filter').value = '';
  $('#serie-body').hidden = true;
  const box = $('#serie-state'); box.replaceChildren();
  setText('#serie-state', 'Chargement de la fiche…');
  try {
    let data;
    try { data = await api('/api/series/detail?' + new URLSearchParams({ url })); } catch (e) { data = null; }
    if (!data || !data.chapters.length) data = await fetchChapters(url, token);
    if (!data || token !== loadToken) return;
    pendingTitle = null;
    showSeries(data);
  } catch (err) { if (token === loadToken) showLoadError(url, err.message, 0); }
}
async function openGroup(id) {
  if (current && current.group && current.id === id && !$('#serie-body').hidden) {
    if (pendingResume === current.url) { pendingResume = null; resumeReading(); }
    setPageTitle(`${current.title} — Rayon`); return;
  }
  const token = ++loadToken;
  current = null; selected.clear(); stateFilter = 'all'; freshList = []; $('#redo').checked = false; $('#filter').value = '';
  $('#serie-body').hidden = true;
  $('#serie-state').replaceChildren(); setText('#serie-state', 'Chargement de la fiche…');
  try {
    const data = await api('/api/group/detail?' + new URLSearchParams({ id }));
    if (token !== loadToken) return;
    showSeries(data);
  } catch (err) {
    if (token !== loadToken) return;
    const box = $('#serie-state'); box.replaceChildren();
    const p = el('p', 'Impossible de charger cette fiche : ' + err.message, 'alert'); p.setAttribute('role', 'alert');
    const back = el('a', '← Bibliothèque', 'linkbtn'); back.href = '#/bibliotheque';
    box.append(p, back);
  }
}
// Première récupération des chapitres : progression, annulation, réessai espacé.
async function fetchChapters(url, token) {
  const box = $('#serie-state'); box.replaceChildren();
  const msg = el('p', 'Ouverture de la série…'); const cancel = el('button', 'Annuler l’attente', 'secondary'); cancel.type = 'button';
  const live = el('p', undefined, 'sr'); live.setAttribute('role', 'status');
  cancel.onclick = async () => { cancel.disabled = true; await cancelRefresh(); showLoadError(url, 'Attente annulée. Rien n’a été modifié.', 0, true); };
  box.append(msg, cancel, live);
  let phase = '';
  const st = await runRefresh(url, pendingTitle, { update: s => { msg.textContent = s.message; if (s.phase !== phase) { phase = s.phase; live.textContent = s.message; } } });
  if (token !== loadToken || st.superseded) return null;
  if (st.status === 'done') return api('/api/series/detail?' + new URLSearchParams({ url }));
  if (st.status === 'error') showLoadError(url, failText(st), st.retry_after);
  return null;
}
function showLoadError(url, text, wait, cancelled) {
  const box = $('#serie-state'); box.replaceChildren();
  const p = el('p', (cancelled ? '' : 'Impossible de charger cette série : ') + text, cancelled ? 'status' : 'alert'); if (!cancelled) p.setAttribute('role', 'alert');
  const retry = el('button', 'Réessayer', 'secondary'); retry.type = 'button';
  retry.addEventListener('click', () => { current = null; openSeries(url); });
  box.append(p, retry); countdown(retry, 'Réessayer', wait);
  const site = el('a', 'Voir sur le site ↗', 'linkbtn'); site.href = url; site.target = '_blank'; site.rel = 'noopener noreferrer'; box.append(' ', site);
}

function showSeries(data) {
  current = data; chapterStates = data.states || {};
  $('#serie-state').replaceChildren();
  $('#serie-body').hidden = false;
  setText('#serie-title', data.title);
  setPageTitle(`${data.title} — Rayon`);
  const fresh = [];
  for (const m of data.group ? data.members : [{ url: data.url, chapter_list: data.chapters }]) {
    const prev = S.seen[m.url], diff = prev === undefined ? 0 : m.chapter_list.length - prev;
    if (diff > 0 && diff < m.chapter_list.length) fresh.push(...m.chapter_list.slice(-diff));
    markSeen(m.url, m.chapter_list.length);
  }
  freshList = [...new Set(fresh)].sort((a, b) => num(a) - num(b));
  setText('#serie-source', data.source);
  setText('#fact-updated', data.updated ? `Liste mise à jour le ${fmtDate(data.updated)}` : 'Liste non actualisée');
  $('#cover').replaceWith(Object.assign(coverEl(data, true), { id: 'cover' }));
  $('#site-link').href = data.url;
  applyPrefs(data.url);
  renderPrefSource(); renderChapters(); renderBooks(data.books); updateSummary(); updateResumeBtn(); renderFresh(); showOtherSource(data);
  if (pendingResume === data.url) { pendingResume = null; resumeReading(); }
}
/* ---------- Groupes : relier les fiches d’une même série (rien n’est fusionné ni supprimé) ---------- */
// Boîte de dialogue générique : confirmation, avec ou sans liste de choix.
function ask({ title, text, ok = 'Confirmer', info = false, label, options, selected }) {
  const dlg = $('#ask');
  setText('#ask-title', title); setText('#ask-text', text); setText('#ask-ok', ok);
  $('#ask-cancel').hidden = info;
  $('#ask-field').hidden = !options;
  if (options) {
    setText('#ask-label', label); const sel = $('#ask-select'); sel.replaceChildren();
    for (const o of options) sel.append(new Option(o.label, o.value));
    if (selected) sel.value = selected;
  }
  return new Promise(resolve => {
    $('#ask-form').onsubmit = e => { e.preventDefault(); dlg.close(); resolve({ ok: true, value: options ? $('#ask-select').value : null }); };
    $('#ask-cancel').onclick = () => { dlg.close(); resolve({ ok: false }); };
    dlg.oncancel = () => resolve({ ok: false });  // touche Échap
    dlg.showModal();
  });
}
async function reloadLibrary() {
  libRows = await api('/api/series'); libLoadedAt = Date.now();
  if (!$('#view-bibliotheque').hidden) renderLibrary();
}
async function afterGroupChange() {
  await reloadLibrary();
  if (current && !current.group && !$('#view-serie').hidden) {
    const d = await api('/api/series/detail?' + new URLSearchParams({ url: current.url }));
    current = d; showOtherSource(d);
  } else if (current && current.group && !$('#view-serie').hidden) { current = null; go(); }  // fiche unifiée : recharge les membres
}
async function linkSeries(row, preselect, open) {
  const cands = libRows.filter(r => r.source !== row.source && !r.group_id && r.url !== row.url);
  if (!cands.length) return;
  const r = await ask({
    title: 'Rassembler les fiches',
    text: `« ${row.title} » (${row.source}) sera relié à une fiche d’une autre source. Les fichiers, la progression et les tâches ne sont pas modifiés ; vous pourrez dissocier à tout moment.`,
    ok: 'Rassembler', label: 'Fiche à relier', selected: preselect && preselect.url,
    options: cands.map(c => ({ value: c.url, label: `${c.title} (${c.source}) · ${plural(c.chapters.length, 'chapitre', 'chapitres')}` })),
  });
  if (!r.ok) return;
  try {
    const g = await post('/api/groups', { urls: [row.url, r.value] });
    if (open) { await reloadLibrary(); location.hash = groupLink(g.id); } else await afterGroupChange();
  }
  catch (err) { await ask({ title: 'Impossible de rassembler', text: err.message, ok: 'Fermer', info: true }); }
}
// Fiches non groupées d’une source absente du groupe.
const addCandidates = g => libRows.filter(r => !r.group_id && !g.members.some(m => m.source === r.source));
async function addToGroup(g) {
  const cands = addCandidates(g);
  if (!cands.length) return;
  const r = await ask({
    title: 'Ajouter une fiche au groupe', text: `Une fiche d’une autre source sera reliée à « ${g.title} ». Les fichiers, la progression et les tâches ne sont pas modifiés.`,
    ok: 'Ajouter', label: 'Fiche à ajouter', selected: (cands.find(c => titleKey(c.title) === titleKey(g.title)) || {}).url,
    options: cands.map(c => ({ value: c.url, label: `${c.title} (${c.source}) · ${plural(c.chapters.length, 'chapitre', 'chapitres')}` })),
  });
  if (!r.ok) return;
  try { await post(`/api/groups/${g.id}/members`, { url: r.value }); await afterGroupChange(); }
  catch (err) { await ask({ title: 'Impossible d’ajouter', text: err.message, ok: 'Fermer', info: true }); }
}
async function removeMember(g, m) {
  const r = await ask({ title: 'Retirer cette fiche ?', text: `La fiche ${m.source} quitte le groupe et redevient indépendante. Aucun fichier, aucune progression et aucune tâche n’est supprimé.`, ok: 'Retirer' });
  if (!r.ok) return;
  try { await api(`/api/groups/${g.id}/members?` + new URLSearchParams({ url: m.url }), { method: 'DELETE' }); await afterGroupChange(); }
  catch (err) { await ask({ title: 'Impossible de retirer', text: err.message, ok: 'Fermer', info: true }); }
}
async function unlinkSeries(row) {
  const r = await ask({ title: 'Dissocier les fiches ?', text: 'Les fiches redeviennent indépendantes. Aucun fichier, aucune progression et aucune tâche n’est supprimé.', ok: 'Dissocier' });
  if (!r.ok) return;
  try {
    await api('/api/groups/' + row.group_id, { method: 'DELETE' });
    if (current && current.group && current.id === row.group_id) { await reloadLibrary(); location.hash = seriesLink(current.url); }  // retour à la fiche de la source préférée
    else await afterGroupChange();
  }
  catch (err) { await ask({ title: 'Impossible de dissocier', text: err.message, ok: 'Fermer', info: true }); }
}
// Fiche : lien vers la fiche liée, ou proposition de rassembler / de chercher sur l’autre source.
async function showOtherSource(data) {
  const link = $('#other-source'), join = $('#link-btn'), unlink = $('#unlink-btn');
  link.hidden = join.hidden = unlink.hidden = true; link.onclick = null;
  const box = $('#members'); box.replaceChildren();
  if (data.group) {  // fiche unifiée : liens vers chaque fiche liée + dissociation
    box.append('Fiches liées : ');
    data.members.forEach((m, i) => {
      if (i) box.append(el('span', '·', 'sep'));
      const a = el('a', `${m.source} (${m.chapters})`); a.href = seriesLink(m.url); a.title = 'Ouvrir la fiche de cette source seule'; box.append(a);
      if (data.members.length > 2) {  // à deux fiches, on dissocie le groupe entier
        const x = el('button', 'retirer', 'mini'); x.type = 'button'; x.title = `Retirer la fiche ${m.source} du groupe (rien n’est supprimé)`;
        x.setAttribute('aria-label', `Retirer la fiche ${m.source} du groupe`); x.onclick = () => removeMember(data, m); box.append(x);
      }
    });
    unlink.hidden = false; unlink.onclick = () => unlinkSeries({ group_id: data.id });
    try { if (!libRows.length || Date.now() - libLoadedAt > 60000) { libRows = await api('/api/series'); libLoadedAt = Date.now(); } } catch { /* sans bibliothèque : pas d’ajout proposé */ }
    if (current && current.group && current.id === data.id && addCandidates(data).length) {
      join.textContent = 'Ajouter une fiche…'; join.title = 'Relier une fiche d’une autre source à ce groupe (réversible)'; join.hidden = false; join.onclick = () => addToGroup(data);
    }
    return;
  }
  try {
    if (!libRows.length || Date.now() - libLoadedAt > 60000) { libRows = await api('/api/series'); libLoadedAt = Date.now(); }
  } catch { /* on propose quand même la recherche */ }
  if (!current || current.url !== data.url) return;  // une autre fiche s’est ouverte entre-temps
  if (data.group_id) {
    const names = libRows.filter(r => r.group_id === data.group_id).map(r => r.source);
    link.href = groupLink(data.group_id); link.textContent = 'Fiche unifiée →'; link.title = `Fiche réunissant ${names.length ? names.join(', ') : data.source}`; link.hidden = false;
    unlink.hidden = false; unlink.onclick = () => unlinkSeries(data);
    return;
  }
  const twin = twinOf(data);
  const cands = libRows.filter(r => r.source !== data.source && !r.group_id && r.url !== data.url);
  if (cands.length) {
    join.textContent = twin ? `Rassembler avec ${twin.source}` : 'Rassembler avec une fiche d’une autre source…';
    join.title = 'Relier cette fiche à celle de l’autre source (réversible)'; join.hidden = false;
    join.onclick = () => linkSeries(data, twin, true);
  }
  if (twin) { link.href = seriesLink(twin.url); link.textContent = `Voir ${twin.source} →`; link.title = 'Même titre dans votre bibliothèque'; link.hidden = false; }
  else { link.href = '#/decouvrir'; link.textContent = `Chercher sur ${other}`; link.title = `Lance une recherche de « ${data.title} »`; link.onclick = () => { pendingSearch = data.title; }; link.hidden = false; }
}
function updateResumeBtn() {
  const prog = current && curProgress(), b = $('#resume-btn');
  b.hidden = !prog;
  if (prog) b.textContent = prog.chapter ? `▶ Reprendre · chapitre ${prog.chapter}` : '▶ Reprendre la lecture';
  updateReadProgress(prog);
}
function updateReadProgress(prog) {
  const box = $('#read-progress');
  if (!current) { box.hidden = true; return; }
  const rs = curReadSet(), total = current.chapters.length, read = current.chapters.filter(n => rs[n]).length;
  box.hidden = !prog && !read;
  if (box.hidden) return;
  setText('#rp-label', prog ? (prog.chapter ? `Votre lecture · chapitre ${prog.chapter}, page ${prog.page + 1}` : 'Votre lecture · livre') : 'Votre lecture');
  setText('#rp-count', `${read} ${read > 1 ? 'lus' : 'lu'} sur ${total}`);
  $('#rp-bar').setAttribute('aria-valuemax', total); $('#rp-bar').setAttribute('aria-valuenow', read);
  $('#rp-fill').style.width = (total ? Math.round(read / total * 100) : 0) + '%';
}
// Chapitres ajoutés depuis la dernière visite : proposition de sélection en un clic
let freshList = [];
function renderFresh() {
  const box = $('#fresh-notice'); box.hidden = !freshList.length;
  if (!freshList.length) return;
  const a = freshList[0], z = freshList[freshList.length - 1];
  setText('#fresh-text', `${plural(freshList.length, 'chapitre ajouté', 'chapitres ajoutés')} depuis votre dernière visite (${a === z ? a : a + ' à ' + z}).`);
  setText('#fresh-select', a === z ? `Sélectionner ${a}` : `Sélectionner ${a} à ${z}`);
}
$('#fresh-select').onclick = () => {
  selected.clear(); freshList.forEach(n => selected.add(n)); freshList = [];
  syncChecks(); renderFresh(); setText('#select-hint', 'Chapitres ajoutés sélectionnés.');
};
function resumeReading() {
  const prog = current && curProgress(); if (!prog) return;
  openReader({ kind: prog.kind, name: prog.name, chapter: prog.chapter, title: prog.title || undefined, page: prog.page, url: prog.url }, $('#resume-btn'));
}
$('#resume-btn').onclick = resumeReading;

/* ---------- Préréglages de format (par série, avec repli sur le dernier choix) ---------- */
function applyPrefs(url) {
  const all = S.prefs, p = all[url] || all['*'];
  setText('#prefs-note', p ? (all[url] ? 'Réglages repris de votre dernier téléchargement de cette série.' : 'Réglages repris de votre dernier choix.') : '');
  if (!p) return;
  for (const k of ['lecture', 'format', 'grouping']) { const i = document.querySelector(`input[name=${k}][value="${p[k]}"]`); if (i) i.checked = true; }
  if (p.size >= 1 && p.size <= 1000) $('#size').value = p.size;
}
function savePrefs() {
  if (!current) return;
  const f = formState(), p = { lecture: f.lecture, format: f.format, grouping: f.grouping, size: f.size >= 1 && f.size <= 1000 ? f.size : 10 };
  S.prefs[current.url] = p; S.prefs['*'] = p;
  clearTimeout(savePrefs.t); const url = current.url; savePrefs.t = setTimeout(() => quiet(post('/api/state/prefs', { url, ...p })), 500);
  setText('#prefs-note', 'Réglages mémorisés pour la prochaine fois.');
}

const STATE_LABEL = {
  telecharge: ['Téléchargé', 'st-done'], 'en-cours': ['En cours', 'st-run'], 'en-attente': ['En attente', 'st-wait'],
  erreur: ['Erreur', 'st-err'], interrompu: ['Interrompu', 'st-err'], incertain: ['À vérifier', 'st-warn'], aucun: ['Nouveau', 'st-new'],
};
function stateOf(n) { return (chapterStates[n] || { state: 'aucun' }); }

function renderChapters() {
  const area = $('#chapters');
  area.replaceChildren();
  const frag = document.createDocumentFragment();
  for (const n of current.chapters) frag.append(chapterRow(n));
  area.append(frag);
  renderFilterPills(); applyFilter();
}
function chapterRow(n) {
  const st = stateOf(n);
  const row = el('div', undefined, 'chap');
  row.dataset.n = n; row.dataset.state = st.state;
  const label = el('label');
  const input = el('input'); input.type = 'checkbox'; input.name = 'chapters'; input.value = n; input.checked = selected.has(n);
  input.addEventListener('change', () => { input.checked ? selected.add(n) : selected.delete(n); updateSummary(); });
  label.append(input, el('span', `Chapitre ${n}`));
  const prog = curProgress();
  if (prog && prog.chapter === n) label.append(el('small', `En cours · page ${prog.page + 1}`, 'chap-meta'));
  else if (curReadSet()[n]) { row.dataset.read = '1'; label.append(el('small', 'Lu', 'chap-meta')); }
  if (current.group && current.by_source[n]) {  // disponibilité par source
    const tags = el('span', undefined, 'src-tags');
    for (const src of Object.keys(current.by_source[n])) { const t = el('small', shortOf(src), 'src-tag'); t.title = `Disponible sur ${src}`; tags.append(t); }
    label.append(tags);
  }
  const [txt, cls] = STATE_LABEL[st.state] || ['', ''];
  if (txt) {
    const fm = st.state === 'telecharge' && st.formats && st.formats.length ? ' ' + st.formats.map(f => f.toUpperCase()).join('+') : '';
    const badge = el('small', txt + fm + (current.group && st.state === 'telecharge' && st.source ? ' · ' + shortOf(st.source) : ''), 'state ' + cls); if (st.note) badge.title = st.note;
    label.append(badge);
    if (st.note && st.state !== 'telecharge') label.append(el('small', st.note, 'sr'));
  }
  const tools = el('span', undefined, 'chap-tools');
  const local = st.book || st.state === 'telecharge' || st.state === 'incertain';
  const pv = previewOf(n), canPreview = !!pv;
  if (local || canPreview) {
    const b = el('button', local ? 'Lire' : 'Aperçu', 'mini'); b.type = 'button';
    b.setAttribute('aria-label', `${local ? 'Lire' : 'Aperçu du'} chapitre ${n}`);
    b.addEventListener('click', () => openReader(st.book ? { kind: 'book', name: st.book, chapter: n, url: st.owner_url } : local ? { kind: 'images', name: n, chapter: n, url: st.owner_url } : { kind: 'preview', name: n, chapter: n, url: pv ? pv.url : undefined }, b));
    tools.append(b);
  }
  if (current.urls && current.urls[n]) {
    const a = el('a', '↗', 'mini linkbtn'); a.href = current.urls[n]; a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.title = 'Ouvrir le chapitre sur le site source'; a.setAttribute('aria-label', `Chapitre ${n} sur le site source`);
    tools.append(a);
  }
  row.append(label, tools);
  return row;
}

function matchesState(n, mode) {
  const s = stateOf(n).state;
  if (mode === 'new') return s === 'aucun';
  if (mode === 'done') return s === 'telecharge';
  if (mode === 'check') return ['erreur', 'interrompu', 'incertain'].includes(s);
  return true;
}
function visibleChapters() { return $$('#chapters .chap:not([hidden])').map(l => l.dataset.n); }
let stateFilter = 'all';
function renderFilterPills() {
  if (!current) return;
  const counts = { all: current.chapters.length, new: 0, done: 0, check: 0 };
  for (const n of current.chapters) {
    const st = stateOf(n).state;
    if (st === 'aucun') counts.new++; else if (st === 'telecharge') counts.done++; else if (['erreur', 'interrompu', 'incertain'].includes(st)) counts.check++;
  }
  const box = $('#state-pills'); box.replaceChildren();
  for (const [k, label] of [['all', 'Tous'], ['new', 'Nouveaux'], ['done', 'Téléchargés'], ['check', 'À vérifier']]) {
    const b = el('button', undefined, 'pill'); b.type = 'button'; b.setAttribute('aria-pressed', String(stateFilter === k));
    b.append(label, el('span', String(counts[k]), 'pill-n'));
    b.onclick = () => { stateFilter = k; renderFilterPills(); applyFilter(); };
    box.append(b);
  }
  setText('#stat-total', String(counts.all)); setText('#stat-done', String(counts.done)); setText('#stat-new', String(counts.new)); setText('#stat-check', String(counts.check));
  setText('#sel-new', `Nouveaux (${counts.new})`);
}
function applyFilter() {
  const text = $('#filter').value.trim().replace(',', '.'), mode = stateFilter;
  let shown = 0;
  for (const l of $$('#chapters .chap')) {
    const ok = (!text || l.dataset.n.startsWith(text) || l.dataset.n === text) && matchesState(l.dataset.n, mode);
    l.hidden = !ok; if (ok) shown++;
  }
  const none = $('#chapters .none');
  if (!shown && !none) $('#chapters').append(el('p', 'Aucun chapitre ne correspond à ce filtre.', 'muted none'));
  if (shown && none) none.remove();
  setText('#chap-count', text || mode !== 'all' ? `${shown} affichés sur ${current.chapters.length}` : plural(current.chapters.length, 'chapitre', 'chapitres'));
}
$('#filter').addEventListener('input', applyFilter);

function syncChecks() { for (const i of $$('#chapters input')) i.checked = selected.has(i.value); updateSummary(); }
$('#sel-all').onclick = () => { visibleChapters().forEach(n => selected.add(n)); syncChecks(); };
$('#sel-none').onclick = () => { selected.clear(); syncChecks(); };
$('#sel-new').onclick = () => {
  selected.clear();
  const fresh = current.chapters.filter(n => stateOf(n).state === 'aucun');
  fresh.forEach(n => selected.add(n)); syncChecks();
  setText('#select-hint', fresh.length ? `${plural(fresh.length, 'nouveau chapitre sélectionné', 'nouveaux chapitres sélectionnés')}. Les chapitres « à vérifier » ne sont pas inclus.` : 'Aucun nouveau chapitre : tout est déjà téléchargé ou à vérifier.');
};

// Plages : "1-20", "1-5, 8, 12.5" (« – » accepté)
function parseRange(text) {
  const parts = text.replace(/[–—]/g, '-').replace(/;/g, ',').split(',').map(x => x.trim()).filter(Boolean);
  if (!parts.length) throw Error('Saisissez une plage, par exemple 1-20.');
  return parts.map(p => {
    const m = p.replace(/\s+/g, '').match(/^(\d+(?:[.,]\d+)?)(?:-(\d+(?:[.,]\d+)?))?$/);
    if (!m) throw Error(`« ${p} » n’est pas valide. Exemples : 1-20 ou 5, 8, 12.5`);
    const a = num(m[1].replace(',', '.')), b = m[2] ? num(m[2].replace(',', '.')) : a;
    if (b < a) throw Error(`La plage ${p} est à l’envers.`);
    return [a, b];
  });
}
function applyRange() {
  try {
    const ranges = parseRange($('#range').value);
    const hit = current.chapters.filter(n => ranges.some(([a, b]) => num(n) >= a && num(n) <= b));
    if (!hit.length) { setText('#select-hint', 'Aucun chapitre disponible dans cette plage.'); return; }
    hit.forEach(n => selected.add(n)); syncChecks();
    setText('#select-hint', `${plural(hit.length, 'chapitre ajouté', 'chapitres ajoutés')} à la sélection.`);
  } catch (e) { setText('#select-hint', e.message); }
}
$('#range-apply').onclick = applyRange;
$('#range').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); applyRange(); } });

/* ---------- Résumé avant lancement ---------- */
function describeChapters(list) {
  const order = new Map(current.chapters.map((n, i) => [n, i]));
  const sorted = [...list].sort((a, b) => order.get(a) - order.get(b));
  const runs = [];
  for (const n of sorted) {
    const last = runs[runs.length - 1];
    if (last && order.get(n) === order.get(last[1]) + 1) last[1] = n; else runs.push([n, n]);
  }
  const txt = runs.slice(0, 4).map(([a, b]) => a === b ? a : `${a} à ${b}`).join(', ') + (runs.length > 4 ? ` … (${runs.length} plages)` : '');
  return (list.length === 1 ? 'chapitre ' : 'chapitres ') + txt;
}
const val = name => (document.querySelector(`input[name=${name}]:checked`) || {}).value;
function formState() {
  const grouping = val('grouping'), size = Math.floor(num($('#size').value));
  return { grouping, size, format: val('format'), lecture: val('lecture') };
}
// Fiche unifiée : répartition des chapitres sélectionnés entre les sources (même règle que le serveur, qui fait foi).
function planGroup(list) {
  const order = [current.preferred, ...current.members.map(m => m.url).filter(u => u !== current.preferred)];
  const srcOf = Object.fromEntries(current.members.map(m => [m.url, m.source]));
  const lists = Object.fromEntries(current.members.map(m => [m.url, new Set(m.chapter_list)]));
  const redo = $('#redo').checked, plan = {}, skipped = [];
  for (const ch of list) {
    const st = stateOf(ch);
    if (st.state === 'en-cours' || st.state === 'en-attente') { skipped.push([ch, 'déjà dans une tâche active']); continue; }
    let cands = order.filter(u => lists[u].has(ch));
    if (st.state === 'telecharge') {
      if (!redo) { skipped.push([ch, `déjà téléchargé (${shortOf(st.source)})`]); continue; }
      cands = cands.filter(u => (st.per_source || {})[srcOf[u]] !== 'telecharge');
      if (!cands.length) { skipped.push([ch, 'déjà téléchargé, aucune autre source']); continue; }
    }
    (plan[cands[0]] = plan[cands[0]] || []).push(ch);
  }
  return { plan, skipped, order, srcOf };
}
function planText(gp) {
  const bits = [];
  for (const u of gp.order) if (gp.plan[u]) bits.push(`${plural(gp.plan[u].length, 'chapitre', 'chapitres')} depuis ${gp.srcOf[u]}${u !== gp.order[0] ? ' (repli)' : ''}`);
  if (gp.skipped.length) bits.push(`${plural(gp.skipped.length, 'chapitre ignoré', 'chapitres ignorés')} (${[...new Set(gp.skipped.map(x => x[1]))].join(' ; ')})`);
  return bits.join(' · ') || 'Rien à télécharger.';
}
function renderPrefSource() {
  const field = $('#pref-field'); field.hidden = !current.group;
  if (!current.group) return;
  const seg = $('#pref-seg'); seg.replaceChildren();
  const members = [...current.members].sort((x, y) => x.source.localeCompare(y.source));
  seg.className = 'seg c' + members.length;
  for (const m of members) {
    const lab = el('label'); lab.title = plural(m.chapters, 'chapitre', 'chapitres');
    const inp = el('input'); inp.type = 'radio'; inp.name = 'preferred'; inp.value = m.url; inp.checked = m.url === current.preferred;
    inp.onchange = () => choosePreferred(m.url);
    lab.append(inp, m.source); seg.append(lab);
  }
}
async function choosePreferred(url) {
  const target = current; if (!target || !target.group || url === target.preferred) return;
  try {
    await post(`/api/groups/${target.id}/preferred`, { url });
    const d = await api(detailPath(target));
    if (current && sameSeries(current, d)) { const keep = new Set(selected); showSeries(d); keep.forEach(n => d.chapters.includes(n) && selected.add(n)); syncChecks(); }
  } catch (err) { setText('#job-status', err.message); renderPrefSource(); }
}
function updateSummary() {
  if (!current) return;
  const n = selected.size, gp = current.group ? planGroup([...selected]) : null;
  const m = gp ? Object.values(gp.plan).reduce((t, l) => t + l.length, 0) : n;  // chapitres réellement à télécharger
  $('#launch').textContent = !n ? 'Lancer le téléchargement' : m ? `Lancer le téléchargement (${plural(m, 'chapitre', 'chapitres')})` : 'Aucun chapitre à télécharger';
  $('#redo-row').hidden = !(gp && [...selected].some(c => stateOf(c).state === 'telecharge'));
  setText('#selected-count', n ? `${plural(n, 'chapitre sélectionné', 'chapitres sélectionnés')} : ${describeChapters([...selected])}.` : 'Aucun chapitre sélectionné. Cochez des chapitres dans la liste.');
  const lots = val('grouping') === 'lots';
  $('#size').disabled = !lots; $('.lot-size').hidden = !lots;
  const f = formState();
  const warn = $('#summary-warn'); warn.textContent = '';
  const planEl = $('#summary-plan'); planEl.hidden = !gp || !n; planEl.textContent = gp && n ? planText(gp) : '';
  if (!n) { setText('#summary', 'Sélectionnez au moins un chapitre pour voir le résumé.'); return; }
  const k = gp ? Object.keys(gp.plan).length : 1;
  let group;
  if (!m) group = 'aucun fichier';
  else if (f.grouping === 'chapitre') group = plural(m, 'fichier', 'fichiers') + ' (un par chapitre)';
  else if (f.grouping === 'ensemble') group = k > 1 ? `${k} livres (un par source)` : '1 livre';
  else if (!(f.size >= 1 && f.size <= 1000)) { setText('#summary', 'Indiquez un nombre de chapitres par livre entre 1 et 1000.'); warn.textContent = 'Le regroupement par livres n’est pas valide.'; return; }
  else if (gp) {
    const books = Object.values(gp.plan).reduce((t, l) => t + Math.ceil(l.length / f.size), 0);
    group = books === 1 ? '1 livre' : `${books} livres de ${f.size} chapitres au plus (par source)`;
  } else {
    const books = Math.ceil(n / f.size), rest = n % f.size;
    group = f.size >= n ? '1 livre' : `${books} livres de ${f.size} chapitres` + (rest ? ` (le dernier : ${plural(rest, 'chapitre', 'chapitres')})` : '');
  }
  const fmt = { cbz: 'CBZ', pdf: 'PDF', 'les-deux': 'CBZ et PDF' }[f.format];
  setText('#summary', `${current.title} · ${describeChapters([...selected])} · ${f.lecture} · ${fmt} · ${group}`);
  const done = [...selected].filter(c => stateOf(c).state === 'telecharge').length;
  const check = [...selected].filter(c => ['incertain', 'erreur', 'interrompu'].includes(stateOf(c).state)).length;
  const bits = [];
  if (done && !gp) bits.push(`${plural(done, 'chapitre sélectionné est déjà téléchargé', 'chapitres sélectionnés sont déjà téléchargés')} : les fichiers existants seront conservés, pas recréés.`);
  if (check) bits.push(`${plural(check, 'chapitre est', 'chapitres sont')} à vérifier (erreur, interruption ou état incertain).`);
  warn.textContent = bits.join(' ');
}
$('#redo').addEventListener('change', updateSummary);
$$('#job-form input[type=radio], #size').forEach(i => i.addEventListener('input', () => { updateSummary(); savePrefs(); }));

$('#job-form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!current) return;
  if (!selected.size) { setText('#job-status', 'Sélectionnez au moins un chapitre.'); return; }
  const f = formState();
  if (f.grouping === 'lots' && !(f.size >= 1 && f.size <= 1000)) { setText('#job-status', 'Nombre de chapitres par livre invalide.'); return; }
  const button = $('#launch'); button.disabled = true; setText('#job-status', 'Envoi…');
  try {
    const base = { chapters: [...selected], format: f.format, lecture: f.lecture, grouping: f.grouping, size: f.grouping === 'lots' ? f.size : null };
    const body = current.group
      ? { ...base, group: current.id, prefer: current.preferred, redo: $('#redo').checked ? [...selected].filter(c => stateOf(c).state === 'telecharge') : [] }
      : { ...base, url: current.url };
    const r = await post('/api/jobs', body);
    setText('#job-status', '');
    await refreshJobs(true);
    const status = $('#job-status');
    const ids = r.ids || [r.id];
    let msg = ids.length > 1 ? `${ids.length} tâches ajoutées (n°${ids.join(', n°')}). ` : `Tâche n°${r.id} ajoutée. `;
    if (r.skipped && r.skipped.length) msg += `${plural(r.skipped.length, 'chapitre ignoré', 'chapitres ignorés')}. `;
    status.replaceChildren(el('span', msg));
    const a = el('a', 'Suivre dans Téléchargements'); a.href = '#/telechargements'; status.append(a);
    refreshCurrentSeries();
  } catch (err) { setText('#job-status', err.message); } finally { button.disabled = false; }
});

async function refreshCurrentSeries() {
  if (!current) return;
  try { const d = await api(detailPath(current)); if (current && sameSeries(current, d)) { current = d; chapterStates = d.states; updateStates(); renderBooks(d.books); updateSummary(); } } catch { /* silencieux : sera retenté */ }
}
function updateStates() {
  for (const l of $$('#chapters .chap')) l.replaceWith(chapterRow(l.dataset.n));
  renderFilterPills(); applyFilter();
}

let refreshStop = false;
async function refreshSeries() {
  if (!current) return;
  const target = current, group = !!target.group;
  const members = group ? target.members : [{ url: target.url, source: target.source }];
  const b = $('#refresh'), cancel = $('#refresh-cancel'), retry = $('#refresh-retry');
  b.disabled = true; retry.hidden = true; cancel.hidden = false; cancel.disabled = false; lastLivePhase = ''; refreshStop = false;
  setText('#refresh-status', 'Ouverture de la série…');
  const before = target.chapters.length; let cooling = false, retryAfter = 0; const problems = [];
  try {
    for (const m of members) {  // une source après l’autre : chacune peut mettre du temps (vérification de sécurité)
      if (refreshStop) break;
      const prefix = group ? `${m.source} : ` : '';
      const st = await runRefresh(m.url, null, { update: s => { setText('#refresh-status', prefix + s.message); announce(s); } });
      if (st.superseded || st.status === 'cancelled') { refreshStop = true; break; }
      if (st.status !== 'done') { problems.push(prefix + failText(st)); retryAfter = Math.max(retryAfter, st.retry_after || 0); }
    }
    if (refreshStop) setText('#refresh-status', 'Attente annulée. La liste précédente est conservée.');
    else {
      if (problems.length < members.length) {  // au moins une liste a été actualisée
        const d = await api(detailPath(target));
        if (current && sameSeries(current, d)) { const keep = new Set(selected); showSeries(d); keep.forEach(n => d.chapters.includes(n) && selected.add(n)); syncChecks(); }
        const diff = d.chapters.length - before;
        const ok = diff > 0 ? `${plural(diff, 'nouveau chapitre trouvé', 'nouveaux chapitres trouvés')}.` : 'Liste à jour, aucun nouveau chapitre.';
        setText('#refresh-status', problems.length ? `${ok} Actualisation impossible : ${problems.join(' · ')} La liste précédente de cette source est conservée.` : ok);
      } else setText('#refresh-status', 'Actualisation impossible : ' + problems.join(' · ') + ' La liste précédente est conservée.');
      if (problems.length) {
        retry.hidden = false; countdown(retry, 'Réessayer', retryAfter);
        if (retryAfter) { cooling = true; setTimeout(() => { b.disabled = false; }, retryAfter * 1000); }
      }
    }
  } catch (err) {
    setText('#refresh-status', 'Actualisation impossible : ' + err.message + ' La liste précédente est conservée.');
    retry.hidden = false; countdown(retry, 'Réessayer', 0);
  } finally { if (!cooling) b.disabled = false; cancel.hidden = true; }
}
$('#refresh').addEventListener('click', refreshSeries);
$('#refresh-retry').addEventListener('click', refreshSeries);
$('#refresh-cancel').addEventListener('click', async e => { e.currentTarget.disabled = true; refreshStop = true; await cancelRefresh(); setText('#refresh-status', 'Annulation…'); });

/* ---------- Livres créés ---------- */
function bookTitle(b) {
  if (b.kind === 'chapitre') return `Chapitre ${b.chapters[0]}`;
  if (b.kind === 'regroupement') return b.chapters.length ? `Livre personnalisé · ${describeChapters(b.chapters)}` : 'Livre personnalisé';
  return b.name;
}
function renderBooks(books) {
  const area = $('#books');
  const nFiles = books.reduce((a, b) => a + b.files.length, 0);
  setText('#books-meta', books.length ? `${plural(nFiles, 'fichier', 'fichiers')} · ${fmtSize(books.reduce((a, b) => a + b.size, 0))}` : '');
  if (!books.length) { empty(area, 'Aucun livre pour le moment', 'Vos fichiers apparaîtront ici après leur création.'); return; }
  area.replaceChildren();
  const sorted = [...books].sort((a, b) => (num(a.chapters[0]) || 0) - (num(b.chapters[0]) || 0) || a.name.localeCompare(b.name));
  for (const b of sorted) {
    const row = el('article', undefined, 'book');
    const info = el('div');
    info.append(el('strong', bookTitle(b)));
    const meta = [b.files.map(f => f.format.toUpperCase()).join(' + '), fmtSize(b.size), fmtDate(b.modified)];
    if (b.source && current.group) meta.unshift(b.source);
    if (b.kind === 'regroupement') meta.push('regroupement personnel, pas un tome officiel');
    info.append(el('small', meta.join(' · '), 'muted'));
    if (b.kind === 'regroupement' && !b.chapters.length) info.append(el('small', 'Chapitres inclus : information indisponible.', 'muted'));
    const links = el('div', undefined, 'book-links');
    const rd = el('button', 'Lire', 'mini'); rd.type = 'button'; rd.setAttribute('aria-label', `Lire ${bookTitle(b)}`);
    rd.addEventListener('click', () => openReader({ kind: 'book', name: b.name, chapter: b.kind === 'chapitre' ? b.chapters[0] : null, title: bookTitle(b), url: b.url }, rd)); links.append(rd);
    for (const f of b.files) {
      const q = new URLSearchParams({ url: b.url || current.url, name: f.name });
      const dl = el('a', `Télécharger ${f.format.toUpperCase()} (${fmtSize(f.size)})`, 'linkbtn'); dl.href = '/api/books/download?' + q; links.append(dl);
      if (f.format === 'pdf') { const q2 = new URLSearchParams({ url: b.url || current.url, name: f.name, inline: 'true' }); const o = el('a', 'Ouvrir le PDF', 'linkbtn'); o.href = '/api/books/download?' + q2; o.target = '_blank'; o.rel = 'noopener'; links.append(o); }
    }
    row.append(info, links); area.append(row);
  }
}

/* ---------- File de téléchargements ---------- */
const STATUS = {
  'en attente': ['En attente', 'st-wait'], 'en cours': ['En cours', 'st-run'], 'terminé': ['Terminée', 'st-done'],
  interrompu: ['Interrompue', 'st-err'], 'annulé': ['Annulée', 'st-warn'], erreur: ['Erreur', 'st-err'],
};
let lastJobs = '', lastRows = [];
const openDetails = new Set();
const etaSamples = new Map();
function etaText(row, frac) {
  const now = Date.now(); let s = etaSamples.get(row.id);
  if (!s) { etaSamples.set(row.id, { t: now, f: frac }); return ''; }
  if (frac < s.f) { etaSamples.set(row.id, { t: now, f: frac }); return ''; }
  const dt = (now - s.t) / 1000, df = frac - s.f;
  if (dt < 8 || df < 0.02) return '';
  return ` · ≈ ${fmtDuration((1 - frac) * dt / df)} restantes`;
}

function jobSummary(row) {
  const ch = row.selection.split(',');
  const grouping = row.grouping === 'chapitre' ? 'un fichier par chapitre' : row.grouping === 'ensemble' ? 'un seul livre' : `livres de ${row.size} chapitres`;
  const fmt = { cbz: 'CBZ', pdf: 'PDF', 'les-deux': 'CBZ et PDF' }[row.format] || row.format;
  const range = ch.length > 3 ? `${plural(ch.length, 'chapitre', 'chapitres')} (${ch[0]} à ${ch[ch.length - 1]})` : `chapitre${ch.length > 1 ? 's' : ''} ${ch.join(', ')}`;
  return `${range} · ${row.lecture} · ${fmt} · ${grouping}`;
}
function lastError(row) {
  const lines = (row.detail || '').split('\n').filter(Boolean);
  const l = [...lines].reverse().find(x => /erreur|impossible|bloqu|403/i.test(x));
  return l ? l.trim() : '';
}
function progressNode(row) {
  const p = row.progress || {};
  const box = el('div', undefined, 'prog');
  if (row.status === 'en cours') {
    const bar = el('progress'); bar.max = 100;
    let text = 'Préparation…';
    if (p.started) {
      const total = row.chapter_count;
      text = `Chapitre ${p.chapter} (${Math.min(p.started, total)} sur ${total})` + (p.image ? ` · image ${p.image}/${p.images}` : '');
      const frac = (p.started - 1 + (p.image && p.images ? p.image / p.images : 0)) / total;
      bar.value = Math.min(99, Math.round(frac * 100));
      bar.setAttribute('aria-label', `Progression estimée : ${bar.value} %`);
      box.append(bar, el('span', `${text} · environ ${bar.value} %${etaText(row, frac)}`, 'muted'));
    } else { bar.setAttribute('aria-label', 'Progression inconnue'); box.append(bar, el('span', text, 'muted')); }
  } else if (row.status === 'en attente') box.append(el('span', 'Dans la file, démarrera après les tâches précédentes.', 'muted'));
  else if (row.status === 'terminé') box.append(el('span', `${plural(row.chapter_count, 'chapitre traité', 'chapitres traités')}.`, 'muted'));
  else if (row.status === 'interrompu' || row.status === 'annulé') box.append(el('span', 'Les images déjà enregistrées sont conservées. Aucun livre incomplet n’a été créé pour la suite.' , 'muted'));
  else if (row.status === 'erreur') { const e = lastError(row); const m = el('span', 'La tâche ne s’est pas terminée correctement' + (e ? ' : ' + e : '.') + ' Le livre concerné peut être manquant ou incomplet ; consultez les détails.', 'alert-text'); box.append(m); }
  return box;
}
async function jobAction(path, id) {
  try { await post(`/api/jobs/${id}/${path}`); } catch (e) { setText('#jobs-status', e.message); }
  refreshJobs(true);
}
function renderJobs(rows) {
  const area = $('#jobs');
  const active = rows.filter(r => ['en attente', 'en cours'].includes(r.status)).length;
  const queue = rows.filter(r => ['en attente', 'en cours'].includes(r.status)).sort((a, b) => a.id - b.id);
  for (const id of [...etaSamples.keys()]) if (!queue.some(r => r.id === id && r.status === 'en cours')) etaSamples.delete(id);
  activeJobs = active; renderTitle();
  const badge = $('#active-badge'); badge.hidden = !active; badge.textContent = active; badge.title = plural(active, 'tâche active', 'tâches actives');
  if (!rows.length) { empty(area, 'Tout est calme', 'Les tâches apparaîtront ici dès que vous lancerez un téléchargement.', { text: 'Choisir une série', href: '#/bibliotheque' }); return; }
  area.replaceChildren();
  for (const row of rows) {
    const d = el('article', undefined, 'job');
    const head = el('div', undefined, 'job-head');
    const t = el('div'); const h = el('h2'); const a = el('a', row.title); a.href = seriesLink(row.url); h.append(a);
    t.append(h, el('span', row.source, 'source-tag'));
    const [lab, cls] = STATUS[row.status] || [row.status, ''];
    const right = el('div'); right.append(el('span', lab, 'state ' + cls));
    const qi = queue.indexOf(row);
    if (qi >= 0 && queue.length > 1) right.append(el('span', `File : ${qi + 1} sur ${queue.length}`, 'queue-pos'));
    head.append(t, right);
    d.append(head, el('p', `Tâche n°${row.id} · ${jobSummary(row)}`, 'muted'));
    const mates = row.batch ? rows.filter(r => r.batch === row.batch && r.id !== row.id).map(r => `n°${r.id}`) : [];
    if (mates.length) d.append(el('p', `Lancée avec la tâche ${mates.join(', ')} (même série, plusieurs sources).`, 'muted'));
    d.append(progressNode(row));
    const actions = el('div', undefined, 'actions');
    if (['en attente', 'en cours'].includes(row.status)) { const b = el('button', 'Annuler', 'secondary'); b.type = 'button'; b.title = 'Les images déjà enregistrées sont conservées.'; b.onclick = () => jobAction('cancel', row.id); actions.append(b); }
    if (['interrompu', 'annulé'].includes(row.status)) { const b = el('button', 'Reprendre'); b.type = 'button'; b.onclick = () => jobAction('retry', row.id); actions.append(b); }
    if (row.status === 'erreur') { const b = el('button', 'Réessayer'); b.type = 'button'; b.onclick = () => jobAction('retry', row.id); actions.append(b); }
    if (row.status === 'terminé') { const l = el('a', 'Voir les livres', 'linkbtn'); l.href = seriesLink(row.url); actions.append(l); }
    if (actions.children.length) d.append(actions);
    if (row.detail) {
      const det = el('details'); det.append(el('summary', 'Détails techniques'), el('pre', row.detail));
      det.open = openDetails.has(row.id);
      det.addEventListener('toggle', () => det.open ? openDetails.add(row.id) : openDetails.delete(row.id));
      d.append(det);
    }
    area.append(d);
  }
}
async function refreshJobs(force) {
  try {
    const rows = await api('/api/jobs');
    setText('#jobs-status', '');
    const sig = JSON.stringify(rows);
    if (sig === lastJobs && !force) return;
    const hadActive = lastRows.some(r => ['en attente', 'en cours'].includes(r.status));
    const finished = lastRows.length ? rows.filter(r => { const o = lastRows.find(x => x.id === r.id); return o && o.status !== r.status && ['terminé', 'erreur', 'interrompu'].includes(r.status); }) : [];
    const justFinished = finished.length > 0;
    for (const r of finished.filter(r => r.status !== 'interrompu')) notifyDone(r);
    lastJobs = sig; lastRows = rows;
    renderJobs(rows);
    if ((hadActive || justFinished) && current) refreshCurrentSeries();
  } catch (err) { setText('#jobs-status', 'Impossible d’actualiser la file : ' + err.message); }
}
setInterval(() => { if (!document.hidden) refreshJobs(false); }, 3000);

function notifyDone(row) {
  if (!document.hidden) return;
  attention = true; renderTitle();
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  const ok = row.status === 'terminé';
  try { new Notification(ok ? 'Téléchargement terminé' : 'Téléchargement en erreur', { body: `${row.title} · ${jobSummary(row)}` }); } catch { /* notification refusée */ }
}
function notifUi() {
  const supported = 'Notification' in window, perm = supported ? Notification.permission : 'denied';
  $('#notif-btn').hidden = !supported || perm !== 'default';
  setText('#notif-state', !supported ? '' : perm === 'granted' ? 'Notifications activées : vous serez prévenu quand une tâche se termine.' : perm === 'denied' ? 'Notifications bloquées par le navigateur.' : '');
}
$('#notif-btn').onclick = async () => { try { await Notification.requestPermission(); } catch { /* ignoré */ } notifUi(); };
notifUi();

Promise.all([loadState(), loadSources()]).then(() => {
  applyTheme(S.settings.theme || 'auto');
  $('#lib-sort').value = S.settings.sort || 'recent';
  go();
  refreshJobs(true);
});

/* ---------- Visionneuse ---------- */
const reader = { dlg: $('#reader'), info: null, req: null, page: 0, opener: null };
const rq = (path, req, extra) => `/api/reader/${path}?` + new URLSearchParams({ url: req.url || current.url, kind: req.kind, name: req.name, ...extra });

async function openReader(req, opener) {
  reader.opener = opener || null; reader.req = req; reader.page = req.page || 0;
  if (!reader.dlg.open) reader.dlg.showModal();
  $('#reader-body').replaceChildren();
  setText('#reader-note', 'Chargement…'); $('#reader-pager').hidden = true;
  const chap = req.chapter;
  setText('#reader-title', req.title || (chap ? `${current.title} · chapitre ${chap}` : current.title));
  setText('#reader-sub', { book: 'Livre téléchargé', images: 'Images enregistrées', preview: 'Aperçu en ligne (non téléchargé)' }[req.kind]);
  const a = $('#rd-source'); const src = chap && current.urls && current.urls[chap];
  a.hidden = !src; if (src) a.href = src;
  const idx = chap ? current.chapters.indexOf(chap) : -1;
  for (const [id, d] of [['#rd-prev', -1], ['#rd-next', 1]]) {
    const b = $(id), n = idx >= 0 && req.kind !== 'book' ? current.chapters[idx + d] : null;
    b.hidden = idx < 0 || req.kind === 'book'; b.disabled = !n;
    b.onclick = () => n && openReader(nextRequest(n, req.kind), b);
  }
  try {
    const info = await api(rq('info', req));
    if (reader.req !== req) return;
    reader.info = info;
    if (info.source_url && !src) { a.href = info.source_url; a.hidden = false; }
    const jump = $('#rd-jump'); jump.replaceChildren(); jump.hidden = !(info.bookmarks && info.bookmarks.length > 1);
    for (const m of info.bookmarks || []) jump.append(new Option(m.title, m.page));
    $('#rd-mode').value = info.rtl ? 'page-rtl' : S.settings.mode || 'scroll';
    setText('#reader-note', info.partial ? 'Images enregistrées : le chapitre peut être incomplet si le téléchargement a été interrompu.' : '');
    renderReader();
    saveProgress(); updateResumeBtn();
    $('#reader-body').focus({ preventScroll: true });
  } catch (err) {
    setText('#reader-note', '');
    const box = el('p', 'Lecture impossible : ' + err.message, 'alert'); box.setAttribute('role', 'alert');
    $('#reader-body').replaceChildren(box);
  }
}
function nextRequest(n, kind) {
  const req = { kind, name: n, chapter: n };
  if (current.group) req.url = kind === 'preview' ? (previewOf(n) || {}).url : stateOf(n).owner_url;
  return req;
}
function pageSrc(i) { return rq('page', reader.req, { i }); }
function renderReader() {
  const info = reader.info, body = $('#reader-body'), mode = $('#rd-mode').value;
  body.replaceChildren(); body.className = 'reader-body';
  if (!info.pages) {
    if (info.pdf) { const f = el('iframe'); f.src = info.pdf; f.title = 'Lecteur PDF'; f.className = 'reader-pdf'; body.append(f); $('#reader-pager').hidden = true; setText('#reader-note', 'Ce livre existe seulement en PDF : lecteur du navigateur.'); return; }
    body.append(el('p', 'Aucune page à afficher.', 'muted')); return;
  }
  if (mode === 'scroll') {
    $('#reader-pager').hidden = true; body.classList.add('scroll');
    const target = reader.page || 0, eager = [];
    for (let i = 0; i < info.pages; i++) {
      const img = new Image(); img.loading = i <= target + 1 ? 'eager' : 'lazy'; img.alt = `Page ${i + 1} sur ${info.pages}`; img.dataset.i = i; img.src = pageSrc(i);
      img.addEventListener('error', () => { img.replaceWith(Object.assign(el('p', `Page ${i + 1} : image indisponible.`, 'alert'), {})); });
      if (i <= target) eager.push(new Promise(r => { img.addEventListener('load', r); img.addEventListener('error', r); }));
      body.append(img);
    }
    body.scrollTop = 0;
    if (target > 0) Promise.all(eager).then(() => { if (reader.info === info) { const t = body.querySelector(`img[data-i="${target}"]`); if (t) t.scrollIntoView(); } });
  } else {
    body.classList.add('paged'); if (mode === 'page-rtl') body.classList.add('rtl');
    $('#reader-pager').hidden = false; showPage(Math.min(reader.page || 0, info.pages - 1));
  }
}
function showPage(i) {
  const info = reader.info; if (!info) return;
  reader.page = Math.max(0, Math.min(info.pages - 1, i));
  const body = $('#reader-body'); body.replaceChildren();
  const img = new Image(); img.alt = `Page ${reader.page + 1} sur ${info.pages}`; img.src = pageSrc(reader.page);
  img.addEventListener('error', () => { img.replaceWith(el('p', 'Image indisponible.', 'alert')); });
  body.append(img); body.scrollTop = 0;
  if (reader.page + 1 < info.pages) new Image().src = pageSrc(reader.page + 1);
  setText('#pg-count', `Page ${reader.page + 1} / ${info.pages}`);
  saveProgress();
  $('#pg-prev').disabled = reader.page === 0; $('#pg-next').disabled = reader.page === info.pages - 1;
}
function step(d) { const rtl = $('#rd-mode').value === 'page-rtl'; showPage(reader.page + (rtl ? -d : d)); }
$('#pg-prev').onclick = () => showPage(reader.page - 1); $('#pg-next').onclick = () => showPage(reader.page + 1);
$('#rd-mode').addEventListener('change', () => { setSetting('mode', $('#rd-mode').value); renderReader(); });
$('#rd-jump').addEventListener('change', e => {
  const p = Number(e.target.value);
  if ($('#rd-mode').value === 'scroll') { const img = $(`#reader-body img[data-i="${p}"]`); img && img.scrollIntoView(); } else showPage(p);
});
$('#reader-close').onclick = () => reader.dlg.close();
reader.dlg.addEventListener('close', () => {
  flushProgress();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  const chap = reader.req && reader.req.chapter, op = reader.opener;
  reader.req = null; $('#reader-body').replaceChildren();
  if (current) { updateResumeBtn(); updateStates(); }
  const target = op && op.isConnected ? op : (chap ? $(`#chapters .chap[data-n="${chap}"] .mini`) : null);
  if (target) target.focus();
});
function chapterNav(d) { const b = $(d < 0 ? '#rd-prev' : '#rd-next'); if (!b.hidden && !b.disabled) b.click(); }
function toggleFull() {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else if (reader.dlg.requestFullscreen) reader.dlg.requestFullscreen().catch(() => {});
}
$('#rd-full').onclick = toggleFull;
reader.dlg.addEventListener('keydown', e => {
  if (/^(SELECT|INPUT|TEXTAREA)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
  const paged = !$('#reader-pager').hidden, k = e.key;
  if (paged && k === 'ArrowRight') step(1);
  else if (paged && k === 'ArrowLeft') step(-1);
  else if (paged && k === ' ' && e.target.tagName !== 'BUTTON') showPage(reader.page + (e.shiftKey ? -1 : 1));
  else if (paged && k === 'Home') showPage(0);
  else if (paged && k === 'End') showPage(reader.info.pages - 1);
  else if (k === 'n' || k === 'N') chapterNav(1);
  else if (k === 'p' || k === 'P') chapterNav(-1);
  else if (k === 'f' || k === 'F') toggleFull();
  else return;
  e.preventDefault();
});
// Défilement : mémoriser la page visible ; mode page : balayage tactile
let scrollTick = false;
$('#reader-body').addEventListener('scroll', () => {
  const b = $('#reader-body'); if (scrollTick || !b.classList.contains('scroll')) return;
  scrollTick = true;
  requestAnimationFrame(() => {
    scrollTick = false;
    const top = b.getBoundingClientRect().top; let idx = 0;
    for (const img of b.querySelectorAll('img[data-i]')) { idx = Number(img.dataset.i); if (img.getBoundingClientRect().bottom > top + 10) break; }
    if (idx !== reader.page) { reader.page = idx; saveProgress(); }
  });
});
let touchX = null;
$('#reader-body').addEventListener('touchstart', e => { touchX = e.touches.length === 1 ? e.touches[0].clientX : null; }, { passive: true });
$('#reader-body').addEventListener('touchend', e => {
  if (touchX === null || $('#reader-pager').hidden) return;
  const dx = e.changedTouches[0].clientX - touchX; touchX = null;
  if (Math.abs(dx) > 60) step(dx < 0 ? 1 : -1);
}, { passive: true });
