// Tests de la logique pure de l'interface : `node --test tests/js/*.test.mjs`
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  VOLUME_BASE, activeLibraryId, chapterName, chapterNumber, describe, isVolume, lowerName, matchesNumber, splitUnits, unitNoun, folderName, followLabel, followSummary,
  groupLink, libraryFilter, parseHash, parseRange, pathCrumbs, planText,
  quietValue, rebuildJobs, relTime, resolveReading, seriesLink, spreadPages, spreadStart, spreadStep, spreads, shouldFlushProgress, singlePageBooks, splitQuiet,
} from '../../frontend/src/lib/logic.js';
import { fmtDuration, fmtSize, norm, plural, titleKey } from '../../frontend/src/lib/util.js';

test('plural accorde le mot au nombre', () => {
  assert.equal(plural(0, 'chapitre', 'chapitres'), '0 chapitre');
  assert.equal(plural(1, 'chapitre', 'chapitres'), '1 chapitre');
  assert.equal(plural(2, 'chapitre', 'chapitres'), '2 chapitres');
});

test('titleKey ignore casse, accents et ponctuation mais distingue les séries', () => {
  assert.equal(norm('Élève'), 'eleve');
  assert.equal(titleKey('Solo  Leveling!'), titleKey('solo leveling'));
  assert.equal(titleKey('Épée-Magique'), titleKey('epee magique'));
  assert.notEqual(titleKey('Ma série'), titleKey('Ma série (Remake)'));
  // mentions de langue ou de format et article initial : ignorés
  assert.equal(titleKey('Overgeared (VF)'), titleKey('Overgeared'));
  assert.equal(titleKey('Overgeared [Manga]'), titleKey('overgeared'));
  assert.equal(titleKey('The Beginning After the End'), titleKey('Beginning After the End'));
  assert.equal(titleKey('L’Attaque des Titans'), titleKey('Attaque des Titans'));
  assert.equal(titleKey('Les Carnets de l’apothicaire'), titleKey('Carnets de l’apothicaire'));
  // jamais de rapprochement flou : sous-titre ou suite = autre série
  assert.notEqual(titleKey('Solo Leveling'), titleKey('Solo Leveling: Ragnarok'));
  assert.notEqual(titleKey('Overgeared'), titleKey('Overgeared 2'));
  assert.equal(titleKey('(VF)'), '');
});

test('fmtSize et fmtDuration', () => {
  assert.equal(fmtSize(999), '1 Ko');
  assert.equal(fmtSize(250_000), '250 Ko');
  assert.equal(fmtSize(1_500_000), '1,5 Mo');
  assert.equal(fmtSize(2_340_000_000), '2,3 Go');
  assert.equal(fmtDuration(30), 'moins d’une minute');
  assert.equal(fmtDuration(120), '2 min');
  assert.equal(fmtDuration(3660), '1 h 01 min');
});

test('parseRange lit plages, valeurs seules, tirets longs et point-virgule', () => {
  assert.deepEqual(parseRange('1-20'), [[1, 20]]);
  assert.deepEqual(parseRange('1-5, 8, 12.5'), [[1, 5], [8, 8], [12.5, 12.5]]);
  assert.deepEqual(parseRange('2–4'), [[2, 4]]);
  assert.deepEqual(parseRange('5; 8'), [[5, 5], [8, 8]]);
  assert.deepEqual(parseRange(' 3 - 7 '), [[3, 7]]);
});

test('parseRange refuse les saisies invalides avec un message lisible', () => {
  assert.throws(() => parseRange(''), /Saisissez une plage/);
  assert.throws(() => parseRange(' , '), /Saisissez une plage/);
  assert.throws(() => parseRange('abc'), /n’est pas valide/);
  assert.throws(() => parseRange('1-2-3'), /n’est pas valide/);
  assert.throws(() => parseRange('5-3'), /à l’envers/);
});

