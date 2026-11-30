import { render } from 'preact';
import { App } from './App.jsx';
import { startJobs } from './features/jobs/jobs.js';
import { connectEvents } from './lib/sse.js';
import { loadState } from './lib/store.js';
import { loadLibraries, loadSources } from './state/app.js';
import { loadSession } from './state/session.js';
import { applyTheme } from './state/theme.js';
import { syncDocumentTitle } from './state/title.js';
import './styles/tokens.css';
import './styles/base.css';

// L’état mémorisé (thème, tri, bibliothèque active…) et les sources sont chargés avant le premier affichage.
loadSession();
syncDocumentTitle();
Promise.all([loadState(), loadSources()]).then(loadLibraries).then(() => {
  applyTheme();
  connectEvents();
  startJobs();
  render(<App />, document.getElementById('app'));
});
