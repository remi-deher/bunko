// File d'envoi différé (frontend/src/lib/deferred.js) : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { deferredQueue } from '../../frontend/src/lib/deferred.js';

test('les valeurs partent ensemble après le délai, la dernière par clé l’emporte', async () => {
  const sent = [], q = deferredQueue(20, batch => sent.push(batch));
  q.add('a', 1); q.add('b', 2); q.add('a', 3);
  assert.equal(q.peek('a'), 3);
  assert.deepEqual(sent, []);
  await new Promise(r => setTimeout(r, 40));
  assert.deepEqual(sent, [{ a: 3, b: 2 }]);
  assert.equal(q.peek('a'), undefined);
});

test('flush envoie tout de suite et une seule fois', async () => {
  const sent = [], q = deferredQueue(20, batch => sent.push(batch));
  q.add('x', 1);
  q.flush();
  q.flush();  // rien à envoyer
  await new Promise(r => setTimeout(r, 40));
  assert.deepEqual(sent, [{ x: 1 }]);
});
