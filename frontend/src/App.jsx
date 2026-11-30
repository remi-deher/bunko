import { AppShell } from './components/layout/AppShell.jsx';
import { AskHost } from './components/ui/index.js';
import { DiscoverPage } from './features/discover/DiscoverPage.jsx';
import { JobsPage } from './features/jobs/JobsPage.jsx';
import { LibraryPage } from './features/library/LibraryPage.jsx';
import { Reader } from './features/reader/Reader.jsx';
import { SeriesPage } from './features/series/SeriesPage.jsx';
import { SettingsPage } from './features/settings/SettingsPage.jsx';
import { route } from './state/router.js';

function CurrentPage() {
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
      <CurrentPage />
      <Reader />
      <AskHost />
    </AppShell>
  );
}
