// Client de l'API (frontend/src/lib/api.js) : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { del, getSession, patch, post, request, withQuery } from '../../frontend/src/lib/api.js';

async function withFetch(fake, fn) {
  const prev = globalThis.fetch, calls = [];
  globalThis.fetch = async (url, init) => { calls.push({ url, ...init }); return fake(url, init); };
  try { await fn(calls); } finally { globalThis.fetch = prev; }
}
const reply = (status, data) => ({ ok: status < 400, status, json: async () => { if (data === undefined) throw Error('vide'); return data; } });

test('withQuery omet les valeurs absentes et encode les autres', () => {
  assert.equal(withQuery('/api/series', { url: 'https://x/a b', delete_files: undefined, id: null }), '/api/series?url=https%3A%2F%2Fx%2Fa+b');
  assert.equal(withQuery('/api/search/x', { q: 'solo', fresh: true }), '/api/search/x?q=solo&fresh=true');
  assert.equal(withQuery('/api/libraries/browse', { path: undefined }), '/api/libraries/browse');
});

test('les méthodes envoient du JSON et renvoient les données', async () => {
  await withFetch(() => reply(200, { ok: true }), async calls => {
    assert.deepEqual(await post('/api/a', { x: 1 }), { ok: true });
    await patch('/api/b', { name: 'n' });
    await del('/api/c');
    assert.deepEqual(calls.map(c => [c.method, c.body ?? null, c.headers?.['Content-Type'] ?? null]), [
      ['POST', '{"x":1}', 'application/json'], ['PATCH', '{"name":"n"}', 'application/json'], ['DELETE', null, null],
    ]);
  });
});

test('une erreur porte le message du serveur, à défaut le statut', async () => {
  await withFetch(() => reply(409, { detail: 'Déjà en cours.' }), async () => {
    await assert.rejects(() => post('/api/x'), /Déjà en cours/);
  });
  await withFetch(() => reply(500), async () => {
    const r = await request('/api/x');
    assert.deepEqual([r.ok, r.status, r.detail], [false, 500, 'Erreur 500.']);
  });
  await withFetch(() => { throw TypeError('réseau'); }, async () => {
    await assert.rejects(() => request('/api/x'), /ne répond pas/);
  });
});

test('getSession renvoie null si le serveur ne répond pas', async () => {
  await withFetch(() => { throw TypeError('réseau'); }, async () => assert.equal(await getSession(), null));
  await withFetch(() => reply(200, { auth: true, authenticated: false }), async () => assert.equal((await getSession()).authenticated, false));
});
