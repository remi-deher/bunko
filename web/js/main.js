import { connectEvents } from './events.js';
import { refreshJobs } from './jobs.js';
import { loadLibraries } from './libraries.js';
import { go } from './router.js';
import { applyTheme } from './shell.js';
import { loadSources } from './state.js';
import { S, loadState } from './store.js';
import { $ } from './util.js';

Promise.all([loadState(), loadSources()]).then(() => loadLibraries()).then(() => {
  applyTheme(S.settings.theme || 'auto');
  $('#lib-sort').value = S.settings.sort || 'recent';
  connectEvents();
  go();
  refreshJobs(true);
});
