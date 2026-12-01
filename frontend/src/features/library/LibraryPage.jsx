import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Alert, Button, EmptyState, FilterChips, MediaCard, ProgressBar, Rail, SearchField, Segmented, Select, StatGrid, StatusText } from '../../components/ui/index.js';
import { on } from '../../lib/bus.js';
import { EventType } from '../../lib/contracts.js';
import { revision, setSetting, setting } from '../../lib/store.js';
import { useSlashFocus } from '../../lib/useSlashFocus.js';
import { fmtSize, norm, plural } from '../../lib/util.js';
import { activeLibrary, chooseLibrary, fetchLibrary, invalidateLibrary, libRows, libraries, loadLibraries, twinOf } from '../../state/app.js';
import { linkSeries } from '../series/groups.js';
import { FILTERS, SORTS, VIEWS, entryLink, libEntries, percentRead } from './entries.js';
import { FollowPanel } from './FollowPanel.jsx';
import { LibrariesDialog } from './LibrariesDialog.jsx';
import { ResumeButton, SeriesTile } from './SeriesTile.jsx';
import './library.css';

function LibrarySwitch() {
  if (libraries.value.length < 2) return null;
  return (
    <>
      <label class="sr-only" for="lib-select">Bibliothèque affichée</label>
      <Select id="lib-select" value={String(activeLibrary.value)} onChange={e => chooseLibrary(e.currentTarget.value)}
        options={[{ value: 'all', label: 'Toutes les bibliothèques' }, ...libraries.value.map(l => ({ value: String(l.id), label: `${l.name} (${l.series_count})` }))]} />
    </>
  );
}

function ResumeRail({ entries }) {
  const list = entries.filter(e => e.prog).sort((a, b) => b.prog.p.ts - a.prog.p.ts).slice(0, 12);
  if (!list.length) return null;
  return (
    <Section id="h-resume" title="Reprendre la lecture" meta={`${list.length} en cours`}>
      <Rail label="Séries en cours de lecture" expandable={false}>
        {list.map(e => (
          <MediaCard key={entryLink(e)} cover={{ title: e.title, src: e.cover }} coverSize="sm" title={e.title} href={entryLink(e)}
            actions={<ResumeButton entry={e} variant="secondary" />}>
            <p>{e.chapters ? `${e.read} lu${e.read > 1 ? 's' : ''} sur ${e.chapters}` : 'Chapitres à charger'}</p>
            <ProgressBar value={percentRead(e)} label={`${percentRead(e)} % lu`} />
          </MediaCard>
        ))}
      </Rail>
    </Section>
  );
}

// Suggestion de rassembler deux fiches de même titre (une à la fois ; « Ignorer » vaut pour la session).
const dismissed = new Set();
function MergeSuggestion({ entries }) {
  const [, redraw] = useState(0);
  for (const e of entries) {
    if (e.group || dismissed.has(e.primary.url)) continue;
    const twin = twinOf(e.primary); if (!twin) continue;
    return (
      <Alert tone="info" role="status" action={<>
        <Button variant="secondary" size="sm" onClick={() => linkSeries(e.primary, twin)}>Rassembler</Button>
        <Button variant="ghost" size="sm" onClick={() => { dismissed.add(e.primary.url); redraw(n => n + 1); }}>Ignorer</Button>
      </>}>
        🔗 <b>{e.title}</b> existe sur {e.primary.source} et {twin.source}. Voulez-vous rassembler ces deux fiches ?
      </Alert>
    );
  }
  return null;
}

const savedView = { query: '', filter: 'all', scrollY: 0 };

