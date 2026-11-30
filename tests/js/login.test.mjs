// Redirection après connexion : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { destination } from '../../frontend/src/login/destination.js';

const O = 'http://bunko.local';

test('une page du site est conservée, avec sa requête et son ancre', () => {
  assert.equal(destination('/', O), O + '/');
  assert.equal(destination('/index.html?x=1#/serie/a', O), O + '/index.html?x=1#/serie/a');
  assert.equal(destination(null, O), O + '/');
});

test('toute adresse vers un autre domaine renvoie à l’accueil', () => {
  for (const next of ['//evil.com', '/\t/evil.com', '/\\evil.com', '\\\\evil.com', 'https://evil.com/', 'javascript:alert(1)', ' //evil.com', '/\n/evil.com']) {
    assert.equal(destination(next, O), O + '/', JSON.stringify(next));
  }
});
