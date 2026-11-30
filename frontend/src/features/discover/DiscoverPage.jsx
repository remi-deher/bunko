import { useEffect, useRef, useState } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, EmptyState, FilterChips, Grid, Panel, SearchField, Segmented } from '../../components/ui/index.js';
import { useSlashFocus } from '../../lib/useSlashFocus.js';
import { plural } from '../../lib/util.js';
import { pending, sources } from '../../state/app.js';
import { navigate, seriesLink } from '../../state/router.js';
import { ResultCard } from './ResultCard.jsx';
import { RESULT_FILTERS, readRecent, resetSearch, retrySource, runSearch, search, sortedGroups, warmSearch } from './search.js';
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
    <div class="disc-hero">
      <Segmented tone="dark" label="Mode de recherche" options={MODES} value={mode} onChange={setMode} />
      {mode === 'title' ? (
        <form class="disc-hero__form" role="search" aria-label="Rechercher une série" onSubmit={e => { e.preventDefault(); runSearch(query); }}>
          <SearchField id="query" label="Nom de la série" size="xl" type="search" placeholder="Titre d’une série" minLength={2} maxLength={100} required
            value={query} onInput={setQuery} onFocus={warmSearch} inputRef={inputRef}
            onClear={() => { setQuery(''); resetSearch(); inputRef.current?.focus(); }} />
          <Button type="submit" variant="accent" size="lg">Rechercher</Button>
        </form>
      ) : (
        <form class="disc-hero__form" onSubmit={openUrl}>
          <SearchField id="url" icon="link" label="Lien de la série (d’une des sources)" size="xl" type="url" placeholder="https://… (lien d’une des sources)" required
            value={url} onInput={v => { setUrl(v); setUrlError(''); }} inputRef={urlRef} />
          <Button type="submit" variant="accent" size="lg">Ouvrir la fiche</Button>
        </form>
      )}
      {mode === 'title' && <p class="disc-hero__hint">Appuyez sur <kbd>/</kbd> pour chercher depuis n’importe où.</p>}
      {urlError && <p class="disc-hero__error" role="alert">{urlError}</p>}
    </div>
  );
}

function SourceStatus({ s }) {
  return (
    <div class="src-row" aria-live="polite">
      {sources.value.map(src => {
        const st = s.state[src.id];
        return (
          <div key={src.id} class={'src-pill src-pill--' + (st || 'load')}>
            <i aria-hidden="true" /><b>{src.name}</b><span>{st ? s.info[src.id] : 'recherche…'}</span>
          </div>
        );
      })}
    </div>
  );
}

function StartPanels({ onPick }) {
  const recent = readRecent();
  return (
    <Grid min="320px" gap={4}>
      <Panel padding="md" class="disc-start">
        <h2>Recherches récentes</h2>
        {recent.length
          ? <div class="recent">{recent.map(q => <button key={q} type="button" class="recent__item" onClick={() => onPick(q)}>↺ {q}</button>)}</div>
          : <p>Aucune recherche pour l’instant.</p>}
      </Panel>
      <Panel padding="md" class="disc-start">
        <h2>Astuces</h2>
        <ul class="tips">
          <li>Les séries trouvées sur <b>plusieurs sources</b> sont réunies sur une seule carte.</li>
          <li>Celles déjà dans votre bibliothèque sont signalées d’un repère vert.</li>
          <li>Un lien direct vers une fiche ? Utilisez l’onglet « Par lien ».</li>
        </ul>
      </Panel>
    </Grid>
  );
}

function Results({ s }) {
  const [filter, setFilter] = useState('all');
  useEffect(() => setFilter('all'), [s.q]);
  const ids = sources.value.map(x => x.id), done = ids.every(id => s.state[id]);
  const failed = sources.value.filter(src => s.state[src.id] === 'ko');
  const groups = sortedGroups(s), shown = groups.filter(RESULT_FILTERS.find(f => f[0] === filter)[2]);
  const multi = groups.filter(g => g.sources.length > 1).length;
  const summary = (done ? '' : 'Recherche en cours… ') + plural(groups.length, 'série', 'séries')
    + (multi ? ` · ${multi} sur plusieurs sources` : '') + (failed.length ? ` ; ${plural(failed.length, 'source n’a', 'sources n’ont')} pas répondu` : '') + '.';
  return (
    <Section id="results-title" title={done ? `${plural(groups.length, 'série', 'séries')} pour « ${s.q} »` : `Recherche de « ${s.q} »…`}
      actions={<FilterChips label="Filtrer les résultats" value={filter} onChange={setFilter}
        options={RESULT_FILTERS.map(([key, label, fn]) => ({ key, label, count: groups.filter(fn).length }))} />}>
      <p class="sr-only" role="status">{summary}</p>
      <div class="results" aria-busy={String(!done)}>
        {failed.map(src => (
          <Alert key={src.id} action={<Button variant="secondary" size="sm" onClick={() => retrySource(src.id)}>Réessayer</Button>}>
            {src.name} n’a pas répondu : {s.errors[src.id] || 'erreur inconnue'}. Ce n’est pas une absence de résultat ; réessayez.
          </Alert>
        ))}
        {shown.map((g, i) => <ResultCard key={g.title} group={g} index={i} />)}
        {!done && ids.filter(id => !s.state[id]).map(id => <div key={id} class="skeleton" aria-hidden="true" />)}
        {done && !shown.length && !failed.length && (
          <EmptyState title={groups.length ? 'Aucune série dans ce filtre' : `Aucun résultat pour « ${s.q} »`}>
            {groups.length ? 'Essayez un autre filtre.' : 'Vérifiez l’orthographe ou essayez un titre plus court.'}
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
    <Page eyebrow="Rechercher" title="Trouver une série" docTitle="Bunko — votre bibliothèque"
      description="Cherchez un titre sur toutes les sources, puis ouvrez sa fiche pour choisir vos chapitres.">
      <div class="disc-top">
        <SearchHero mode={mode} setMode={setMode} query={query} setQuery={setQuery} inputRef={inputRef} />
        {s && <SourceStatus s={s} />}
      </div>
      {s ? <Results s={s} /> : <StartPanels onPick={pick} />}
    </Page>
  );
}
