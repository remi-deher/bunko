import { render } from 'preact';
import { App } from './App.jsx';
import { startJobs } from './features/jobs/jobs.js';
import { api } from './lib/api.js';
import { connectEvents } from './lib/sse.js';
import { loadState } from './lib/store.js';
import { booting, loadLibraries, loadSources } from './state/app.js';
import { loadSession } from './state/session.js';
import { applyTheme } from './state/theme.js';
import { syncDocumentTitle } from './state/title.js';
import './styles/tokens.css';
import './styles/base.css';

// La coquille s’affiche tout de suite ; l’état, les sources et les bibliothèques sont chargés en parallèle.
loadSession();
syncDocumentTitle();
render(<App />, document.getElementById('app'));
Promise.all([loadState(), loadSources(), api('/api/libraries').catch(() => [])]).then(([_, __, libs]) => {
  applyTheme();
  loadLibraries(libs);
  booting.value = false;
  connectEvents();
  startJobs();
});
