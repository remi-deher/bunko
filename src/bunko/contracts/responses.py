"""Contrats de sortie de l'API HTTP (réponses JSON validées et exposées dans OpenAPI)."""

from typing import Literal

from pydantic import BaseModel, Field, model_serializer

from bunko.contracts.enums import (
    BookKind,
    ChapterState,
    EventType,
    Format,
    Grouping,
    JobStatus,
    Lecture,
    LibraryLayout,
    ReadKind,
    RefreshPhase,
    RefreshStatus,
)
from bunko.contracts.limits import FOLLOW_MAX_CHAPTERS, PASSWORD_LENGTH


# --- Réponses génériques et erreurs ------------------------------------------
class ErrorOut(BaseModel):
    detail: str


class AckOut(BaseModel):
    ok: Literal[True] = True


class AuthSessionOut(BaseModel):
    auth: bool
    authenticated: bool
    setup_required: bool = False  # aucun mot de passe : l'assistant de premier lancement doit s'ouvrir
    password_source: Literal['env', 'file', 'none'] | None = None  # None quand l'authentification est désactivée
    min_length: int = PASSWORD_LENGTH.min


class IdOut(BaseModel):
    id: int


# --- Sources et recherche ----------------------------------------------------
class SourceInfoOut(BaseModel):
    id: str
    name: str
    short: str
    needs_browser: bool
    can_preview: bool


class SearchHitOut(BaseModel):
    url: str
    title: str
    source: str
    cover: str | None = None
    chapters: int | None = None


class SearchSourceSummaryOut(BaseModel):
    name: str
    ok: bool
    count: int
    error: str | None = None


class SearchAllOut(BaseModel):
    results: list[SearchHitOut] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    sources: list[SearchSourceSummaryOut] = Field(default_factory=list)


class SourceSearchOut(BaseModel):
    name: str
    ok: bool
    count: int
    results: list[SearchHitOut] = Field(default_factory=list)
    error: str | None = None
    cached: bool
    ms: int


# --- Livres et états de chapitres --------------------------------------------
class BookFileOut(BaseModel):
    name: str
    format: str
    size: int


class BookOut(BaseModel):
    name: str
    files: list[BookFileOut]
    size: int
    modified: float
    kind: BookKind
    chapters: list[str]
    pages: int | None = None  # planches du CBZ d'un chapitre ; 1 seule : chapitre probablement tronqué


class GroupBookOut(BookOut):
    url: str
    source: str


class ChapterStateOut(BaseModel):
    state: ChapterState
    formats: list[str] = Field(default_factory=list)
    note: str = ''
    book: str | None = None


class GroupChapterSourceOut(BaseModel):
    url: str
    chapter_url: str | None = None
    state: ChapterState = ChapterState.NONE
    book: str | None = None


class GroupChapterStateOut(ChapterStateOut):
    owner_url: str
    source: str
    per_source: dict[str, ChapterState]


# --- Séries, groupes et actualisation ----------------------------------------
class _SeriesOut(BaseModel):
    """Champs communs à la liste des séries et à la fiche d'une série."""

    url: str
    slug: str
    title: str
    chapters: list[str]
    updated: float
    cover: str | None = None
    group_id: int | None = None
    library_id: int | None = None
    follow: bool = False
    auto_download: bool = False
    last_check: float | None = None
    last_new: float | None = None
    source: str
    book_count: int
    book_size: int


class SeriesSummaryOut(_SeriesOut):
    group_title: str | None = None
    group_preferred: str | None = None

    @model_serializer(mode='wrap')
    def _serialize(self, handler):
        data = handler(self)
        if self.group_id is None:
            data.pop('group_title', None)
            data.pop('group_preferred', None)
        return data


class SeriesDetailOut(_SeriesOut):
    urls: dict[str, str] = Field(default_factory=dict)
    books: list[BookOut]
    states: dict[str, ChapterStateOut]


class GroupMemberOut(BaseModel):
    url: str
    source: str
    title: str
    chapters: int
    chapter_list: list[str]
    updated: float
    follow: bool = False
    auto_download: bool = False
    last_check: float | None = None


class GroupDetailOut(BaseModel):
    group: Literal[True] = True
    id: int
    title: str
    url: str
    preferred: str
    order: list[str] = Field(default_factory=list)
    read_from: str | None = None
    source: str
    cover: str | None = None
    chapters: list[str]
    urls: dict[str, str] = Field(default_factory=dict)
    by_source: dict[str, dict[str, GroupChapterSourceOut]]
    states: dict[str, GroupChapterStateOut]
    books: list[GroupBookOut]
    book_count: int
    book_size: int
    updated: float
    members: list[GroupMemberOut]


class RefreshOut(BaseModel):
    id: int
    url: str
    status: RefreshStatus
    phase: RefreshPhase | str | None = None
    message: str
    elapsed: int
    error: str | None = None
    retry_after: int
    failures: int


# --- Tâches de téléchargement ------------------------------------------------
class JobProgressOut(BaseModel):
    chapter: str | None = None
    started: int | None = None
    image: int | None = None
    images: int | None = None

    @model_serializer(mode='wrap')
    def _serialize(self, handler):
        if self.started is None and self.chapter is None and self.image is None and self.images is None:
            return {}
        return handler(self)


