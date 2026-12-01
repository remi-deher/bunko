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
  ['all', 'Toutes', () => true], ['new', 'Nouveautés', x => x.fresh > 0], ['reading', 'En cours', x => !!x.prog],
  ['follow', 'Suivies', x => x.follow], ['books', 'Avec livres', x => x.books > 0], ['nobooks', 'Sans livre', x => !x.books],
];
export const SORTS = [
  { value: 'recent', label: 'Récemment ajoutées', cmp: (a, b) => a.i - b.i },
  { value: 'az', label: 'Titre A → Z', cmp: (a, b) => a.title.localeCompare(b.title, 'fr', { sensitivity: 'base' }) },
  { value: 'unread', label: 'Non lues / nouveautés', cmp: (a, b) => (b.fresh - a.fresh) || ((b.prog ? b.prog.p.ts : 0) - (a.prog ? a.prog.p.ts : 0)) || a.i - b.i },
  { value: 'chapters', label: 'Plus de chapitres', cmp: (a, b) => b.chapters - a.chapters },
];
export const VIEWS = [{ value: 'grid', label: 'Grille', icon: 'grid' }, { value: 'list', label: 'Liste', icon: 'list' }, { value: 'compact', label: 'Compact', icon: 'compact' }];

export const percentRead = e => e.chapters ? Math.min(100, Math.round(e.read / e.chapters * 100)) : 0;
export const entryLink = e => e.group ? groupLink(e.group) : seriesLink(e.primary.url);
