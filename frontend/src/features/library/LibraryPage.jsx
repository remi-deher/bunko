import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import { Page, Section } from '../../components/layout/Page.jsx';
import { Button, EmptyState, ListToolbar, MediaCard, Menu, ProgressBar, Rail, StatusStrip, StatusText } from '../../components/ui/index.js';
import { applyFilter, filterCounts } from '../../lib/logic.js';
import { useBus } from '../../lib/useBus.js';
import { EventType } from '../../lib/contracts.js';
import { revision, setSetting, setting } from '../../lib/store.js';
import { useSlashFocus } from '../../lib/useSlashFocus.js';
import { fmtSize, norm, plural, word } from '../../lib/util.js';
import { activeLibrary, chooseLibrary, fetchLibrary, invalidateLibrary, libRows, libraryName, libraries, loadLibraries, twinOf } from '../../state/app.js';
import { linkSeries } from '../series/groups.js';
import { FILTERS, SORTS, VIEWS, entryLink, libEntries, percentRead } from './entries.js';
import { FollowPanel } from './FollowPanel.jsx';
import { LibrariesDialog } from './LibrariesDialog.jsx';
import { ResumeButton, SeriesTile } from './SeriesTile.jsx';
import './library.css';

// Bibliothèque affichée et gestion des bibliothèques dans un seul menu.
function LibraryMenu({ onManage }) {
  const active = activeLibrary.value, libs = libraries.value;
  const items = [
    ...(libs.length > 1 ? [
      { label: 'Toutes les bibliothèques', checked: active === 'all', onSelect: () => chooseLibrary('all') },
      ...libs.map(l => ({ label: l.name, count: l.series_count, checked: active === l.id, onSelect: () => chooseLibrary(String(l.id)) })),
      { separator: true },
    ] : []),
    { label: 'Gérer les bibliothèques…', icon: 'layers', onSelect: onManage },
  ];
  return <Menu label="Bibliothèque affichée" icon="folder" items={items}>{active === 'all' ? 'Toutes les bibliothèques' : libraryName(active) || 'Bibliothèque'}</Menu>;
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
            <p>{e.chapters ? `${e.read} ${word(e.read, 'lu', 'lus')} sur ${e.chapters}` : 'Chapitres à charger'}</p>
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
      <StatusStrip tone="info" role="status" actions={<>
        <Button variant="ghost" size="sm" onClick={() => linkSeries(e.primary, twin)}>Rassembler</Button>
        <Button variant="ghost" size="sm" onClick={() => { dismissed.add(e.primary.url); redraw(n => n + 1); }}>Ignorer</Button>
      </>}>
        🔗 <b>{e.title}</b> existe sur {e.primary.source} et {twin.source}. Rassembler ces deux fiches ?
      </StatusStrip>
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
    return () => { savedView.scrollY = window.scrollY; };
  }, []);
  useBus({
    [EventType.LIBRARY_UPDATED]: () => { invalidateLibrary(); load(); loadLibraries(); },
    [EventType.SERIES_NEW_CHAPTERS]: () => { invalidateLibrary(); load(); },
    'groups:changed': load,
  });

  const rev = revision.value, rows = libRows.value, lib = activeLibrary.value;
  const all = useMemo(() => libEntries(rows, lib), [rows, lib, rev]), total = all.length;
  const view = VIEWS.some(v => v.value === setting('view')) ? setting('view') : VIEWS[0].value;
  const sort = SORTS.find(s => s.value === setting('sort')) || SORTS[0];
  const q = norm(query.trim());
  const items = useMemo(
    () => applyFilter(FILTERS, filter, all).filter(x => !q || x.normTitle.includes(q)).sort(sort.cmp),
    [all, filter, q, sort.value]
  );
  const filterOptions = useMemo(
    () => filterCounts(FILTERS, all),
    [all]
  );
  const fresh = all.reduce((n, e) => n + e.fresh, 0);
  const chapters = all.reduce((n, e) => n + e.chapters, 0), size = all.reduce((n, e) => n + e.size, 0);
  const stats = !total ? '' : (
    <span class="lib-stats">
      <span>{items.length === total ? <b>{total}</b> : <><b>{items.length}</b> sur <b>{total}</b></>} {word(total, 'série', 'séries')}</span>
      <span><b>{chapters.toLocaleString('fr-FR')}</b> {word(chapters, 'chapitre', 'chapitres')}</span>
      {fresh > 0 && <span class="lib-stats__hot">{fresh} {word(fresh, 'nouveau chapitre', 'nouveaux chapitres')}</span>}
      <span><b>{fmtSize(size)}</b> de livres</span>
    </span>
  );

  return (
    <Page eyebrow="Votre collection" title="Bibliothèque" description={stats} docTitle="Bibliothèque — Bunko" preserveScroll={savedView.scrollY > 0}
      actions={<>
        <LibraryMenu onManage={() => setManaging(true)} />
        <Button href="#/decouvrir" icon="plus">Ajouter une série</Button>
      </>}>
      <StatusText>{status}</StatusText>
      {loaded && libRows.value.length > 0 && <FollowPanel />}
      {loaded && total > 0 && <MergeSuggestion entries={all} />}
      {loaded && total > 0 && <ResumeRail entries={all} />}
      {loaded && (
        <Section id="h-series" title={total ? 'Toutes les séries' : null}>
          {total > 0 && (
            <ListToolbar
              search={{ id: 'lib-search', label: 'Rechercher dans la bibliothèque', type: 'search', placeholder: 'Rechercher dans la bibliothèque…', value: query, onInput: setQuery, onClear: () => setQuery(''), kbd: '/', inputRef: searchRef }}
              sort={{ id: 'lib-sort', label: 'Trier par', value: sort.value, options: SORTS, onChange: v => setSetting('sort', v) }}
              view={{ label: 'Affichage', options: VIEWS, value: view, onChange: v => setSetting('view', v) }}
              filters={{ label: 'Filtrer les séries', value: filter, onChange: setFilter, options: filterOptions }} />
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