test('describe regroupe les chapitres consécutifs selon l’ordre de la fiche', () => {
  const chapters = ['1', '2', '3', '4', '5', '6', '10.5'];
  assert.equal(describe(chapters, ['2']), 'chapitre 2');
  assert.equal(describe(chapters, ['1', '2', '3', '5']), 'chapitres 1 à 3, 5');
  assert.equal(describe(chapters, ['5', '3', '1', '2']), 'chapitres 1 à 3, 5', 'ordre de saisie ignoré');
  assert.equal(describe(chapters, ['6', '10.5']), 'chapitres 6 à 10.5', '10.5 suit 6 dans la fiche');
  const ten = Array.from({ length: 10 }, (_, i) => String(i + 1));
  assert.equal(describe(ten, ['1', '3', '5', '7', '9']), 'chapitres 1, 3, 5, 7 … (5 plages)');
});

// --- Fiche unifiée : texte de la répartition renvoyée par POST /api/jobs/plan (règles testées côté serveur) ---
const MO = 'https://mangas-origines.fr/oeuvre/x/';
const EPS = 'https://epsilonsoft.to/serie/x';
const srcOf = { [MO]: 'Mangas Origines', [EPS]: 'EpsilonSoft' };

test('planText résume la répartition', () => {
  assert.equal(planText({ plan: { [MO]: ['1', '3'], [EPS]: ['4'] }, order: [MO, EPS], skipped: [], srcOf }),
    '2 chapitres depuis Mangas Origines · 1 chapitre depuis EpsilonSoft (repli)');
  assert.equal(planText({ plan: {}, order: [MO, EPS], skipped: [{ chapter: '1', reason: 'déjà dans une tâche active' }, { chapter: '2', reason: 'déjà dans une tâche active' }], srcOf }),
    '2 chapitres ignorés (déjà dans une tâche active)');
  assert.equal(planText({ plan: {}, order: [MO, EPS], skipped: [], srcOf }), 'Rien à télécharger.');
});

test('relTime exprime le passé et le futur proches', () => {
  const now = 1_000_000;
  assert.equal(relTime(now - 10, now), 'à l’instant');
  assert.equal(relTime(now + 10, now), 'dans un instant');
  assert.equal(relTime(now - 300, now), 'il y a 5 min');
  assert.equal(relTime(now + 2 * 3600, now), 'dans 2 h');
  assert.equal(relTime(now - 86400, now), 'il y a 1 jour');
  assert.equal(relTime(now - 3 * 86400, now), 'il y a 3 jours');
});

test('heures calmes : analyse et assemblage', () => {
  assert.deepEqual(splitQuiet('23-7'), [23, 7]);
  for (const bad of [null, '', 'x', '8-8', '25-3', '1-2-3']) assert.equal(splitQuiet(bad), null);
  assert.equal(quietValue('23', '7'), '23-7');
  assert.equal(quietValue('', '7'), '');
  assert.equal(quietValue('23', ''), '');
});

test('followLabel résume le suivi d’une fiche ou d’un groupe', () => {
  const now = 1_000_000;
  assert.equal(followLabel([{ follow: false }], now), '');
  assert.equal(followLabel([{ follow: true, last_check: null }], now), 'Série suivie · Pas encore vérifiée.');
  assert.equal(followLabel([{ follow: true, last_check: now - 7200 }], now), 'Série suivie · Dernière vérification il y a 2 h.');
  assert.equal(
    followLabel([{ follow: true, last_check: now - 60 }, { follow: false }], now),
    'Série suivie (1 source sur 2) · Dernière vérification il y a 1 min.',
  );
});

test('followSummary décrit le panneau de réglages', () => {
  const now = 1_000_000, on = { enabled: true };
  assert.equal(followSummary({ settings: { enabled: false }, series: [] }, now), 'Désactivé');
  assert.equal(followSummary({ settings: on, series: [] }, now), 'Aucune série suivie');
  assert.equal(followSummary({ settings: on, series: [{}], next_check: null }, now), '1 série suivie · prochaine vérification bientôt');
  assert.equal(followSummary({ settings: on, series: [{}, {}], next_check: now + 3 * 3600 }, now), '2 séries suivies · prochaine vérification dans 3 h');
  assert.equal(followSummary({ settings: on, series: [{}], next_check: now - 500 }, now), '1 série suivie · prochaine vérification bientôt');
  assert.equal(
    followSummary({ settings: on, series: [{ alert: 'x' }, {}, { alert: 'y' }], next_check: now + 3600 }, now),
    '3 séries suivies · prochaine vérification dans 1 h · ⚠ 2 séries en échec',
  );
});

