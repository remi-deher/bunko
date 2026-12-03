// Logique pure de l'interface (sans DOM ni état global) : testée par tests/js/logic.test.mjs.
import { BookKind, Format, VOLUME_BASE } from './contracts.js';
import { num, plural } from './util.js';

// Plages : "1-20", "1-5, 8, 12.5" (« – » accepté) → [[début, fin], …]
export function parseRange(text) {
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

// Un volume (tome entier) est rangé parmi les chapitres de sa série sous VOLUME_BASE + son numéro (le volume 3 est « 10003 »).
// VOLUME_BASE vient du contrat généré depuis bunko/naming.py. Le calcul se fait sur le texte, pas en flottant.
export { VOLUME_BASE };
export const isVolume = n => Number(n) >= VOLUME_BASE;
export function chapterNumber(n) {
  if (!isVolume(n)) return String(n);
  const [whole, fraction] = String(n).split('.');
  return String(Number(whole) - VOLUME_BASE) + (fraction ? '.' + fraction : '');
}
export const chapterName = n => (isVolume(n) ? 'Volume ' : 'Chapitre ') + chapterNumber(n); // « Chapitre 12 », « Volume 3 »
export const lowerName = n => chapterName(n).toLowerCase();

// Sépare les chapitres d'une fiche en volumes (tomes entiers) et chapitres, chacun dans l'ordre de la fiche.
export const splitUnits = list => ({ volumes: list.filter(isVolume), chapters: list.filter(n => !isVolume(n)) });

// Filtre par numéro de la fiche : « 3 » retrouve le chapitre 3, 30, 31… ou le volume 3, 30… (jamais la clé interne 10003).
export const matchesNumber = (n, text) => !text || chapterNumber(n).startsWith(text);

// Mot qui convient à une liste : chapitres seuls, volumes seuls, ou un mélange.
export function unitNoun(list) {
  const volumes = list.filter(isVolume).length;
  if (!volumes) return ['chapitre', 'chapitres'];
  return volumes === list.length ? ['volume', 'volumes'] : ['élément', 'éléments'];
}

// Texte court d'une liste de chapitres et de volumes, regroupés en plages selon l'ordre `chapters` de la fiche :
// « chapitres 1 à 5, 8 », « volumes 1 à 3 », « volumes 1 à 2 et chapitre 375 ». Une plage ne franchit jamais la frontière
// entre volumes et chapitres : chaque type a sa propre phrase.
export function describe(chapters, list) {
  const order = new Map(chapters.map((n, i) => [n, i]));
  const part = (items, one, many) => {
    if (!items.length) return '';
    const sorted = [...items].sort((a, b) => order.get(a) - order.get(b)), runs = [];
    for (const n of sorted) {
      const last = runs[runs.length - 1];
      if (last && order.get(n) === order.get(last[1]) + 1) last[1] = n; else runs.push([n, n]);
    }
    const txt = runs.slice(0, 4).map(([a, b]) => a === b ? chapterNumber(a) : `${chapterNumber(a)} à ${chapterNumber(b)}`).join(', ') + (runs.length > 4 ? ` … (${runs.length} plages)` : '');
    return (items.length === 1 ? one : many) + ' ' + txt;
  };
  const { volumes, chapters: plain } = splitUnits(list);
  return [part(volumes, 'volume', 'volumes'), part(plain, 'chapitre', 'chapitres')].filter(Boolean).join(' et ');
}

// Fiche unifiée : texte de la répartition calculée par le serveur (`POST /api/jobs/plan`, voir useGroupPlan).
// `gp` : { plan: {url: chapitres}, order, skipped: [{ chapter, reason }], srcOf: {url: source} }.
export function planText(gp) {
  const bits = [];
  for (const u of gp.order) if (gp.plan[u]) bits.push(`${plural(gp.plan[u].length, 'chapitre', 'chapitres')} depuis ${gp.srcOf[u]}${u !== gp.order[0] ? ' (repli)' : ''}`);
  if (gp.skipped.length) bits.push(`${plural(gp.skipped.length, 'chapitre ignoré', 'chapitres ignorés')} (${[...new Set(gp.skipped.map(x => x.reason))].join(' ; ')})`);
  return bits.join(' · ') || 'Rien à télécharger.';
}

/* ---------- Suivi automatique ---------- */

// « il y a 5 min », « dans 2 h »… `ts` et `now` en secondes.
export function relTime(ts, now) {
  const d = Math.round(ts - now), a = Math.abs(d);
  const [n, unit] = a < 60 ? [0, ''] : a < 3600 ? [Math.round(a / 60), 'min'] : a < 86400 ? [Math.round(a / 3600), 'h'] : [Math.round(a / 86400), a >= 172800 ? 'jours' : 'jour'];
  if (!n) return d > 0 ? 'dans un instant' : 'à l’instant';
  return d > 0 ? `dans ${n} ${unit}` : `il y a ${n} ${unit}`;
}

// « 23-7 » ↔ [23, 7] ; toute valeur absente ou invalide donne null / ''.
export function splitQuiet(text) {
  const m = /^(\d{1,2})-(\d{1,2})$/.exec(text || '');
  if (!m) return null;
  const a = Number(m[1]), b = Number(m[2]);
  return a > 23 || b > 23 || a === b ? null : [a, b];
}
export const quietValue = (from, to) => from === '' || to === '' ? '' : `${from}-${to}`;

// Phrase d'état d'une fiche (ou d'un groupe de fiches) : `rows` = [{follow, last_check}].
export function followLabel(rows, now) {
  const followed = rows.filter(r => r.follow);
  if (!followed.length) return '';
  const checks = followed.map(r => r.last_check).filter(t => t != null);
  const partial = followed.length < rows.length ? ` (${plural(followed.length, 'source', 'sources')} sur ${rows.length})` : '';
  const last = checks.length === followed.length ? `Dernière vérification ${relTime(Math.min(...checks), now)}.` : 'Pas encore vérifiée.';
  return `Série suivie${partial} · ${last}`;
}

// Résumé du panneau de réglages à partir de GET /api/follow.
export function followSummary(st, now) {
  const n = st.series.length;
  if (!st.settings.enabled) return 'Désactivé';
  if (!n) return 'Aucune série suivie';
  const next = st.next_check == null || st.next_check <= now ? 'bientôt' : relTime(st.next_check, now);
  const failing = st.series.filter(x => x.alert).length;
  return `${plural(n, 'série suivie', 'séries suivies')} · prochaine vérification ${next}` + (failing ? ` · ⚠ ${plural(failing, 'série en échec', 'séries en échec')}` : '');
}

// --- Bibliothèques (plusieurs dossiers de stockage) ---
// Séries de la bibliothèque active ; « all » ou une valeur inconnue ne filtre rien.
export const libraryFilter = (rows, id) => id === 'all' || id == null ? rows : rows.filter(r => r.library_id === id);

// Bibliothèque active : identifiant mémorisé s'il existe encore, sinon « all ». Le réglage est stocké en texte.
export function activeLibraryId(saved, libraries) {
  const id = Number(saved);
  return saved !== undefined && saved !== 'all' && libraries.some(l => l.id === id) ? id : 'all';
}

// Fil d'Ariane d'un chemin absolu : '/data/mangas' → [{ name: '/', path: '/' }, { name: 'data', path: '/data' }, …]
export function pathCrumbs(path) {
  const crumbs = [{ name: '/', path: '/' }];
  let acc = '';
  for (const part of path.split('/').filter(Boolean)) { acc += '/' + part; crumbs.push({ name: part, path: acc }); }
  return crumbs;
}

// Nom proposé pour une bibliothèque d'après son dossier : '/data/Mangas/' → 'Mangas'.
export const folderName = path => path.split('/').filter(Boolean).pop() || '';

// --- Routage par ancre, mode du lecteur et vidage immédiat de la progression ---
export const ROUTES = ['decouvrir', 'bibliotheque', 'serie', 'groupe', 'telechargements', 'parametres'];

export function parseHash(hash) {
  const [name, ...rest] = (hash || '').replace(/^#\/?/, '').split('/');
  const page = ROUTES.includes(name) ? name : 'decouvrir';
  let param = null;
  if (page === 'serie') { try { param = decodeURIComponent(rest.join('/')) || null; } catch { param = null; } }
  if (page === 'groupe') param = Number(rest[0]) || null;
  return { page, param };
}
export const seriesLink = url => '#/serie/' + encodeURIComponent(url);
export const groupLink = id => '#/groupe/' + id;

// Livres de chapitre dont le CBZ n'a qu'une planche : le chapitre est très probablement tronqué.
export const singlePageBooks = books => (books || []).filter(b => b.kind === BookKind.CHAPTER && b.pages === 1);

// Tâches « recréer » : une par fiche d'origine et par format. Dans un groupe, les livres de sources différentes ne partent pas
// ensemble ; le format reprend celui des fichiers existants (rien n'est créé dans un format que le chapitre n'avait pas).
export function rebuildJobs(books, fallbackUrl) {
  const jobs = new Map();
  for (const b of books) {
    const formats = new Set(b.files.map(f => f.format)), format = formats.size > 1 ? Format.BOTH : [...formats][0];
    const url = b.url || fallbackUrl, key = url + '|' + format;
    if (!jobs.has(key)) jobs.set(key, { url, format, chapters: [] });
    jobs.get(key).chapters.push(b.chapters[0]);
  }
  return [...jobs.values()];
}

/* Réglages de lecture effectifs : choix de la lecture en cours, puis de la série, puis réglage général ; à défaut, d'après
   le livre (`rtl`) et l'ancien réglage unique « mode ». */
export function resolveReading(session = {}, series = {}, general = {}, rtl = false) {
  const pick = key => session[key] || series[key] || general[key] || '';
  const mode = general.mode || '';
  const legacy = mode === 'scroll' ? 'vertical' : mode.startsWith('double') ? 'double' : mode ? 'single' : rtl ? 'single' : 'vertical';
  return {
    layout: pick('layout') || legacy,
    direction: pick('direction') || (rtl ? 'rtl' : 'ltr'),
    fit: pick('fit') || 'screen',
    cover: (pick('cover') || 'on') !== 'off',
  };
}

/* Double page (index à partir de 0) : les pages vont par deux, sauf la couverture (si demandée) et les planches larges
   (`wide`), qui restent seules. */
export function spreads(total, cover, wide) {
  const out = [];
  for (let i = 0; i < total;) {
    const solo = (cover && i === 0) || wide?.has(i) || i + 1 >= total || wide?.has(i + 1);
    out.push(solo ? [i] : [i, i + 1]);
    i += solo ? 1 : 2;
  }
  return out;
}
export function spreadPages(page, total, cover, wide) {
  const all = spreads(total, cover, wide);
  return all.find(s => s.includes(page)) || all[all.length - 1] || [0];
}
export const spreadStart = (page, cover, wide) => spreadPages(Math.max(0, page), Math.max(0, page) + 2, cover, wide)[0];
/** Début de la double page suivante (d > 0) ou précédente (d < 0) ; reste sur place aux extrémités. */
export function spreadStep(page, d, total, cover, wide) {
  const all = spreads(total, cover, wide), at = all.findIndex(s => s.includes(page));
  return all[Math.max(0, Math.min(all.length - 1, at + Math.sign(d)))]?.[0] ?? 0;
}

export function shouldFlushProgress(pending, url, rec) {
  if (!pending) return false;
  return pending.url !== url || pending.chapter !== rec.chapter || pending.name !== rec.name || pending.kind !== rec.kind;
}

/* ---------- Textes et filtres partagés ---------- */

// Filtres à pastilles ([{ key, label, test }]) : options avec leur compteur, puis éléments du filtre choisi.
export const filterCounts = (filters, items) => filters.map(f => ({ key: f.key, label: f.label, count: items.filter(f.test).length, ...(f.tone && { tone: f.tone }) }));
export const applyFilter = (filters, key, items) => items.filter((filters.find(f => f.key === key) || filters[0]).test);

// « Titre : 2 nouveaux chapitres (12, 13) » pour l'événement `series.new_chapters` ; au plus trois numéros cités.
export function newChaptersText(d) {
  const n = d.chapters.length, list = n > 3 ? d.chapters.slice(0, 3).join(', ') + '…' : d.chapters.join(', ');
  return `${d.title} : ${plural(n, 'nouveau chapitre', 'nouveaux chapitres')} (${list})`;
}

// « Tâche n°5 ajoutée. » ou « 2 tâches ajoutées (n°5, n°6). », suivi des chapitres ignorés s'il y en a.
export function jobsAddedText(ids, skipped = 0) {
  const added = ids.length > 1 ? `${ids.length} tâches ajoutées (n°${ids.join(', n°')}).` : `Tâche n°${ids[0]} ajoutée.`;
  return skipped ? `${added} ${plural(skipped, 'chapitre ignoré', 'chapitres ignorés')}.` : added;
}
