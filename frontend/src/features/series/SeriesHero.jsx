import { useRef, useState } from 'preact/hooks';
import { useRouteFocus } from '../../components/layout/Page.jsx';
import { Button, Cover, Menu, ProgressBar, StatusStrip, StatusText, Tag } from '../../components/ui/index.js';
import { ChapterState } from '../../lib/contracts.js';
import { isToCheck } from '../../lib/labels.js';
import { lowerName } from '../../lib/logic.js';
import { revision } from '../../lib/store.js';
import { fmtDate, word } from '../../lib/util.js';
import { openReader } from '../reader/reader.js';
import { MetadataDialog } from './MetadataDialog.jsx';
import { useDeleteSeries, useFollow, useGroupItems, useSeriesLibrary } from './SeriesActions.jsx';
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

/** En-tête de la fiche : couverture, titre, progression de lecture, actions principales (le reste dans « Plus ») et chiffres clés. */
export function SeriesHero() {
  const d = current.value, h1 = useRef(null), [status, setStatus] = useState(''), [meta, setMeta] = useState(null);
  useRouteFocus(h1, d.group ? 'g' + d.id : d.url);
  revision.value;  // progression de lecture
  const prog = curProgress(), rs = curReadSet(), total = d.chapters.length, read = d.chapters.filter(n => rs[n]).length;
  const follow = useFollow(), lib = useSeriesLibrary(setStatus), delSeries = useDeleteSeries(setStatus), refresh = useRefresh(), counts = chapterCounts(d);
  const linkItems = useGroupItems();
  const items = [
    ...linkItems, lib.item,
    // Les métadonnées appartiennent à une fiche : une entrée par source pour une série rassemblée.
    ...(d.group ? d.members.map(m => ({ label: `Métadonnées · ${m.source}…`, onSelect: () => setMeta({ url: m.url, source: m.source }) }))
      : [{ label: 'Métadonnées (ComicInfo)…', onSelect: () => setMeta({ url: d.url }) }]),
    { label: 'Voir sur le site', icon: 'external', onSelect: () => window.open(d.url, '_blank', 'noopener,noreferrer') },
    delSeries.item && { separator: true }, delSeries.item,
  ].filter(Boolean);
  return (
    <>
    <section class="hero" aria-labelledby="serie-title">
      <Cover title={d.title} src={d.cover} size="xl" />
      <div class="hero__info">
        <div class="hero__meta">
          {d.group ? d.members.map(m => <Tag key={m.url} tone="outline">{m.source}</Tag>) : <Tag tone="outline">{d.source}</Tag>}
          {lib.tag && <Tag tone="outline" title="Bibliothèque">{lib.tag}</Tag>}
          <span>{d.updated ? `Liste mise à jour le ${fmtDate(d.updated)}` : 'Liste non actualisée'}</span>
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
          <Button variant="secondary" icon="refresh" disabled={refresh.running || refresh.cooling} onClick={refresh.refresh}>Actualiser</Button>
          {follow.button}
          <Menu label="Plus d’actions" items={items} align="end">Plus</Menu>
          {refresh.running && <Button variant="secondary" onClick={refresh.cancel}>Annuler l’attente</Button>}
          {!refresh.running && refresh.retryIn !== null && <Button variant="secondary" disabled={refresh.retryIn > 0} onClick={refresh.refresh}>
            {refresh.retryIn > 0 ? `Réessayer (dans ${refresh.retryIn} s)` : 'Réessayer'}</Button>}
        </div>
        <ul class="hero__stats" aria-label="Chiffres clés">
          <li><b>{counts.all}</b> disponibles</li>
          <li><b>{counts.done}</b> téléchargés</li>
          <li class={counts.new ? 'hero__stat--hot' : ''}><b>{counts.new}</b> à télécharger</li>
          <li><b>{counts.check}</b> à vérifier</li>
        </ul>
        <div class="hero__notes">
          <StatusText live={false}>{refresh.status || status}</StatusText>
          <p class="sr-only" role="status">{refresh.live}</p>
        </div>
      </div>
    </section>
    <FollowStrip follow={follow} />
    <MetadataDialog target={meta} onClose={() => setMeta(null)} />
    </>
  );
}

/** Bandeau de suivi : état du suivi automatique et téléchargement automatique des nouveautés. */
function FollowStrip({ follow }) {
  if (!follow.followed && !follow.status) return null;
  return follow.followed
    ? <StatusStrip tone="ok" actions={follow.auto}>{follow.status}</StatusStrip>
    : <StatusStrip tone="info">{follow.status}</StatusStrip>;
}
