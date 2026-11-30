// Vérification d'un nouveau mot de passe : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { passwordProblem, passwordStrength } from '../../frontend/src/lib/password.js';

test('passwordProblem signale le premier défaut', () => {
  assert.equal(passwordProblem('', ''), 'Saisissez un mot de passe.');
  assert.equal(passwordProblem('court', 'court'), 'Au moins 8 caractères (encore 3).');
  assert.equal(passwordProblem('        ', '        '), 'Le mot de passe ne peut pas être fait que d’espaces.');
  assert.equal(passwordProblem('un-bon-mot', 'un-autre'), 'Les deux saisies ne correspondent pas.');
  assert.equal(passwordProblem('un-bon-mot', 'un-bon-mot'), '');
  assert.equal(passwordProblem('un-bon-mot'), '', 'sans confirmation');
  assert.match(passwordProblem('x'.repeat(257), 'x'.repeat(257)), /Au plus 256/);
});

test('passwordStrength croît avec la longueur et la variété', () => {
  assert.equal(passwordStrength('court'), 0);
  assert.equal(passwordStrength('abcdefgh'), 1);
  assert.equal(passwordStrength('abcdefghijkl'), 2);
  assert.equal(passwordStrength('Abcdef1!'), 2);
  assert.equal(passwordStrength('Abcdefgh1!xy'), 3);
  assert.equal(passwordStrength('a'.repeat(16)), 3);
});
