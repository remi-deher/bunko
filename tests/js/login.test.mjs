// Redirection après connexion : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { destination } from '../../frontend/src/login/destination.js';
import { api } from '../../frontend/src/lib/api.js';

const O = 'http://bunko.local';

test('une page du site est conservée, avec sa requête et son ancre', () => {
  assert.equal(destination('/', O), O + '/');
  assert.equal(destination('/index.html?x=1#/serie/a', O), O + '/index.html?x=1#/serie/a');
  assert.equal(destination('/', O, '#/bibliotheque'), O + '/#/bibliotheque');
  assert.equal(destination('/#/serie/a', O, '#/bibliotheque'), O + '/#/serie/a');
  assert.equal(destination(null, O, '#/telechargements'), O + '/#/telechargements');
  assert.equal(destination(null, O), O + '/');
});

test('toute adresse vers un autre domaine renvoie à l’accueil (sans appliquer l’ancre de repli)', () => {
  for (const next of ['//evil.com', '/\t/evil.com', '/\\evil.com', '\\\\evil.com', 'https://evil.com/', 'javascript:alert(1)', ' //evil.com', '/\n/evil.com']) {
    assert.equal(destination(next, O, '#/bibliotheque'), O + '/', JSON.stringify(next));
  }
});

test('api() conserve location.hash sur 401 et laisse passer AbortError', async () => {
  const prevFetch = globalThis.fetch, prevLocation = globalThis.location;
  let assigned = null;
  globalThis.location = {
    pathname: '/',
    search: '',
    hash: '#/serie/https%3A%2F%2Fmangas-origines.fr%2Foeuvre%2Fdemo%2F',
    assign(url) { assigned = url; },
  };
  try {
    globalThis.fetch = async () => ({ ok: false, status: 401, json: async () => ({ detail: 'Connexion requise.' }) });
    await assert.rejects(() => api('/api/state'), /Connexion requise/);
    assert.equal(
      assigned,
      '/login.html?next=' + encodeURIComponent('/#/serie/https%3A%2F%2Fmangas-origines.fr%2Foeuvre%2Fdemo%2F'),
    );

    const abortErr = Object.assign(new Error('Aborted'), { name: 'AbortError' });
    globalThis.fetch = async () => { throw abortErr; };
    await assert.rejects(() => api('/api/search/x'), err => err === abortErr);
  } finally {
    globalThis.fetch = prevFetch;
    globalThis.location = prevLocation;
  }
});