class JobOut(BaseModel):
    id: int
    url: str
    selection: str
    format: Format
    lecture: Lecture
    grouping: Grouping
    size: int | None = None
    status: JobStatus
    detail: str = ''
    created: float
    progress: JobProgressOut = Field(default_factory=JobProgressOut)
    batch: str | None = None
    replace: bool = False
    source: str
    chapter_count: int
    title: str


class JobHistorySeriesOut(BaseModel):
    url: str
    title: str
    source: str
    count: int
    errors: int
    last: float
    last_status: JobStatus


class JobHistoryOut(BaseModel):
    items: list[JobHistorySeriesOut]
    total: int
    offset: int


class SkippedChapterOut(BaseModel):
    chapter: str
    reason: str


class JobCreatedOut(IdOut):
    pass


class GroupJobsCreatedOut(JobCreatedOut):
    ids: list[int]
    batch: str
    plan: dict[str, list[str]]
    skipped: list[SkippedChapterOut]


class GroupPlanOut(BaseModel):
    """Chapitres par fiche (`plan`, dans l'ordre `order` : préférée puis replis) et chapitres ignorés, avec la raison."""

    plan: dict[str, list[str]]
    order: list[str]
    skipped: list[SkippedChapterOut]


class JobStatusOut(BaseModel):
    status: JobStatus


# --- Visionneuse -------------------------------------------------------------
class BookmarkOut(BaseModel):
    page: int
    title: str


class ReaderInfoOut(BaseModel):
    kind: ReadKind
    name: str
    pages: int
    rtl: bool
    bookmarks: list[BookmarkOut] = Field(default_factory=list)
    pdf: str | None = None
    partial: bool
    source_url: str | None = None
    collecting: bool = False
    capture_error: str | None = None


# --- État persistant de l'interface ------------------------------------------
class ReadingStateOut(BaseModel):
    kind: ReadKind
    name: str
    chapter: str | None = None
    title: str | None = None
    page: int
    ts: int


class SeriesPrefsOut(BaseModel):
    lecture: Lecture
    format: Format
    grouping: Grouping
    size: int


class StateOut(BaseModel):
    progress: dict[str, ReadingStateOut]
    read: dict[str, dict[str, int]]
    seen: dict[str, int]
    prefs: dict[str, SeriesPrefsOut]
    reader: dict[str, dict[str, str]]  # réglages de lecture propres à une série
    settings: dict[str, str]


class StateImportOut(AckOut):
    progress: int


# --- Suivi automatique -------------------------------------------------------
class FollowSeriesOut(AckOut):
    url: str
    follow: bool
    auto_download: bool


class FollowSettingsOut(BaseModel):
    enabled: bool
    interval_hours: float
    quiet: str = ''
    max_chapters: int = FOLLOW_MAX_CHAPTERS.default


class FollowedSeriesOut(BaseModel):
    url: str
    title: str
    auto_download: bool
    last_check: float | None = None
    last_new: float | None = None
    next_check: float | None = None  # None : à vérifier dès que possible
    failures: int = 0
    note: str = ''  # issue du dernier téléchargement automatique
    alert: str = ''  # vérification en échec depuis plusieurs cycles de suite


class FollowStatusOut(BaseModel):
    settings: FollowSettingsOut
    running: bool
    next_check: float | None = None
    series: list[FollowedSeriesOut]


# --- Événements temps réel (SSE /api/events) ---------------------------------
class JobProgressEventOut(BaseModel):
    id: int
    progress: JobProgressOut
    detail: str = ''


class LibraryEventOut(BaseModel):
    reason: Literal['series', 'group', 'libraries']
    url: str | None = None
    group_id: int | None = None


class NewChaptersEventOut(BaseModel):
    url: str
    title: str
    chapters: list[str]


class FollowNoteEventOut(BaseModel):
    url: str
    title: str
    message: str


class ServerEventOut(BaseModel):
    id: int
    event: EventType
    data: dict


class LibraryOut(BaseModel):
    id: int
    name: str
    path: str
    is_default: bool
    layout: LibraryLayout
    series_count: int


class FolderEntryOut(BaseModel):
    name: str
    path: str


class BrowseOut(BaseModel):
    """Contenu d'un dossier du serveur ; `path` et `parent` sont None pour la liste des racines autorisées."""

    path: str | None
    parent: str | None
    entries: list[FolderEntryOut]
    writable: bool


# --- Métadonnées ComicInfo ----------------------------------------------------
class MetadataBookOut(BaseModel):
    name: str
    chapters: list[str]
    pages: int | None = None
    defaults: dict[str, str]  # valeurs automatiques, hors retouches
    fields: dict[str, str]  # retouches du livre


class MetadataOut(BaseModel):
    url: str
    title: str
    defaults: dict[str, str]  # valeurs automatiques communes à la série
    fields: dict[str, str]  # retouches de la série
    books: list[MetadataBookOut]  # livres CBZ présents


class MetadataPreviewOut(BaseModel):
    xml: str


class MetadataApplyOut(BaseModel):
    updated: int
    failed: list[str]
