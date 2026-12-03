// Fichier généré par `python -m bunko.contracts.export` à partir de src/bunko/contracts : ne pas modifier à la main.
// Valeurs échangées avec le serveur (énumérations métier, réglages, bornes des formulaires).

// Formats de fichier d’un téléchargement.
export const Format = Object.freeze({
  CBZ: 'cbz',
  PDF: 'pdf',
  BOTH: 'les-deux',
});

// Sens de lecture des livres créés.
export const Lecture = Object.freeze({
  MANGA: 'manga',
  WEBTOON: 'webtoon',
});

// Regroupement des chapitres en livres.
export const Grouping = Object.freeze({
  CHAPTER: 'chapitre',
  ALL: 'ensemble',
  BATCHES: 'lots',
});

// Rangement des fichiers d’une bibliothèque (nouvelles séries).
export const LibraryLayout = Object.freeze({
  BUNKO: 'bunko',
  READER: 'lecteur',
});

// Ce que la visionneuse ouvre : livre, images enregistrées ou aperçu en ligne.
export const ReadKind = Object.freeze({
  BOOK: 'book',
  IMAGES: 'images',
  PREVIEW: 'preview',
});

// Nature d’un livre présent sur le disque.
export const BookKind = Object.freeze({
  CHAPTER: 'chapitre',
  GROUPED: 'regroupement',
  OTHER: 'autre',
});

// États d’une tâche de téléchargement.
export const JobStatus = Object.freeze({
  PENDING: 'en attente',
  RUNNING: 'en cours',
  DONE: 'terminé',
  INTERRUPTED: 'interrompu',
  CANCELLED: 'annulé',
  ERROR: 'erreur',
});

// États d’un chapitre (ou d’un volume) dans une fiche.
export const ChapterState = Object.freeze({
  DOWNLOADED: 'telecharge',
  RUNNING: 'en-cours',
  PENDING: 'en-attente',
  UNCERTAIN: 'incertain',
  ERROR: 'erreur',
  INTERRUPTED: 'interrompu',
  NONE: 'aucun',
});

// États d’une actualisation de la liste des chapitres.
export const RefreshStatus = Object.freeze({
  RUNNING: 'running',
  DONE: 'done',
  ERROR: 'error',
  CANCELLED: 'cancelled',
});

// Étapes d’une actualisation en cours.
export const RefreshPhase = Object.freeze({
  OPEN: 'open',
  LOADING: 'loading',
  CHALLENGE: 'challenge',
  PAGES: 'pages',
  FINISH: 'finish',
});

// Événements du flux temps réel /api/events.
export const EventType = Object.freeze({
  CONNECTED: 'connected',
  JOB_UPDATED: 'job.updated',
  JOB_PROGRESS: 'job.progress',
  REFRESH_UPDATED: 'refresh.updated',
  LIBRARY_UPDATED: 'library.updated',
  SERIES_NEW_CHAPTERS: 'series.new_chapters',
  FOLLOW_NOTE: 'follow.note',
});

// Tâches encore actives (en attente ou en cours).
export const ACTIVE_JOB_STATUSES = Object.freeze(['en attente', 'en cours']);

// Tâches que « Reprendre » ou « Réessayer » relance.
export const RETRYABLE_JOB_STATUSES = Object.freeze(['interrompu', 'annulé', 'erreur']);

// États de chapitre, du meilleur au moins bon.
export const CHAPTER_STATE_RANK = Object.freeze(['telecharge', 'en-cours', 'en-attente', 'incertain', 'erreur', 'interrompu', 'aucun']);

// Réglages de l’interface et leurs valeurs.
export const SETTINGS = Object.freeze({
  theme: Object.freeze(['auto', 'light', 'dark']),
  sort: Object.freeze(['recent', 'az', 'unread', 'chapters']),
  mode: Object.freeze(['scroll', 'page', 'page-rtl', 'double', 'double-rtl']),
  layout: Object.freeze(['', 'auto', 'single', 'double', 'vertical']),
  direction: Object.freeze(['', 'ltr', 'rtl']),
  fit: Object.freeze(['screen', 'width', 'height', 'real']),
  cover: Object.freeze(['on', 'off']),
  autohide: Object.freeze(['on', 'off']),
  view: Object.freeze(['grid', 'list', 'compact']),
  library: Object.freeze(['all']),
  preview_height: Object.freeze(['4800', '9600', '24000', '48000', '96000', '128000']),
  disabled_sources: Object.freeze([]),
});

// Bornes des formulaires (validées aussi par le serveur).
export const LIMITS = Object.freeze({
  batchSize: Object.freeze({ min: 1, max: 1000, default: 10 }),
  followIntervalHours: Object.freeze({ min: 1, max: 168, default: 6 }),
  followMaxChapters: Object.freeze({ min: 1, max: 200, default: 20 }),
  passwordLength: Object.freeze({ min: 8, max: 256, default: null }),
  readerPage: Object.freeze({ min: 0, max: 100000, default: null }),
  seenCount: Object.freeze({ min: 0, max: 100000, default: null }),
});

// Options par défaut d’un téléchargement.
export const JOB_DEFAULTS = Object.freeze({
  format: 'cbz',
  lecture: 'webtoon',
  grouping: 'chapitre',
  size: 10,
});

// Clé d’un volume parmi les chapitres : VOLUME_BASE + numéro (bunko.naming).
export const VOLUME_BASE = 10000;
