import { useState } from 'preact/hooks';
import { Section } from '../../components/layout/Page.jsx';
import { Alert, Button, EmptyState, StatusText, ask } from '../../components/ui/index.js';
import { post } from '../../lib/api.js';
import { BookKind, Format, Grouping, JOB_DEFAULTS, ReadKind } from '../../lib/contracts.js';
import { chapterName, describe, rebuildJobs, singlePageBooks } from '../../lib/logic.js';
import { S } from '../../lib/store.js';
import { fmtDate, fmtSize, num, plural } from '../../lib/util.js';
import { openReader } from '../reader/reader.js';
import { current, notifyJobsChanged, reloadCurrent } from './store.js';

function bookTitle(b, chapters) {
  if (b.kind === BookKind.CHAPTER) return chapterName(b.chapters[0]);
  if (b.kind === BookKind.GROUPED) return b.chapters.length ? `Livre personnalisé · ${describe(chapters, b.chapters)}` : 'Livre personnalisé';
  return b.name;
}

/** Recrée des livres à une seule planche : une tâche par fiche et par format, qui remplace le fichier existant. */
async function recreate(books, cur, setStatus) {
  const jobs = rebuildJobs(books, cur.url), many = books.length > 1;
  const r = await ask({
    title: many ? `Recréer ces ${books.length} livres ?` : 'Recréer ce livre ?', ok: 'Recréer',
    text: `${many ? 'Les livres actuels seront remplacés par de nouveaux, refaits' : 'Le livre actuel sera remplacé par un nouveau, refait'} depuis la source : les planches manquantes sont retéléchargées. Le sens de lecture est celui de votre dernier téléchargement de la série.`,
  });
  if (!r.ok) return;
  setStatus('Envoi…');
  try {
    const ids = [];
    for (const j of jobs) {
      const prefs = S.prefs[j.url] || S.prefs['*'] || {};
      const res = await post('/api/jobs', { url: j.url, chapters: j.chapters, format: j.format, lecture: prefs.lecture || JOB_DEFAULTS.lecture, grouping: Grouping.CHAPTER, replace: true });
      ids.push(res.id);
    }
    setStatus(<>{plural(ids.length, 'Tâche ajoutée', 'Tâches ajoutées')} (n°{ids.join(', n°')}). <a href="#/telechargements">Suivre dans Téléchargements</a></>);
    notifyJobsChanged(); reloadCurrent();
  } catch (err) { setStatus(err.message); }
}

/** Livres créés pour la série : lecture, téléchargement des fichiers. */
export function BooksSection() {
  const cur = current.value, books = cur.books || [];
  const [status, setStatus] = useState(null);
  const weak = singlePageBooks(books);
  const files = books.reduce((a, b) => a + b.files.length, 0);
  const sorted = [...books].sort((a, b) => (num(a.chapters[0]) || 0) - (num(b.chapters[0]) || 0) || a.name.localeCompare(b.name));
  return (
    <Section id="h-books" title="Livres créés" meta={books.length ? `${plural(files, 'fichier', 'fichiers')} · ${fmtSize(books.reduce((a, b) => a + b.size, 0))}` : null}>
      {weak.length > 0 && (
        <Alert tone="warning" action={<Button size="sm" onClick={() => recreate(weak, cur, setStatus)}>{weak.length > 1 ? `Recréer ces ${weak.length} livres` : 'Recréer ce livre'}</Button>}>
          {plural(weak.length, 'livre n’a qu’une seule page', 'livres n’ont qu’une seule page')} : {weak.length > 1 ? 'ces chapitres sont' : 'ce chapitre est'} probablement incomplet{weak.length > 1 ? 's' : ''} (anciens téléchargements Mangas Origines en lecture « page par page »). Un chapitre vraiment très court reste possible : vérifiez-le avant de le recréer.
        </Alert>
      )}
      <StatusText>{status}</StatusText>
      <div class="books">
        {!books.length && <EmptyState title="Aucun livre pour le moment">Vos fichiers apparaîtront ici après leur création.</EmptyState>}
        {sorted.map(b => {
          const title = bookTitle(b, cur.chapters);
          const meta = [b.files.map(f => f.format.toUpperCase()).join(' + '), fmtSize(b.size), fmtDate(b.modified)];
          if (b.source && cur.group) meta.unshift(b.source);
          if (b.kind === BookKind.GROUPED) meta.push('regroupement personnel, pas un tome officiel');
          const q = extra => '/api/books/download?' + new URLSearchParams({ url: b.url || cur.url, ...extra });
          return (
            <article key={b.name + (b.url || '')} class="book">
              <div class="book__info">
                <strong>{title}</strong>
                <small>{meta.join(' · ')}</small>
                {b.kind === BookKind.GROUPED && !b.chapters.length && <small>Chapitres inclus : information indisponible.</small>}
                {weak.includes(b) && <small class="book__warn">Une seule page : chapitre probablement incomplet.</small>}
              </div>
              <div class="book__links">
                {weak.includes(b) && <Button variant="secondary" size="sm" aria-label={`Recréer ${title}`} onClick={() => recreate([b], cur, setStatus)}>Recréer</Button>}
                <Button size="sm" aria-label={`Lire ${title}`} onClick={e => openReader({ kind: ReadKind.BOOK, name: b.name, chapter: b.kind === BookKind.CHAPTER ? b.chapters[0] : null, title, url: b.url }, e.currentTarget)}>Lire</Button>
                {b.files.map(f => [
                  <Button key={f.name} variant="secondary" size="sm" href={q({ name: f.name })}>Télécharger {f.format.toUpperCase()} ({fmtSize(f.size)})</Button>,
                  f.format === Format.PDF && <Button key={f.name + ':pdf'} variant="secondary" size="sm" href={q({ name: f.name, inline: 'true' })} target="_blank" rel="noopener">Ouvrir le PDF</Button>,
                ])}
              </div>
            </article>
          );
        })}
      </div>
    </Section>
  );
}