export function LibraryPage() {
  const hasCached = libRows.value.length > 0;
  const [status, setStatus] = useState(hasCached ? '' : 'Chargement…'), [loaded, setLoaded] = useState(hasCached);
  const [query, setQuery] = useState(savedView.query), [filter, setFilter] = useState(savedView.filter), [managing, setManaging] = useState(false);
  const searchRef = useRef(null);
  useSlashFocus(() => searchRef.current?.focus());

  useEffect(() => { savedView.query = query; savedView.filter = filter; }, [query, filter]);

  async function load() {
    try { await fetchLibrary(); setStatus(''); setLoaded(true); }
    catch (err) { setStatus('Impossible de charger la bibliothèque : ' + err.message); }
  }
  useEffect(() => {
    const restoreY = savedView.scrollY;
    if (restoreY > 0) requestAnimationFrame(() => scrollTo(0, restoreY));
    load();
    const offs = [
      on(EventType.LIBRARY_UPDATED, () => { invalidateLibrary(); load(); loadLibraries(); }),
      on(EventType.SERIES_NEW_CHAPTERS, () => { invalidateLibrary(); load(); }),
      on('groups:changed', load),
    ];
    return () => {
      savedView.scrollY = window.scrollY;
      offs.forEach(off => off());
    };
  }, []);

  const rev = revision.value, rows = libRows.value, lib = activeLibrary.value;
  const all = useMemo(() => libEntries(rows, lib), [rows, lib, rev]), total = all.length;
  const view = VIEWS.some(v => v.value === setting('view')) ? setting('view') : VIEWS[0].value;
  const sort = SORTS.find(s => s.value === setting('sort')) || SORTS[0];
  const q = norm(query.trim()), fn = FILTERS.find(f => f[0] === filter)[2];
  const items = useMemo(
    () => all.filter(x => fn(x) && (!q || x.normTitle.includes(q))).sort(sort.cmp),
    [all, filter, q, sort.value]
  );
  const filterOptions = useMemo(
    () => FILTERS.map(([key, label, f]) => ({ key, label, count: all.filter(f).length })),
    [all]
  );
  const fresh = all.reduce((n, e) => n + e.fresh, 0);
  const count = !total ? '' : items.length === total ? plural(total, 'série enregistrée', 'séries enregistrées') : `${items.length} sur ${plural(total, 'série', 'séries')}`;

  return (
    <Page eyebrow="Votre collection" title="Bibliothèque" description={count} docTitle="Bibliothèque — Bunko" preserveScroll={savedView.scrollY > 0}
      actions={<>
        <LibrarySwitch />
        <Button variant="secondary" icon="layers" onClick={() => setManaging(true)}>Bibliothèques</Button>
        <Button href="#/decouvrir" icon="plus">Ajouter une série</Button>
      </>}>
      <StatusText>{status}</StatusText>
      {loaded && total > 0 && (
        <StatGrid items={[
          { value: total, label: total > 1 ? 'séries' : 'série' },
          { value: all.reduce((n, e) => n + e.chapters, 0).toLocaleString('fr-FR'), label: 'chapitres' },
          { value: fresh, label: fresh > 1 ? 'nouveaux chapitres' : 'nouveau chapitre', tone: 'hot' },
          { value: fmtSize(all.reduce((n, e) => n + e.size, 0)), label: 'de livres créés' },
        ]} />
      )}
      {loaded && total > 0 && <ResumeRail entries={all} />}
      {loaded && libRows.value.length > 0 && <FollowPanel />}
      {loaded && total > 0 && <MergeSuggestion entries={all} />}
      {loaded && (
        <Section id="h-series" title={total ? 'Toutes les séries' : null}>
          {total > 0 && (
            <div class="lib-toolbar">
              <div class="lib-toolbar__row">
                <SearchField id="lib-search" label="Rechercher dans la bibliothèque" type="search" placeholder="Rechercher dans la bibliothèque…"
                  value={query} onInput={setQuery} onClear={() => setQuery('')} kbd="/" inputRef={searchRef} />
                <label class="sr-only" for="lib-sort">Trier par</label>
                <Select id="lib-sort" value={sort.value} onChange={e => setSetting('sort', e.currentTarget.value)} options={SORTS} />
                <Segmented label="Affichage" iconOnly options={VIEWS} value={view} onChange={v => setSetting('view', v)} />
              </div>
              <FilterChips label="Filtrer les séries" value={filter} onChange={setFilter} options={filterOptions} />
            </div>
          )}
          <div class={'tiles tiles--' + view}>
            {!total && (libRows.value.length
              ? <EmptyState title="Cette bibliothèque est vide" action={{ label: 'Trouver une série', href: '#/decouvrir' }}>Les séries ajoutées pendant que cette bibliothèque est active y seront rangées.</EmptyState>
              : <EmptyState title="Votre bibliothèque est vide" action={{ label: 'Trouver une série', href: '#/decouvrir' }}>Recherchez une série pour commencer.</EmptyState>)}
            {total > 0 && !items.length && (
              <EmptyState title="Aucune série ne correspond" action={{ label: 'Réinitialiser', onClick: () => { setQuery(''); setFilter('all'); } }}>Modifiez la recherche ou les filtres.</EmptyState>
            )}
            {items.map(e => <SeriesTile key={entryLink(e)} entry={e} />)}
          </div>
        </Section>
      )}
      <LibrariesDialog open={managing} onClose={() => setManaging(false)} />
    </Page>
  );
}
