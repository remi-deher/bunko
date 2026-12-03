// Libellés affichés pour les valeurs du contrat (`contracts.js`, généré depuis le serveur) et regroupements d'états.
// Fonctions et tables pures, sans dépendance : testées par tests/js/contracts.test.mjs.
import { ACTIVE_JOB_STATUSES, ChapterState, Format, Grouping, JobStatus, LIMITS, Lecture, LibraryLayout } from './contracts.js';

/* ---------- États d'un chapitre ---------- */
// État → [libellé, ton de la pastille d'état].
export const CHAPTER_STATE_LABEL = Object.freeze({
  [ChapterState.DOWNLOADED]: ['Téléchargé', 'done'],
  [ChapterState.RUNNING]: ['En cours', 'run'],
  [ChapterState.PENDING]: ['En attente', 'wait'],
  [ChapterState.ERROR]: ['Erreur', 'err'],
  [ChapterState.INTERRUPTED]: ['Interrompu', 'err'],
  [ChapterState.UNCERTAIN]: ['À vérifier', 'warn'],
  [ChapterState.NONE]: ['Nouveau', 'new'],
});
// « À vérifier » : erreur, interruption ou fichier non confirmé par le suivi.
export const isToCheck = state => state === ChapterState.ERROR || state === ChapterState.INTERRUPTED || state === ChapterState.UNCERTAIN;
// Déjà dans une tâche active.
export const isQueued = state => state === ChapterState.RUNNING || state === ChapterState.PENDING;
// Des images du chapitre sont enregistrées (lisibles sans la source).
export const hasLocalImages = state => state === ChapterState.DOWNLOADED || state === ChapterState.UNCERTAIN;

/* ---------- Tâches de téléchargement ---------- */
// Statut → [libellé, ton de la pastille d'état].
export const JOB_STATUS_LABEL = Object.freeze({
  [JobStatus.PENDING]: ['En attente', 'wait'],
  [JobStatus.RUNNING]: ['En cours', 'run'],
  [JobStatus.DONE]: ['Terminée', 'done'],
  [JobStatus.INTERRUPTED]: ['Interrompue', 'err'],
  [JobStatus.CANCELLED]: ['Annulée', 'warn'],
  [JobStatus.ERROR]: ['Erreur', 'err'],
});
export const isActiveJob = row => ACTIVE_JOB_STATUSES.includes(row.status);
// Arrêtée avant la fin, à la demande ou par un arrêt du serveur : « Reprendre ».
export const isStoppedJob = row => row.status === JobStatus.INTERRUPTED || row.status === JobStatus.CANCELLED;

/* ---------- Options d'un téléchargement ---------- */
export const LECTURE_OPTIONS = Object.freeze([
  { value: Lecture.WEBTOON, label: 'Webtoon', title: 'Défilement vertical' },
  { value: Lecture.MANGA, label: 'Manga', title: 'Pages, de droite à gauche' },
]);
export const FORMAT_OPTIONS = Object.freeze([
  { value: Format.CBZ, label: 'CBZ' },
  { value: Format.PDF, label: 'PDF' },
  { value: Format.BOTH, label: 'Les deux' },
]);
export const GROUPING_OPTIONS = Object.freeze([
  { value: Grouping.CHAPTER, label: 'Un fichier par chapitre' },
  { value: Grouping.ALL, label: 'Un seul livre pour la sélection' },
  { value: Grouping.BATCHES, label: 'Plusieurs livres' },
]);
// Rangement des fichiers d'une bibliothèque (nouvelles séries).
export const LAYOUT_OPTIONS = Object.freeze([
  { value: LibraryLayout.BUNKO, label: 'Bunko (images et livres)' },
  { value: LibraryLayout.READER, label: 'Komga / Kavita (un dossier par série)' },
]);
// Formats dans une phrase : « CBZ et PDF ».
export const FORMAT_TEXT = Object.freeze({ [Format.CBZ]: 'CBZ', [Format.PDF]: 'PDF', [Format.BOTH]: 'CBZ et PDF' });
// Regroupement dans une phrase : « un fichier par chapitre », « livres de 10 chapitres ».
export function groupingText(grouping, size) {
  if (grouping === Grouping.CHAPTER) return 'un fichier par chapitre';
  if (grouping === Grouping.ALL) return 'un seul livre';
  return `livres de ${size} chapitres`;
}

/* ---------- Réglages de l'interface (valeurs : SETTINGS du contrat) ---------- */
export const THEME_LABEL = Object.freeze({ auto: 'auto', light: 'clair', dark: 'sombre' });
export const SORT_OPTIONS = Object.freeze([
  { value: 'recent', label: 'Récemment ajoutées' },
  { value: 'az', label: 'Titre A → Z' },
  { value: 'unread', label: 'Non lues / nouveautés' },
  { value: 'chapters', label: 'Plus de chapitres' },
]);
export const VIEW_OPTIONS = Object.freeze([
  { value: 'grid', label: 'Grille', icon: 'grid' },
  { value: 'list', label: 'Liste', icon: 'list' },
  { value: 'compact', label: 'Compact', icon: 'compact' },
]);
export const READER_LAYOUT_OPTIONS = Object.freeze([
  { value: 'auto', label: 'Auto', icon: 'wand' },
  { value: 'single', label: '1 page', icon: 'page' },
  { value: 'double', label: '2 pages', icon: 'spread' },
  { value: 'vertical', label: 'Vertical', icon: 'vertical' },
]);
export const READER_DIRECTION_OPTIONS = Object.freeze([
  { value: 'ltr', label: 'Vers la droite', icon: 'arrow-right' },
  { value: 'rtl', label: 'Vers la gauche', icon: 'arrow-left' },
]);
export const READER_FIT_OPTIONS = Object.freeze([
  { value: 'screen', label: 'Écran', icon: 'fullscreen' },
  { value: 'width', label: 'Largeur', icon: 'fit-width' },
  { value: 'height', label: 'Hauteur', icon: 'fit-height' },
  { value: 'real', label: 'Réel', icon: 'zoom' },
]);

/* ---------- Bornes ---------- */
// Entier compris dans les bornes du contrat (`LIMITS.batchSize`…).
export const withinLimits = (n, limits) => Number.isInteger(n) && n >= limits.min && n <= limits.max;
export const validBatchSize = n => withinLimits(n, LIMITS.batchSize);