test('libraryFilter ne garde que la bibliothèque active', () => {
  const rows = [{ url: 'a', library_id: 1 }, { url: 'b', library_id: 2 }, { url: 'c', library_id: 1 }];
  assert.deepEqual(libraryFilter(rows, 1).map(r => r.url), ['a', 'c']);
  assert.deepEqual(libraryFilter(rows, 2).map(r => r.url), ['b']);
  assert.equal(libraryFilter(rows, 'all'), rows);
  assert.equal(libraryFilter(rows, null), rows);
  assert.deepEqual(libraryFilter(rows, 3), []);
});

test('activeLibraryId retombe sur « all » si la bibliothèque mémorisée n’existe plus', () => {
  const libs = [{ id: 1 }, { id: 4 }];
  assert.equal(activeLibraryId('4', libs), 4);
  assert.equal(activeLibraryId('all', libs), 'all');
  assert.equal(activeLibraryId(undefined, libs), 'all');
  assert.equal(activeLibraryId('9', libs), 'all');
  assert.equal(activeLibraryId('abc', libs), 'all');
  assert.equal(activeLibraryId('4', []), 'all');
});

test('pathCrumbs et folderName', () => {
  assert.deepEqual(pathCrumbs('/'), [{ name: '/', path: '/' }]);
  assert.deepEqual(pathCrumbs('/data/Mangas/'), [{ name: '/', path: '/' }, { name: 'data', path: '/data' }, { name: 'Mangas', path: '/data/Mangas' }]);
  assert.equal(folderName('/data/Mangas/'), 'Mangas');
  assert.equal(folderName('/'), '');
});

test('parseHash, seriesLink et groupLink', () => {
  assert.deepEqual(parseHash(''), { page: 'decouvrir', param: null });
  assert.deepEqual(parseHash('#/bibliotheque'), { page: 'bibliotheque', param: null });
  assert.deepEqual(parseHash('#/groupe/12'), { page: 'groupe', param: 12 });
  const u = 'https://mangas-origines.fr/oeuvre/solo-leveling/';
  assert.deepEqual(parseHash(seriesLink(u)), { page: 'serie', param: u });
  assert.equal(groupLink(7), '#/groupe/7');
});

test('shouldFlushProgress ne vide immédiatement que sur changement de série, chapitre ou livre', () => {
  const pending = { url: 'https://a/s', kind: 'book', name: 'chapitre-001', chapter: '1', page: 3 };
  assert.equal(shouldFlushProgress(null, 'https://a/s', pending), false);
  assert.equal(shouldFlushProgress(pending, 'https://a/s', { kind: 'book', name: 'chapitre-001', chapter: '1', page: 4 }), false);
  assert.equal(shouldFlushProgress(pending, 'https://a/s', { kind: 'book', name: 'chapitre-002', chapter: '2', page: 0 }), true);
  assert.equal(shouldFlushProgress(pending, 'https://b/s', { kind: 'book', name: 'chapitre-001', chapter: '1', page: 0 }), true);
});

const book = (chapter, pages, formats = ['cbz'], extra = {}) => ({
  kind: 'chapitre', chapters: [chapter], pages, files: formats.map(format => ({ format })), ...extra,
});

test('singlePageBooks ne retient que les livres de chapitre à une seule planche', () => {
  const books = [book('1', 1), book('2', 40), book('3', null), { ...book('4', 1), kind: 'regroupement' }, { kind: 'chapitre', chapters: ['5'], files: [] }];
  assert.deepEqual(singlePageBooks(books).map(b => b.chapters[0]), ['1']);
  assert.deepEqual(singlePageBooks(undefined), []);
});

