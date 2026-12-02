import { SORT_OPTIONS, VIEW_OPTIONS } from '../../lib/labels.js';
import { libraryFilter } from '../../lib/logic.js';
import { progressOf, readSet, seenCount } from '../../lib/store.js';
import { norm } from '../../lib/util.js';
import { groupLink, seriesLink } from '../../state/router.js';

// Une entrée par série ; les fiches reliées par un groupe sont réunies en une seule entrée.
export function libEntries(rows, library) {
  const groups = new Map(), out = [];
  libraryFilter(rows, library).forEach((row, i) => {
    if (!row.group_id) { out.push({ rows: [row], i }); return; }
    let e = groups.get(row.group_id);
    if (!e) { e = { rows: [], i, group: row.group_id, title: row.group_title, preferred: row.group_preferred }; groups.set(row.group_id, e); out.push(e); }
    e.rows.push(row);
  });
  for (const e of out) {
    const primary = (e.group && e.rows.find(r => r.url === e.preferred)) || e.rows[0];
    e.primary = primary; e.title = (e.group && e.title) || primary.title;
    e.normTitle = norm(e.title);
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

export const FILTERS = [
  { key: 'all', label: 'Toutes', test: () => true }, { key: 'new', label: 'Nouveautés', tone: 'hot', test: x => x.fresh > 0 },
  { key: 'reading', label: 'En cours', test: x => !!x.prog }, { key: 'follow', label: 'Suivies', test: x => x.follow },
  { key: 'books', label: 'Avec livres', test: x => x.books > 0 }, { key: 'nobooks', label: 'Sans livre', test: x => !x.books },
];
// Tris (valeurs et libellés : SORT_OPTIONS) ; le réglage `sort` du serveur accepte exactement ces valeurs.
const COMPARE = {
  recent: (a, b) => a.i - b.i,
  az: (a, b) => a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }),
  unread: (a, b) => (b.fresh - a.fresh) || ((b.prog ? b.prog.p.ts : 0) - (a.prog ? a.prog.p.ts : 0)) || a.i - b.i,
  chapters: (a, b) => b.chapters - a.chapters,
};
export const SORTS = SORT_OPTIONS.map(o => ({ ...o, cmp: COMPARE[o.value] }));
export const VIEWS = VIEW_OPTIONS;

export const percentRead = e => e.chapters ? Math.min(100, Math.round(e.read / e.chapters * 100)) : 0;
export const entryLink = e => e.group ? groupLink(e.group) : seriesLink(e.primary.url);
