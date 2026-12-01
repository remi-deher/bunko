import { Suspense, lazy } from 'preact/compat';
import { AppShell } from './components/layout/AppShell.jsx';
import { AskHost } from './components/ui/index.js';
import { DiscoverPage } from './features/discover/DiscoverPage.jsx';
import { LibraryPage } from './features/library/LibraryPage.jsx';
import { reader } from './features/reader/reader.js';
import { booting } from './state/app.js';
import { route } from './state/router.js';

const JobsPage = lazy(() => import('./features/jobs/JobsPage.jsx').then(m => ({ default: m.JobsPage })));
const SeriesPage = lazy(() => import('./features/series/SeriesPage.jsx').then(m => ({ default: m.SeriesPage })));
const SettingsPage = lazy(() => import('./features/settings/SettingsPage.jsx').then(m => ({ default: m.SettingsPage })));
const Reader = lazy(() => import('./features/reader/Reader.jsx').then(m => ({ default: m.Reader })));

function CurrentPage() {
  if (booting.value) return null;
  const { page, param } = route.value;
  if (page === 'bibliotheque') return <LibraryPage />;
  if (page === 'telechargements') return <JobsPage />;
  if (page === 'parametres') return <SettingsPage />;
  if (page === 'serie') return <SeriesPage key={'s:' + param} url={param} />;
  if (page === 'groupe') return <SeriesPage key={'g:' + param} groupId={param} />;
  return <DiscoverPage />;
}

export function App() {
  return (
    <AppShell>
      <Suspense fallback={null}>
        <CurrentPage />
      </Suspense>
      <Suspense fallback={null}>
        {reader.value && <Reader />}
      </Suspense>
      <AskHost />
    </AppShell>
  );
}
