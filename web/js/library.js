import { api } from './api.js';
import { coverEl, empty } from './components.js';
import { linkSeries } from './groups.js';
import { app, groupLink, seriesLink } from './state.js';
import { progressOf, seenCount, setSetting } from './store.js';
import { $, el, fmtSize, norm, plural, setText, titleKey } from './util.js';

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
  } catch (err) { setText('#series-status', 'Impossible de charger la bibliothèque : ' + err.message); }
}

// Une entrée par série ; les fiches reliées par un groupe sont réunies en une seule carte.
export function libEntries() {
  const groups = new Map(), out = [];
  app.libRows.forEach((row, i) => {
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
export function twinOf(row) {
  const other = app.libRows.filter(r => !r.group_id && r.source !== row.source && titleKey(r.title) === titleKey(row.title));
  return other.length === 1 ? other[0] : null;
}
export function renderLibrary() {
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
      b.onclick = () => { app.pendingResume = e.group ? e.primary.url : r.url; app.pendingTitle = r.title; location.hash = e.group ? groupLink(e.group) : seriesLink(r.url); };
      card.append(b);
    }
    area.append(card);
  }
}
$('#lib-search').addEventListener('input', renderLibrary);
$('#lib-filter').addEventListener('change', renderLibrary);
$('#lib-sort').addEventListener('change', () => { setSetting('sort', $('#lib-sort').value); renderLibrary(); });

export async function reloadLibrary() {
  app.libRows = await api('/api/series'); app.libLoadedAt = Date.now();
  if (!$('#view-bibliotheque').hidden) renderLibrary();
}
