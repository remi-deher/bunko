"""Énumérations métier partagées entre la base SQLite, les services et les contrats d'API."""

from enum import StrEnum


class Format(StrEnum):
    CBZ = 'cbz'
    PDF = 'pdf'
    BOTH = 'les-deux'


class Lecture(StrEnum):
    MANGA = 'manga'
    WEBTOON = 'webtoon'


class Grouping(StrEnum):
    CHAPTER = 'chapitre'
    ALL = 'ensemble'
    BATCHES = 'lots'


class ReadKind(StrEnum):
    BOOK = 'book'
    IMAGES = 'images'
    PREVIEW = 'preview'


class BookKind(StrEnum):
    CHAPTER = 'chapitre'
    GROUPED = 'regroupement'
    OTHER = 'autre'


class JobStatus(StrEnum):
    PENDING = 'en attente'
    RUNNING = 'en cours'
    DONE = 'terminé'
    INTERRUPTED = 'interrompu'
    CANCELLED = 'annulé'
    ERROR = 'erreur'


ACTIVE_JOB_STATUSES: tuple[JobStatus, ...] = (JobStatus.PENDING, JobStatus.RUNNING)
RETRYABLE_JOB_STATUSES: tuple[JobStatus, ...] = (JobStatus.INTERRUPTED, JobStatus.CANCELLED, JobStatus.ERROR)


class ChapterState(StrEnum):
    DOWNLOADED = 'telecharge'
    RUNNING = 'en-cours'
    PENDING = 'en-attente'
    UNCERTAIN = 'incertain'
    ERROR = 'erreur'
    INTERRUPTED = 'interrompu'
    NONE = 'aucun'


CHAPTER_STATE_RANK: tuple[ChapterState, ...] = (
    ChapterState.DOWNLOADED,
    ChapterState.RUNNING,
    ChapterState.PENDING,
    ChapterState.UNCERTAIN,
    ChapterState.ERROR,
    ChapterState.INTERRUPTED,
    ChapterState.NONE,
)


class RefreshStatus(StrEnum):
    RUNNING = 'running'
    DONE = 'done'
    ERROR = 'error'
    CANCELLED = 'cancelled'


class RefreshPhase(StrEnum):
    OPEN = 'open'
    LOADING = 'loading'
    CHALLENGE = 'challenge'
    PAGES = 'pages'
    FINISH = 'finish'


class EventType(StrEnum):
    CONNECTED = 'connected'
    JOB_UPDATED = 'job.updated'
    JOB_PROGRESS = 'job.progress'
    REFRESH_UPDATED = 'refresh.updated'
    LIBRARY_UPDATED = 'library.updated'
    SERIES_NEW_CHAPTERS = 'series.new_chapters'
    FOLLOW_NOTE = 'follow.note'


ALLOWED_SETTINGS: dict[str, tuple[str, ...]] = {
    'theme': ('auto', 'light', 'dark'),
    'sort': ('recent', 'az', 'unread', 'chapters'),
    'mode': ('scroll', 'page', 'page-rtl'),
    'view': ('grid', 'list', 'compact'),
    'library': ('all',),  # ou l'identifiant d'une bibliothèque existante : validé par `save_setting`
}
