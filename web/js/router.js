import { refreshJobs } from './jobs.js';
import { loadSeriesList } from './library.js';
import { warmSearch } from './search.js';
import { openGroup, openSeries } from './series.js';
import { setPageTitle } from './shell.js';
import { app, on } from './state.js';
import { $, $$, setText } from './util.js';

export const routes = ['decouvrir', 'bibliotheque', 'serie', 'groupe', 'telechargements'];
export const viewOf = r => r === 'groupe' ? 'serie' : r;

export function go() {
  const hash = location.hash.replace(/^#\/?/, '');
  const [name, ...rest] = hash.split('/');
  const route = routes.includes(name) ? name : 'decouvrir';
  for (const v of ['decouvrir', 'bibliotheque', 'serie', 'telechargements']) $(`#view-${v}`).hidden = v !== viewOf(route);
  $$('nav a').forEach(a => a.toggleAttribute('aria-current', a.dataset.route === (viewOf(route) === 'serie' ? 'bibliotheque' : route)));
  if (a11yFocus) $(`#view-${viewOf(route)} h1`).focus({ preventScroll: true });
  a11yFocus = true;
  window.scrollTo(0, 0);
  setPageTitle({ decouvrir: 'Bunko — votre bibliothèque', bibliotheque: 'Bibliothèque — Bunko', telechargements: 'Téléchargements — Bunko', serie: 'Série — Bunko', groupe: 'Série — Bunko' }[route]);
  if (route === 'decouvrir') {
    warmSearch();
    if (app.pendingSearch) { $('#query').value = app.pendingSearch; app.pendingSearch = null; $('#search-form').requestSubmit(); }
  }
  if (route === 'bibliotheque') loadSeriesList();
  if (route === 'telechargements') refreshJobs(true);
  if (route === 'serie') {
    let url = '';
    try { url = decodeURIComponent(rest.join('/')); } catch { /* lien invalide */ }
    if (!url) { setText('#serie-state', 'Lien de série invalide.'); $('#serie-body').hidden = true; return; }
    openSeries(url);
  }
  if (route === 'groupe') {
    const id = Number(rest[0]);
    if (!id) { setText('#serie-state', 'Lien de groupe invalide.'); $('#serie-body').hidden = true; return; }
    openGroup(id);
  }
}
let a11yFocus = false;

addEventListener('hashchange', go);
on('route:reload', go);