test('rebuildJobs regroupe par fiche et par format, sans créer de format absent', () => {
  const jobs = rebuildJobs([
    book('1', 1), book('2', 1), book('3', 1, ['cbz', 'pdf']), book('4', 1, ['pdf']),
    book('9', 1, ['cbz'], { url: 'https://autre/serie/' }),
  ], 'https://moi/serie/');
  assert.deepEqual(jobs, [
    { url: 'https://moi/serie/', format: 'cbz', chapters: ['1', '2'] },
    { url: 'https://moi/serie/', format: 'les-deux', chapters: ['3'] },
    { url: 'https://moi/serie/', format: 'pdf', chapters: ['4'] },
    { url: 'https://autre/serie/', format: 'cbz', chapters: ['9'] },
  ]);
  assert.deepEqual(rebuildJobs([], 'x'), []);
});

test('un volume se nomme et se décrit comme tel, sans arrondi flottant', () => {
  assert.equal(VOLUME_BASE, 10000);
  assert.equal(chapterName('12'), 'Chapitre 12');
  assert.equal(chapterName('10003'), 'Volume 3');
  assert.equal(chapterName('10002.1'), 'Volume 2.1');
  assert.equal(lowerName('10003'), 'volume 3');
  assert.equal(chapterNumber('10042'), '42');
  assert.equal(isVolume('9999.5'), false);
  assert.deepEqual(unitNoun(['1', '2']), ['chapitre', 'chapitres']);
  assert.deepEqual(unitNoun(['10001', '10002']), ['volume', 'volumes']);
  assert.deepEqual(unitNoun(['1', '10001']), ['élément', 'éléments']);
});

test('describe nomme les volumes et les chapitres, chacun dans sa propre phrase', () => {
  const all = ['1', '2', '3', '10001', '10002'];
  assert.equal(describe(all, ['10001', '10002']), 'volumes 1 à 2');
  assert.equal(describe(all, ['10002']), 'volume 2');
  assert.equal(describe(all, ['1', '2', '3']), 'chapitres 1 à 3');
  assert.equal(describe(all, ['3', '10001']), 'volume 1 et chapitre 3', 'jamais de plage à cheval sur les deux');
  assert.equal(describe(all, ['1', '2', '10001', '10002']), 'volumes 1 à 2 et chapitres 1 à 2');
});

test('splitUnits sépare volumes et chapitres en gardant l’ordre de la fiche', () => {
  assert.deepEqual(splitUnits(['1', '2', '10001', '10002']), { volumes: ['10001', '10002'], chapters: ['1', '2'] });
  assert.deepEqual(splitUnits(['10003', '10001']), { volumes: ['10003', '10001'], chapters: [] });
  assert.deepEqual(splitUnits([]), { volumes: [], chapters: [] });
});

test('matchesNumber filtre sur le numéro affiché, jamais sur la clé interne d’un volume', () => {
  assert.equal(matchesNumber('10003', '3'), true);
  assert.equal(matchesNumber('10003', '10003'), false);
  assert.equal(matchesNumber('10030', '3'), true);
  assert.equal(matchesNumber('30', '3'), true);
  assert.equal(matchesNumber('4', '3'), false);
  assert.equal(matchesNumber('12.5', '12'), true);
  assert.equal(matchesNumber('7', ''), true);
});

