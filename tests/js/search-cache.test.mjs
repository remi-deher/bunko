import assert from 'node:assert/strict';
import { test } from 'node:test';

import { sources } from '../../frontend/src/state/app.js';
import { retrySource, runSearch, search } from '../../frontend/src/features/discover/search.js';

test('une recherche répétée utilise le cache et Réessayer demande une recherche fraîche', async () => {
  const previous = globalThis.fetch, urls = [];
  globalThis.fetch = async url => {
    urls.push(url);
    const data = url.startsWith('/api/search/epsilonsoft?')
      ? { name: 'EpsilonSoft', ok: true, count: 0, results: [] }
      : url === '/api/series' ? [] : { ok: true };
    return { ok: true, status: 200, json: async () => data };
  };
  sources.value = [{ id: 'epsilonsoft', name: 'EpsilonSoft' }];
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  try {
    runSearch('Berserk');
    await settle();
    runSearch('Berserk');
    await settle();
    retrySource('epsilonsoft');
    await settle();
    const requests = urls.filter(url => url.startsWith('/api/search/epsilonsoft?'));
    assert.equal(requests.length, 3);
    assert.equal(new URL(requests[0], 'http://localhost').searchParams.has('fresh'), false);
    assert.equal(new URL(requests[1], 'http://localhost').searchParams.has('fresh'), false);
    assert.equal(new URL(requests[2], 'http://localhost').searchParams.get('fresh'), 'true');
    assert.equal(search.value.state.epsilonsoft, 'ok');
  } finally {
    globalThis.fetch = previous;
  }
});
