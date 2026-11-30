import { signal } from '@preact/signals';

/* ---------- Routage par ancre (#/bibliotheque, #/serie/<url>, #/groupe/<id>…) ---------- */
export const ROUTES = ['decouvrir', 'bibliotheque', 'serie', 'groupe', 'telechargements', 'parametres'];

export function parseHash(hash) {
  const [name, ...rest] = hash.replace(/^#\/?/, '').split('/');
  const page = ROUTES.includes(name) ? name : 'decouvrir';
  let param = null;
  if (page === 'serie') { try { param = decodeURIComponent(rest.join('/')) || null; } catch { param = null; } }
  if (page === 'groupe') param = Number(rest[0]) || null;
  return { page, param };
}

export const route = signal(parseHash(location.hash));
addEventListener('hashchange', () => { route.value = parseHash(location.hash); });

export const navigate = hash => { location.hash = hash; };
export const seriesLink = url => '#/serie/' + encodeURIComponent(url);
export const groupLink = id => '#/groupe/' + id;