test('filtres à pastilles, nouveaux chapitres et tâches ajoutées', async () => {
  const { applyFilter, filterCounts, jobsAddedText, newChaptersText } = await import('../../frontend/src/lib/logic.js');
  const filters = [{ key: 'all', label: 'Toutes', test: () => true }, { key: 'even', label: 'Paires', test: n => n % 2 === 0 }];
  assert.deepEqual(filterCounts(filters, [1, 2, 3, 4]), [{ key: 'all', label: 'Toutes', count: 4 }, { key: 'even', label: 'Paires', count: 2 }]);
  assert.deepEqual(applyFilter(filters, 'even', [1, 2, 3, 4]), [2, 4]);
  assert.deepEqual(applyFilter(filters, 'inconnu', [1, 2]), [1, 2]);  // clé inconnue : premier filtre
  assert.equal(newChaptersText({ title: 'Ma série', chapters: ['12', '13'] }), 'Ma série : 2 nouveaux chapitres (12, 13)');
  assert.equal(newChaptersText({ title: 'S', chapters: ['1', '2', '3', '4'] }), 'S : 4 nouveaux chapitres (1, 2, 3…)');
  assert.equal(jobsAddedText([5]), 'Tâche n°5 ajoutée.');
  assert.equal(jobsAddedText([5, 6], 2), '2 tâches ajoutées (n°5, n°6). 2 chapitres ignorés.');
});

test('classes CSS, mot accordé et nombre décimal', async () => {
  const { cx, fmtDecimal, fmtSize, word } = await import('../../frontend/src/lib/util.js');
  assert.equal(cx('btn', false, undefined, 'btn--sm', ''), 'btn btn--sm');
  assert.equal(`3 ${word(3, 'lu', 'lus')}`, '3 lus');
  assert.equal(word(1, 'lu', 'lus'), 'lu');
  assert.equal(fmtDecimal(1.25), '1,3');
  assert.equal(fmtDecimal(2, 1), '2,0');
  assert.equal(fmtSize(1.5e9), '1,5 Go');
});

test('double page : la couverture reste seule, puis les pages vont par deux', () => {
  assert.deepEqual(spreadPages(0, 6, true), [0]);
  assert.deepEqual(spreadPages(2, 6, true), [1, 2]);
  assert.deepEqual(spreadPages(5, 6, true), [5]);  // dernière page seule quand le nombre est pair
  assert.equal(spreadStart(4, true), 3);
  assert.equal(spreadStep(0, 1, 6, true), 1);
  assert.equal(spreadStep(1, 1, 6, true), 3);
  assert.equal(spreadStep(3, -1, 6, true), 1);
  assert.equal(spreadStep(1, -1, 6, true), 0);
});

test('double page sans couverture : les pages vont par deux dès la première', () => {
  assert.deepEqual(spreadPages(0, 5, false), [0, 1]);
  assert.deepEqual(spreadPages(3, 5, false), [2, 3]);
  assert.deepEqual(spreadPages(4, 5, false), [4]);
  assert.equal(spreadStep(0, 1, 5, false), 2);
  assert.equal(spreadStep(4, 1, 5, false), 4);
  assert.equal(spreadStep(2, -1, 5, false), 0);
});

test('réglages de lecture : lecture en cours, puis série, puis général, puis le livre', () => {
  assert.deepEqual(resolveReading({}, {}, {}, false), { layout: 'vertical', direction: 'ltr', fit: 'screen', cover: true });
  assert.equal(resolveReading({}, {}, {}, true).layout, 'single');
  assert.equal(resolveReading({}, {}, {}, true).direction, 'rtl');
  assert.equal(resolveReading({}, {}, { mode: 'double-rtl' }, false).layout, 'double');
  assert.equal(resolveReading({}, {}, { mode: 'scroll', layout: 'auto' }, true).layout, 'auto');
  const view = resolveReading({ fit: 'real' }, { fit: 'width', direction: 'ltr', cover: 'off' }, { fit: 'height', layout: 'double' }, true);
  assert.deepEqual(view, { layout: 'double', direction: 'ltr', fit: 'real', cover: false });
});

test('double page : une planche large reste seule et les paires se recalent après elle', () => {
  const wide = new Set([3]);
  assert.deepEqual(spreads(7, true, wide), [[0], [1, 2], [3], [4, 5], [6]]);
  assert.deepEqual(spreads(5, false, new Set([1])), [[0], [1], [2, 3], [4]]);
  assert.equal(spreadStep(3, 1, 7, true, wide), 4);
  assert.equal(spreadStep(4, -1, 7, true, wide), 3);
  assert.deepEqual(spreadPages(5, 7, true, wide), [4, 5]);
});
