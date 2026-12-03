// Contrat partagé avec le serveur (`frontend/src/lib/contracts.js`, généré) et libellés de l'interface :
// `node --test tests/js/*.test.mjs`. La fraîcheur du fichier généré est vérifiée côté Python (tests/test_contracts.py).
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { ChapterState, Format, Grouping, JobStatus, LIMITS, Lecture, LibraryLayout, SETTINGS } from '../../frontend/src/lib/contracts.js';
import {
  CHAPTER_STATE_LABEL, FORMAT_OPTIONS, FORMAT_TEXT, GROUPING_OPTIONS, JOB_STATUS_LABEL, LAYOUT_OPTIONS, LECTURE_OPTIONS, READER_DIRECTION_OPTIONS, READER_FIT_OPTIONS, READER_LAYOUT_OPTIONS,
  SORT_OPTIONS, THEME_LABEL, VIEW_OPTIONS, groupingText, hasLocalImages, isActiveJob, isQueued, isStoppedJob, isToCheck, validBatchSize,
} from '../../frontend/src/lib/labels.js';

const values = options => options.map(o => o.value).sort();
const sorted = obj => Object.values(obj).sort();

test('chaque valeur du contrat a son libellé', () => {
  assert.deepEqual(Object.keys(CHAPTER_STATE_LABEL).sort(), sorted(ChapterState));
  assert.deepEqual(Object.keys(JOB_STATUS_LABEL).sort(), sorted(JobStatus));
  assert.deepEqual(Object.keys(FORMAT_TEXT).sort(), sorted(Format));
  assert.deepEqual(values(FORMAT_OPTIONS), sorted(Format));
  assert.deepEqual(values(LECTURE_OPTIONS), sorted(Lecture));
  assert.deepEqual(values(LAYOUT_OPTIONS), sorted(LibraryLayout));
  assert.deepEqual(values(GROUPING_OPTIONS), sorted(Grouping));
});

test('les choix de réglages sont exactement ceux que le serveur accepte', () => {
  assert.deepEqual(Object.keys(THEME_LABEL).sort(), [...SETTINGS.theme].sort());
  assert.deepEqual(values(SORT_OPTIONS), [...SETTINGS.sort].sort());
  assert.deepEqual(values(VIEW_OPTIONS), [...SETTINGS.view].sort());
  assert.deepEqual(values(READER_LAYOUT_OPTIONS), SETTINGS.layout.filter(Boolean).sort());
  assert.deepEqual(values(READER_DIRECTION_OPTIONS), SETTINGS.direction.filter(Boolean).sort());
  assert.deepEqual(values(READER_FIT_OPTIONS), [...SETTINGS.fit].sort());
});

test('regroupements d’états', () => {
  assert.ok([ChapterState.ERROR, ChapterState.INTERRUPTED, ChapterState.UNCERTAIN].every(isToCheck));
  assert.ok(![ChapterState.DOWNLOADED, ChapterState.NONE, ChapterState.RUNNING].some(isToCheck));
  assert.ok(isQueued(ChapterState.RUNNING) && isQueued(ChapterState.PENDING) && !isQueued(ChapterState.DOWNLOADED));
  assert.ok(hasLocalImages(ChapterState.DOWNLOADED) && hasLocalImages(ChapterState.UNCERTAIN) && !hasLocalImages(ChapterState.ERROR));
  assert.ok(isActiveJob({ status: JobStatus.PENDING }) && !isActiveJob({ status: JobStatus.DONE }));
  assert.ok(isStoppedJob({ status: JobStatus.CANCELLED }) && isStoppedJob({ status: JobStatus.INTERRUPTED }) && !isStoppedJob({ status: JobStatus.ERROR }));
});

test('bornes et textes des options', () => {
  assert.ok(validBatchSize(LIMITS.batchSize.min) && validBatchSize(LIMITS.batchSize.max));
  assert.ok(!validBatchSize(LIMITS.batchSize.max + 1) && !validBatchSize(0) && !validBatchSize(NaN) && !validBatchSize(1.5));
  assert.equal(groupingText(Grouping.BATCHES, 10), 'livres de 10 chapitres');
  assert.equal(FORMAT_TEXT[Format.BOTH], 'CBZ et PDF');
});

test('le contrat est figé', () => {
  assert.throws(() => { 'use strict'; ChapterState.NONE = 'x'; });
  assert.ok(Object.isFrozen(LIMITS.batchSize));
});
