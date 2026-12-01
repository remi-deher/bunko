// Mise en forme des tâches de téléchargement : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { dayLabel, fractionOf, jobSummary, lastError } from '../../frontend/src/features/jobs/format.js';
import { isActiveJob as isActive } from '../../frontend/src/lib/labels.js';

test('jobSummary résume la sélection et les réglages', () => {
  assert.equal(jobSummary({ selection: '1,2', lecture: 'manga', format: 'cbz', grouping: 'chapitre' }), 'chapitres 1, 2 · manga · CBZ · un fichier par chapitre');
  assert.equal(jobSummary({ selection: '1,2,3,4', lecture: 'webtoon', format: 'les-deux', grouping: 'lots', size: 10 }),
    '4 chapitres (1 à 4) · webtoon · CBZ et PDF · livres de 10 chapitres');
});

test('jobSummary nomme les volumes, seuls ou mêlés à des chapitres', () => {
  const row = selection => ({ selection, lecture: 'manga', format: 'cbz', grouping: 'chapitre' });
  assert.equal(jobSummary(row('10001,10002')), 'volumes 1, 2 · manga · CBZ · un fichier par chapitre');
  assert.equal(jobSummary(row('10001')), 'volume 1 · manga · CBZ · un fichier par chapitre');
  assert.equal(jobSummary(row('10001,10002,10003,10004')), '4 volumes (1 à 4) · manga · CBZ · un fichier par chapitre');
  assert.equal(jobSummary(row('375,10001')), 'volume 1 et chapitre 375 · manga · CBZ · un fichier par chapitre');
  assert.equal(jobSummary(row('374,375,376,10001')), '4 éléments (chapitre 374 à volume 1) · manga · CBZ · un fichier par chapitre');
});

test('lastError garde la dernière ligne d’erreur du journal', () => {
  assert.equal(lastError({ detail: 'début\nErreur réseau\nsuite\nImpossible d’écrire\n' }), 'Impossible d’écrire');
  assert.equal(lastError({ detail: 'tout va bien' }), '');
});

test('fractionOf estime l’avancement, null avant le premier chapitre', () => {
  assert.equal(fractionOf({ chapter_count: 4, progress: {} }), null);
  assert.equal(fractionOf({ chapter_count: 4, progress: { started: 3, image: 5, images: 10 } }), 0.625);
  assert.equal(fractionOf({ chapter_count: 1, progress: { started: 1, image: 10, images: 10 } }), 0.99);
});

test('dayLabel et isActive', () => {
  const now = new Date(2026, 10, 30, 12);
  assert.equal(dayLabel(new Date(2026, 10, 30, 8).getTime() / 1000, now), 'Aujourd’hui');
  assert.equal(dayLabel(new Date(2026, 10, 29, 23).getTime() / 1000, now), 'Hier');
  assert.ok(isActive({ status: 'en cours' }) && isActive({ status: 'en attente' }) && !isActive({ status: 'terminé' }));
});
