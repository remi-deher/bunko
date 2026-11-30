import { api } from './api.js';
import { coverEl, empty } from './components.js';
import { loadFollowPanel } from './follow.js';
import { linkSeries } from './groups.js';
import { libraryName } from './libraries.js';
import { libraryFilter } from './logic.js';
import { app, groupLink, on, seriesLink, twinOf } from './state.js';
import { S, progressOf, readSet, seenCount, setSetting } from './store.js';
import { $, $$, el, fmtSize, norm, plural, setText } from './util.js';

export async function ensureLibrary() {
  if (app.libRows.length && Date.now() - app.libLoadedAt < 60000) return;
  try { app.libRows = await api('/api/series'); app.libLoadedAt = Date.now(); } catch { /* sans bibliothèque, les résultats restent utilisables */ }
}

export async function loadSeriesList() {
  setText('#series-status', 'Chargement…');
  try {
    app.libRows = await api('/api/series'); app.libLoadedAt = Date.now();
    setText('#series-status', '');
    renderLibrary();
    loadFollowPanel();
  } catch (err) { setText('#series-status', 'Impossible de charger la bibliothèque : ' + err.message); }
}

// Une entrée par série ; les fiches reliées par un groupe sont réunies en une seule carte.
export function libEntries() {
  const groups = new Map(), out = [];
  libraryFilter(app.libRows, app.library).forEach((row, i) => {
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
    e.follow = e.rows.some(r => r.follow);
    e.read = new Set(e.rows.flatMap(r => Object.keys(readSet(r.url)))).size;
    e.prog = e.rows.map(r => ({ r, p: progressOf(r.url) })).filter(x => x.p).sort((x, y) => y.p.ts - x.p.ts)[0] || null;
  }
  return out;
}

const FILTERS = [
  ['all', 'Toutes', () => true], ['new', 'Nouveautés', x => x.fresh > 0], ['reading', 'En cours', x => !!x.prog],
  ['follow', 'Suivies', x => x.follow], ['books', 'Avec livres', x => x.books > 0], ['nobooks', 'Sans livre', x => !x.books],
];
const VIEWS = ['grid', 'list', 'compact'];
let filter = 'all';
const dismissed = new Set();  // suggestions de rassemblement ignorées pendant cette session

const pct = e => e.chapters ? Math.min(100, Math.round(e.read / e.chapters * 100)) : 0;
const entryLink = e => e.group ? groupLink(e.group) : seriesLink(e.primary.url);
function resume(e) {
  const { r } = e.prog;
  app.pendingResume = e.group ? e.primary.url : r.url; app.pendingTitle = r.title; location.hash = entryLink(e);
}
function resumeButton(e, cls) {
  const b = el('button', e.prog.p.chapter ? `▶ Reprendre · ch. ${e.prog.p.chapter}` : '▶ Reprendre', cls); b.type = 'button';
  b.setAttribute('aria-label', `Reprendre la lecture de ${e.title}`);
  b.onclick = ev => { ev.stopPropagation(); resume(e); };
  return b;
}
function bar(e) { const b = el('div', undefined, 'lib-bar'), i = el('i'); i.style.width = pct(e) + '%'; b.append(i); return b; }

function renderStats(all) {
  const box = $('#lib-stats'), fresh = all.reduce((n, e) => n + e.fresh, 0);
  box.hidden = !all.length; box.replaceChildren();
  for (const [v, l, hot] of [
    [all.length, all.length > 1 ? 'séries' : 'série'], [all.reduce((n, e) => n + e.chapters, 0).toLocaleString('fr-FR'), 'chapitres'],
    [fresh, fresh > 1 ? 'nouveaux chapitres' : 'nouveau chapitre', true], [fmtSize(all.reduce((n, e) => n + e.size, 0)), 'de livres créés'],
  ]) { const t = el('div', undefined, 'lib-stat' + (hot ? ' hot' : '')); t.append(el('b', String(v)), el('span', l)); box.append(t); }
}

function renderResume(all) {
  const list = all.filter(e => e.prog).sort((a, b) => b.prog.p.ts - a.prog.p.ts).slice(0, 12), rail = $('#lib-rail');
  $('#lib-resume').hidden = !list.length; rail.replaceChildren();
  setText('#lib-resume-count', list.length ? `${list.length} en cours` : '');
  for (const e of list) {
    const c = el('article', undefined, 'lib-cont'), meta = el('div', undefined, 'lib-cont-meta');
    const h = el('h3'), a = el('a', e.title); a.href = entryLink(e); h.append(a);
    meta.append(h, el('p', e.chapters ? `${e.read} lu${e.read > 1 ? 's' : ''} sur ${e.chapters}` : 'Chapitres à charger', 'muted'), bar(e), resumeButton(e, 'secondary go'));
    c.append(coverEl({ title: e.title, cover: e.cover }), meta); rail.append(c);
  }
}

function renderChips(all) {
  const box = $('#lib-chips'); box.replaceChildren();
  for (const [k, label, fn] of FILTERS) {
    const b = el('button', label, 'lib-chip'); b.type = 'button'; b.setAttribute('aria-pressed', String(filter === k));
    b.append(el('em', String(all.filter(fn).length)));
    b.onclick = () => { filter = k; renderLibrary(); };
    box.append(b);
  }
}

function renderMerge(all) {
  const box = $('#lib-merge'); box.replaceChildren();
  for (const e of all) {
    if (e.group || dismissed.has(e.primary.url)) continue;
    const twin = twinOf(e.primary); if (!twin) continue;
    const d = el('div', undefined, 'lib-merge'), t = el('span');
    t.append('🔗 ', el('b', e.title), ` existe sur ${e.primary.source} et ${twin.source}. Voulez-vous rassembler ces deux fiches ?`);
    const yes = el('button', 'Rassembler', 'secondary'); yes.type = 'button'; yes.onclick = () => linkSeries(e.primary, twin);
    const no = el('button', 'Ignorer', 'secondary'); no.type = 'button'; no.onclick = () => { dismissed.add(e.primary.url); renderMerge(all); };
    d.append(t, yes, no); box.append(d); return;  // une suggestion à la fois
  }
}

function renderCard(e) {
  const card = el('article', undefined, 'card');
  const wrap = el('div', undefined, 'cvwrap' + (e.rows.length > 1 ? ' stack' : ''));
  const cover = coverEl({ title: e.title, cover: e.cover });
  if (e.fresh > 0) cover.append(el('span', `+${e.fresh}`, 'new-badge'));
  if (e.prog && e.read) { const p = el('span', undefined, 'cprog'), i = el('i'); i.style.width = pct(e) + '%'; p.append(i); cover.append(p); }
  wrap.append(cover);
  if (e.prog) { const over = el('div', undefined, 'over'); over.append(resumeButton(e, 'resume')); wrap.append(over); }
  const info = el('div', undefined, 'card-info');
  const h = el('h2'), a = el('a', e.title); a.href = entryLink(e); h.append(a);
  const tags = el('div', undefined, 'result-tags'); for (const src of e.sources) tags.append(el('span', src, 'source-tag'));
  if (e.follow) tags.append(el('span', '🔔 Suivie', 'source-tag follow-tag'));
  if (app.library === 'all' && app.libraries.length > 1) tags.append(el('span', libraryName(e.primary.library_id), 'source-tag'));
  info.append(h, tags,
    el('p', (e.chapters ? plural(e.chapters, 'chapitre', 'chapitres') : 'Chapitres à charger') + (e.fresh ? ` · ${plural(e.fresh, 'nouveau', 'nouveaux')}` : ''), 'muted'),
    el('p', e.books ? `${plural(e.books, 'livre', 'livres')} · ${fmtSize(e.size)}` : 'Aucun livre créé', 'muted'));
  const prog = el('div', undefined, 'card-prog'); prog.append(bar(e), el('span', `${pct(e)} % lu`, 'muted'));
  card.append(wrap, info, prog);
  return card;
}

export function renderLibrary() {
  const area = $('#series'), all = libEntries(), total = all.length;
  $('#lib-tools').hidden = !total;
  renderStats(all);
  if (!total) {
    setText('#series-count', ''); $('#lib-resume').hidden = true; $('#lib-merge').replaceChildren();
    if (app.libRows.length) empty(area, 'Cette bibliothèque est vide', 'Les séries ajoutées pendant que cette bibliothèque est active y seront rangées.', { text: 'Trouver une série', href: '#/decouvrir' });
    else empty(area, 'Votre bibliothèque est vide', 'Recherchez une série pour commencer.', { text: 'Trouver une série', href: '#/decouvrir' });
    return;
  }
  renderResume(all); renderChips(all); renderMerge(all);
  const view = VIEWS.includes(S.settings.view) ? S.settings.view : 'grid';
  for (const b of $$('#lib-view .seg-btn')) b.setAttribute('aria-pressed', String(b.dataset.view === view));
  area.className = 'cards' + (view === 'grid' ? '' : ' ' + view);
  const q = norm($('#lib-search').value.trim()), fn = FILTERS.find(f => f[0] === filter)[2];
  const items = all.filter(x => fn(x) && (!q || norm(x.title).includes(q)));
  const cmp = {
    recent: (a, b) => a.i - b.i,
    az: (a, b) => a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }),
    unread: (a, b) => (b.fresh - a.fresh) || ((b.prog ? b.prog.p.ts : 0) - (a.prog ? a.prog.p.ts : 0)) || a.i - b.i,
    chapters: (a, b) => b.chapters - a.chapters,
  }[$('#lib-sort').value];
  items.sort(cmp);
  setText('#series-count', items.length === total ? plural(total, 'série enregistrée', 'séries enregistrées') : `${items.length} sur ${plural(total, 'série', 'séries')}`);
  if (!items.length) { empty(area, 'Aucune série ne correspond', 'Modifiez la recherche ou les filtres.', { text: 'Réinitialiser', onclick: () => { $('#lib-search').value = ''; filter = 'all'; renderLibrary(); } }); return; }
  area.replaceChildren(...items.map(renderCard));
}
$('#lib-search').addEventListener('input', renderLibrary);
$('#lib-sort').addEventListener('change', () => { setSetting('sort', $('#lib-sort').value); renderLibrary(); });
$('#lib-view').addEventListener('click', e => {
  const b = e.target.closest('[data-view]'); if (!b) return;
  setSetting('view', b.dataset.view); renderLibrary();
});
// « / » place le curseur dans la recherche de la bibliothèque.
document.addEventListener('keydown', e => {
  if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || $('#view-bibliotheque').hidden) return;
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName)) return;
  e.preventDefault(); $('#lib-search').focus();
});

on('libraries:changed', () => { if (!$('#view-bibliotheque').hidden) renderLibrary(); });
on('library:loaded', () => { if (!$('#view-bibliotheque').hidden) renderLibrary(); });
on('sse:library', () => { app.libLoadedAt = 0; if (!$('#view-bibliotheque').hidden) loadSeriesList(); });
