import { useEffect, useRef, useState } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Button, EmptyState, Grid, ListToolbar, Panel, SearchField, Segmented } from '../../components/ui/index.js';
import { applyFilter, filterCounts } from '../../lib/logic.js';
import { useSlashFocus } from '../../lib/useSlashFocus.js';
import { plural } from '../../lib/util.js';
import { activeSources, pending } from '../../state/app.js';
import { navigate, seriesLink } from '../../state/router.js';
import { ResultCard } from './ResultCard.jsx';
import { RESULT_FILTERS, clearRecent, readRecent, resetSearch, retrySource, runSearch, search, sortedGroups, warmSearch } from './search.js';
import './discover.css';

const MODES = [{ value: 'title', label: 'Par titre' }, { value: 'url', label: 'Par lien' }];

function SearchHero({ mode, setMode, query, setQuery, inputRef }) {
  const [url, setUrl] = useState(''), [urlError, setUrlError] = useState('');
  const urlRef = useRef(null), mounted = useRef(false);
  useEffect(() => {  // changement de mode : le curseur va au champ affiché (pas au premier affichage)
    if (!mounted.current) { mounted.current = true; return; }
    (mode === 'url' ? urlRef : inputRef).current?.focus(); setUrlError('');
  }, [mode]);
  const openUrl = e => {
    e.preventDefault();
    const v = url.trim();
    try { const u = new URL(v); if (!/^https?:$/.test(u.protocol)) throw 0; } catch { setUrlError('Ce lien n’est pas une adresse valide.'); return; }
    pending.title = null; navigate(seriesLink(v));
  };
  return (
    <div class="finder">
      <div class="finder__row">
        <Segmented label="Mode de recherche" options={MODES} value={mode} onChange={setMode} />
        {mode === 'title' ? (
          <form class="finder__form" role="search" aria-label="Rechercher une série" onSubmit={e => { e.preventDefault(); runSearch(query); }}>
            <SearchField id="query" label="Nom de la série" size="lg" type="search" placeholder="Titre d’une série" minLength={2} maxLength={100} required
              value={query} onInput={setQuery} onFocus={warmSearch} inputRef={inputRef}
              onClear={() => { setQuery(''); resetSearch(); inputRef.current?.focus(); }} />
            <Button type="submit" variant="accent" size="lg">Rechercher</Button>
          </form>
        ) : (
          <form class="finder__form" onSubmit={openUrl}>
            <SearchField id="url" icon="link" label="Lien de la série (d’une des sources)" size="lg" type="url" placeholder="https://… (lien d’une des sources)" required
              value={url} onInput={v => { setUrl(v); setUrlError(''); }} inputRef={urlRef} />
            <Button type="submit" variant="accent" size="lg">Ouvrir la fiche</Button>
          </form>
        )}
      </div>
      {mode === 'title' && <p class="finder__hint">Appuyez sur <kbd>/</kbd> pour chercher depuis n’importe où.</p>}
      {urlError && <p class="finder__error" role="alert">{urlError}</p>}
    </div>
  );
}

function SourceStatus({ s }) {
  return (
    <div class="src-row" aria-live="polite">
      {activeSources().map(src => {
        const st = s.state[src.id];
        return (
          <div key={src.id} class={'src-pill src-pill--' + (st || 'load')}>
            <i aria-hidden="true" /><b>{src.name}</b><span>{st === 'ko' ? 'n’a pas répondu' : st ? s.info[src.id] : 'recherche…'}</span>
            {st === 'ko' && <button type="button" class="src-pill__retry" title={s.errors[src.id] || 'erreur inconnue'} onClick={() => retrySource(src.id)}>Réessayer</button>}
          </div>
        );
      })}
    </div>
  );
}

