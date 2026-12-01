import { signal } from '@preact/signals';
import { ROUTES, groupLink, parseHash, seriesLink } from '../lib/logic.js';

export { ROUTES, groupLink, parseHash, seriesLink };

export const route = signal(parseHash(typeof location !== 'undefined' ? location.hash : ''));
if (typeof addEventListener === 'function') addEventListener('hashchange', () => { route.value = parseHash(location.hash); });

export const navigate = hash => { location.hash = hash; };
