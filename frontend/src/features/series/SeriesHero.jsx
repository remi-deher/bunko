import { useRef, useState } from 'preact/hooks';
import { useRouteFocus } from '../../components/layout/Page.jsx';
import { Button, Cover, ProgressBar, StatGrid, StatusText, Tag } from '../../components/ui/index.js';
import { ChapterState } from '../../lib/contracts.js';
import { isToCheck } from '../../lib/labels.js';
import { lowerName } from '../../lib/logic.js';
import { revision } from '../../lib/store.js';
import { fmtDate, word } from '../../lib/util.js';
import { openReader } from '../reader/reader.js';
import { GroupActions, GroupMembers, useDeleteSeries, useFollow, useSeriesLibrary } from './SeriesActions.jsx';
import { current, curProgress, curReadSet, stateOf } from './store.js';
import { useRefresh } from './useRefresh.js';

export function resumeReading(opener) {
  const prog = current.value && curProgress(); if (!prog) return;
  openReader({ kind: prog.kind, name: prog.name, chapter: prog.chapter, title: prog.title || undefined, page: prog.page, url: prog.url }, opener);
}

export function chapterCounts(cur) {
  const counts = { all: cur.chapters.length, new: 0, done: 0, check: 0 };
  for (const n of cur.chapters) {
    const st = stateOf(n).state;
    if (st === ChapterState.NONE) counts.new++; else if (st === ChapterState.DOWNLOADED) counts.done++; else if (isToCheck(st)) counts.check++;
  }
  return counts;
}

/** En-tête de la fiche : couverture, titre, progression de lecture, actions et chiffres clés. */
export function SeriesHero() {
  const d = current.value, h1 = useRef(null), [status, setStatus] = useState('');
  useRouteFocus(h1, d.group ? 'g' + d.id : d.url);
  revision.value;  // progression de lecture
  const prog = curProgress(), rs = curReadSet(), total = d.chapters.length, read = d.chapters.filter(n => rs[n]).length;
  const follow = useFollow(), lib = useSeriesLibrary(setStatus), delSeries = useDeleteSeries(setStatus), refresh = useRefresh(), counts = chapterCounts(d);
  return (
    <section class="hero" aria-labelledby="serie-title">
      <Cover title={d.title} src={d.cover} size="xl" />
      <div class="hero__info">
        <div class="hero__meta">
          <Tag tone="outline">{d.source}</Tag>
          {lib.tag && <Tag tone="outline" title="Bibliothèque">{lib.tag}</Tag>}
          <span>{d.updated ? `Liste mise à jour le ${fmtDate(d.updated)}` : 'Liste non actualisée'}</span>
          <GroupMembers />
        </div>
        <h1 id="serie-title" ref={h1} tabIndex={-1}>{d.title}</h1>
        {(prog || read > 0) && (
          <div class="hero__reading">
            <div class="hero__reading-line">
              <span>{prog ? (prog.chapter ? `Votre lecture · ${lowerName(prog.chapter)}, page ${prog.page + 1}` : 'Votre lecture · livre') : 'Votre lecture'}</span>
              <span>{read} {word(read, 'lu', 'lus')} sur {total}</span>
            </div>
            <ProgressBar value={read} max={total} size="md" tone="brand" label="Chapitres lus" />
          </div>
        )}
        <div class="hero__actions">
          {prog && <Button variant="accent" size="lg" icon="play" onClick={e => resumeReading(e.currentTarget)}>
            {prog.chapter ? `Reprendre · ${lowerName(prog.chapter)}` : 'Reprendre la lecture'}</Button>}
          <Button variant="outline-dark" icon="refresh" disabled={refresh.running || refresh.cooling} onClick={refresh.refresh}>Actualiser la liste</Button>
          {follow.button}
          {lib.button}
          {refresh.running && <Button variant="outline-dark" onClick={refresh.cancel}>Annuler l’attente</Button>}
          {!refresh.running && refresh.retryIn !== null && <Button variant="outline-dark" disabled={refresh.retryIn > 0} onClick={refresh.refresh}>
            {refresh.retryIn > 0 ? `Réessayer (dans ${refresh.retryIn} s)` : 'Réessayer'}</Button>}
          <GroupActions />
          <Button variant="outline-dark" href={d.url} target="_blank" rel="noopener noreferrer" icon="external">Voir sur le site</Button>
          {delSeries.button}
        </div>
        <div class="hero__notes">
          <StatusText live={false}>{follow.status}</StatusText>
          {follow.auto}
          <StatusText live={false}>{refresh.status || status}</StatusText>
          <p class="sr-only" role="status">{refresh.live}</p>
        </div>
        <StatGrid variant="hero" items={[
          { value: counts.all, label: 'Disponibles' }, { value: counts.done, label: 'Téléchargés' },
          { value: counts.new, label: 'À télécharger', tone: 'hot' }, { value: counts.check, label: 'À vérifier' },
        ]} />
      </div>
    </section>
  );
}