function StartPanels({ onPick }) {
  const [recent, setRecent] = useState(readRecent);
  return (
    <Grid min="320px" gap={4}>
      <Panel padding="md" class="disc-start">
        <div class="disc-start__head">
          <h2>Recherches récentes</h2>
          {recent.length > 0 && <Button variant="ghost" size="sm" onClick={() => { clearRecent(); setRecent([]); }}>Effacer</Button>}
        </div>
        {recent.length
          ? <div class="recent">{recent.map(q => <button key={q} type="button" class="recent__item" onClick={() => onPick(q)}>↺ {q}</button>)}</div>
          : <p>Aucune recherche pour l’instant.</p>}
      </Panel>
      <Panel padding="md" class="disc-start">
        <h2>Sources actives</h2>
        {activeSources().length
          ? <ul class="src-list">{activeSources().map(src => <li key={src.id}><i aria-hidden="true" />{src.name}{src.can_preview && <span>aperçu en ligne</span>}</li>)}</ul>
          : <p>Aucune source active. Activez-en une dans les paramètres.</p>}
      </Panel>
      <Panel padding="md" class="disc-start disc-start--wide">
        <h2>Astuces</h2>
        <ul class="tips">
          <li>Les séries trouvées sur <b>plusieurs sources</b> sont réunies sur une seule carte.</li>
          <li>Celles déjà dans votre bibliothèque sont signalées d’un repère vert.</li>
          <li>Un lien direct vers une fiche ? Utilisez « Par lien ».</li>
        </ul>
      </Panel>
    </Grid>
  );
}

function Results({ s }) {
  const [filter, setFilter] = useState('all');
  useEffect(() => setFilter('all'), [s.q]);
  const ids = activeSources().map(x => x.id), done = ids.every(id => s.state[id]);
  const failed = activeSources().filter(src => s.state[src.id] === 'ko');
  const groups = sortedGroups(s), shown = applyFilter(RESULT_FILTERS, filter, groups);
  const multi = groups.filter(g => g.sources.length > 1).length;
  const summary = (done ? '' : 'Recherche en cours… ') + plural(groups.length, 'série', 'séries')
    + (multi ? ` · ${multi} sur plusieurs sources` : '') + (failed.length ? ` ; ${plural(failed.length, 'source n’a', 'sources n’ont')} pas répondu` : '') + '.';
  return (
    <Section id="results-title" title={done ? `${plural(groups.length, 'série', 'séries')} pour « ${s.q} »` : `Recherche de « ${s.q} »…`}
      meta={failed.length ? `${plural(failed.length, 'source n’a', 'sources n’ont')} pas répondu : ce n’est pas une absence de résultat.` : null}>
      <ListToolbar filters={{ label: 'Filtrer les résultats', value: filter, onChange: setFilter, options: filterCounts(RESULT_FILTERS, groups) }} />
      <p class="sr-only" role="status">{summary}</p>
      <div class="results" aria-busy={String(!done)}>
        {shown.map((g, i) => <ResultCard key={g.title} group={g} index={i} />)}
        {!done && ids.filter(id => !s.state[id]).map(id => <div key={id} class="skeleton" aria-hidden="true" />)}
        {done && !shown.length && (
          <EmptyState title={groups.length ? 'Aucune série dans ce filtre' : `Aucun résultat pour « ${s.q} »`}>
            {!ids.length ? 'Activez une source dans les paramètres pour lancer une recherche.' : groups.length ? 'Essayez un autre filtre.' : failed.length ? 'Une source n’a pas répondu : réessayez-la ci-dessus.' : 'Vérifiez l’orthographe ou essayez un titre plus court.'}
          </EmptyState>
        )}
      </div>
    </Section>
  );
}

export function DiscoverPage() {
  const [mode, setMode] = useState('title');
  const [query, setQuery] = useState(search.value?.q || '');
  const inputRef = useRef(null);
  useSlashFocus(() => { setMode('title'); inputRef.current?.focus(); });
  useEffect(() => {
    warmSearch();
    if (pending.search) { const q = pending.search; pending.search = null; setQuery(q); runSearch(q); }
  }, []);
  const pick = q => { setMode('title'); setQuery(q); runSearch(q); };
  const s = search.value;
  return (
    <Page eyebrow="Rechercher" title="Découvrir" docTitle="Bunko — votre bibliothèque"
      description="Une seule recherche pour toutes vos sources, puis ouvrez la fiche pour choisir vos chapitres.">
      <div class="disc-top">
        <SearchHero mode={mode} setMode={setMode} query={query} setQuery={setQuery} inputRef={inputRef} />
        {s && <SourceStatus s={s} />}
      </div>
      {s ? <Results s={s} /> : <StartPanels onPick={pick} />}
    </Page>
  );
}
