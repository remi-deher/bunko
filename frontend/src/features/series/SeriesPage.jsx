import { useEffect, useRef, useState } from 'preact/hooks';
import { useRouteFocus } from '../../components/layout/Page.jsx';
import { Alert, Button, Stack, StatusText } from '../../components/ui/index.js';
import { pending } from '../../state/app.js';
import { BooksSection } from './BooksSection.jsx';
import { ChapterPanel } from './ChapterPanel.jsx';
import { DownloadPanel } from './DownloadPanel.jsx';
import { SeriesHero, resumeReading } from './SeriesHero.jsx';
import { SourcesPanel } from './SourcesPanel.jsx';
import { cancelOpening, current, leaveSeries, loadState, openGroup, openSeries, retryOpening } from './store.js';
import './series.css';

function Loading({ url }) {
  const st = loadState.value, ref = useRef(null);
  useRouteFocus(ref, url);
  if (st.kind === 'error') {
    return (
      <Stack gap={3}>
        <h1 ref={ref} tabIndex={-1} class="sr-only">Fiche de la série</h1>
        <Alert tone={st.cancelled ? 'info' : 'error'} role={st.cancelled ? 'status' : 'alert'}>{st.message}</Alert>
        <div class="series-state__actions">
          {st.back
            ? <Button variant="secondary" icon="back" href="#/bibliotheque">Bibliothèque</Button>
            : <Retry url={st.url} wait={st.retryAfter} />}
          {st.url && <Button variant="secondary" icon="external" href={st.url} target="_blank" rel="noopener noreferrer">Voir sur le site</Button>}
        </div>
      </Stack>
    );
  }
  return (
    <Stack gap={3}>
      <h1 ref={ref} tabIndex={-1} class="sr-only">Fiche de la série</h1>
      <StatusText>{st.message || 'Chargement…'}</StatusText>
      {st.cancellable && url && <div><Button variant="secondary" onClick={() => cancelOpening(url)}>Annuler l’attente</Button></div>}
    </Stack>
  );
}

// « Réessayer », désactivé pendant la pause demandée par la source.
function Retry({ url, wait }) {
  const [left, setLeft] = useState(wait || 0);
  useEffect(() => {
    setLeft(wait || 0);
    if (!wait) return;
    const t = setInterval(() => setLeft(n => { if (n <= 1) { clearInterval(t); return 0; } return n - 1; }), 1000);
    return () => clearInterval(t);
  }, [wait]);
  return <Button variant="secondary" icon="refresh" disabled={left > 0} onClick={() => retryOpening(url)}>{left > 0 ? `Réessayer (dans ${left} s)` : 'Réessayer'}</Button>;
}

/** Fiche d’une série (url) ou d’un groupe de fiches (groupId). */
export function SeriesPage({ url, groupId }) {
  useEffect(() => {
    if (groupId) openGroup(groupId);
    else if (url) openSeries(url);
    return () => leaveSeries();
  }, [url, groupId]);
  const cur = current.value, ready = loadState.value.kind === 'ready' && cur;
  // Lecture à reprendre demandée depuis la bibliothèque.
  useEffect(() => {
    if (ready && pending.resume && (pending.resume === cur.url || (cur.group && cur.members.some(m => m.url === pending.resume)))) { pending.resume = null; resumeReading(); }
  }, [ready, cur]);

  if (!url && !groupId) return <Alert>{'Lien de série invalide.'}</Alert>;
  return (
    <div class="series-page">
      {ready ? <>
        <div class="series-page__top">
          <a href="#/bibliotheque" class="back-link">← Bibliothèque</a>
          <SeriesHero />
        </div>
        <SourcesPanel />
        <div class="series-layout">
          <ChapterPanel />
          <DownloadPanel />
        </div>
        <BooksSection />
      </> : <div class="series-page__top"><a href="#/bibliotheque" class="back-link">← Bibliothèque</a><Loading url={url} /></div>}
    </div>
  );
}
