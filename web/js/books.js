import { empty } from './components.js';
import { describeChapters } from './download.js';
import { openReader } from './reader.js';
import { app } from './state.js';
import { $, el, fmtDate, fmtSize, num, plural, setText } from './util.js';

/* ---------- Livres créés ---------- */
export function bookTitle(b) {
  if (b.kind === 'chapitre') return `Chapitre ${b.chapters[0]}`;
  if (b.kind === 'regroupement') return b.chapters.length ? `Livre personnalisé · ${describeChapters(b.chapters)}` : 'Livre personnalisé';
  return b.name;
}
export function renderBooks(books) {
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
    if (b.source && app.current.group) meta.unshift(b.source);
    if (b.kind === 'regroupement') meta.push('regroupement personnel, pas un tome officiel');
    info.append(el('small', meta.join(' · '), 'muted'));
    if (b.kind === 'regroupement' && !b.chapters.length) info.append(el('small', 'Chapitres inclus : information indisponible.', 'muted'));
    const links = el('div', undefined, 'book-links');
    const rd = el('button', 'Lire', 'mini'); rd.type = 'button'; rd.setAttribute('aria-label', `Lire ${bookTitle(b)}`);
    rd.addEventListener('click', () => openReader({ kind: 'book', name: b.name, chapter: b.kind === 'chapitre' ? b.chapters[0] : null, title: bookTitle(b), url: b.url }, rd)); links.append(rd);
    for (const f of b.files) {
      const q = new URLSearchParams({ url: b.url || app.current.url, name: f.name });
      const dl = el('a', `Télécharger ${f.format.toUpperCase()} (${fmtSize(f.size)})`, 'linkbtn'); dl.href = '/api/books/download?' + q; links.append(dl);
      if (f.format === 'pdf') { const q2 = new URLSearchParams({ url: b.url || app.current.url, name: f.name, inline: 'true' }); const o = el('a', 'Ouvrir le PDF', 'linkbtn'); o.href = '/api/books/download?' + q2; o.target = '_blank'; o.rel = 'noopener'; links.append(o); }
    }
    row.append(info, links); area.append(row);
  }
}
