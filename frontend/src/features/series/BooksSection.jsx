import { Section } from '../../components/layout/Page.jsx';
import { Button, EmptyState } from '../../components/ui/index.js';
import { describe } from '../../lib/logic.js';
import { fmtDate, fmtSize, num, plural } from '../../lib/util.js';
import { openReader } from '../reader/reader.js';
import { current } from './store.js';

function bookTitle(b, chapters) {
  if (b.kind === 'chapitre') return `Chapitre ${b.chapters[0]}`;
  if (b.kind === 'regroupement') return b.chapters.length ? `Livre personnalisé · ${describe(chapters, b.chapters)}` : 'Livre personnalisé';
  return b.name;
}

/** Livres créés pour la série : lecture, téléchargement des fichiers. */
export function BooksSection() {
  const cur = current.value, books = cur.books || [];
  const files = books.reduce((a, b) => a + b.files.length, 0);
  const sorted = [...books].sort((a, b) => (num(a.chapters[0]) || 0) - (num(b.chapters[0]) || 0) || a.name.localeCompare(b.name));
  return (
    <Section id="h-books" title="Livres créés" meta={books.length ? `${plural(files, 'fichier', 'fichiers')} · ${fmtSize(books.reduce((a, b) => a + b.size, 0))}` : null}>
      <div class="books">
        {!books.length && <EmptyState title="Aucun livre pour le moment">Vos fichiers apparaîtront ici après leur création.</EmptyState>}
        {sorted.map(b => {
          const title = bookTitle(b, cur.chapters);
          const meta = [b.files.map(f => f.format.toUpperCase()).join(' + '), fmtSize(b.size), fmtDate(b.modified)];
          if (b.source && cur.group) meta.unshift(b.source);
          if (b.kind === 'regroupement') meta.push('regroupement personnel, pas un tome officiel');
          const q = extra => '/api/books/download?' + new URLSearchParams({ url: b.url || cur.url, ...extra });
          return (
            <article key={b.name + (b.url || '')} class="book">
              <div class="book__info">
                <strong>{title}</strong>
                <small>{meta.join(' · ')}</small>
                {b.kind === 'regroupement' && !b.chapters.length && <small>Chapitres inclus : information indisponible.</small>}
              </div>
              <div class="book__links">
                <Button size="sm" aria-label={`Lire ${title}`} onClick={e => openReader({ kind: 'book', name: b.name, chapter: b.kind === 'chapitre' ? b.chapters[0] : null, title, url: b.url }, e.currentTarget)}>Lire</Button>
                {b.files.map(f => [
                  <Button key={f.name} variant="secondary" size="sm" href={q({ name: f.name })}>Télécharger {f.format.toUpperCase()} ({fmtSize(f.size)})</Button>,
                  f.format === 'pdf' && <Button key={f.name + ':pdf'} variant="secondary" size="sm" href={q({ name: f.name, inline: 'true' })} target="_blank" rel="noopener">Ouvrir le PDF</Button>,
                ])}
              </div>
            </article>
          );
        })}
      </div>
    </Section>
  );
}
