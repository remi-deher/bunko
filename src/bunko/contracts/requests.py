"""Contrats d'entrée (corps de requêtes HTTP) validés par Pydantic."""

from typing import Literal

from pydantic import BaseModel, Field

from bunko.contracts.enums import Format, Grouping, Lecture, LibraryLayout, ReadKind
from bunko.contracts.limits import (
    BATCH_SIZE,
    FOLLOW_INTERVAL_HOURS,
    FOLLOW_MAX_CHAPTERS,
    PASSWORD_LENGTH,
    READER_PAGE,
    URL_LENGTH,
)
from bunko.contracts.settings import READER_DIRECTIONS, READER_FITS, READER_LAYOUTS

NUM_RE = r'\d+(?:\.\d+)?'


class SeriesIn(BaseModel):
    url: str
    title: str | None = Field(default=None, max_length=200)
    library_id: int | None = None  # bibliothèque d'une nouvelle série (sinon la bibliothèque par défaut)


class SeriesLibraryIn(BaseModel):
    url: str
    library_id: int


class LibraryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    path: str = Field(min_length=1, max_length=4096)
    layout: LibraryLayout = LibraryLayout.BUNKO


class LibraryPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    path: str | None = Field(default=None, min_length=1, max_length=4096)
    layout: LibraryLayout | None = None


class SeriesMetadataFields(BaseModel):
    """Retouches `ComicInfo.xml` d'une série ; un champ vide garde la valeur automatique."""

    Series: str = Field(default='', max_length=200)
    Writer: str = Field(default='', max_length=200)
    Penciller: str = Field(default='', max_length=200)
    Publisher: str = Field(default='', max_length=200)
    Genre: str = Field(default='', max_length=500)
    Summary: str = Field(default='', max_length=5000)
    LanguageISO: str = Field(default='', pattern=r'^([A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?)?$')
    Manga: Literal['', 'No', 'YesAndRightToLeft'] = ''


class BookMetadataFields(BaseModel):
    """Retouches d'un livre, prioritaires sur celles de la série."""

    Title: str = Field(default='', max_length=200)
    Number: str = Field(default='', pattern=r'^(\d{1,6}(\.\d{1,3})?)?$')
    Year: str = Field(default='', pattern=r'^(\d{4})?$')
    Writer: str = Field(default='', max_length=200)
    Summary: str = Field(default='', max_length=5000)


class SeriesMetadataIn(BaseModel):
    url: str
    fields: SeriesMetadataFields


class BookMetadataIn(BaseModel):
    url: str
    name: str = Field(min_length=1, max_length=300)
    fields: BookMetadataFields


class MetadataPreviewIn(BaseModel):
    url: str
    name: str = Field(min_length=1, max_length=300)
    series: SeriesMetadataFields
    book: BookMetadataFields


class MetadataApplyIn(BaseModel):
    url: str


class MkdirIn(BaseModel):
    parent: str = Field(min_length=1, max_length=4096)
    name: str = Field(min_length=1, max_length=255)


class JobIn(BaseModel):
    url: str | None = None
    group: int | None = None
    prefer: str | None = None
    redo: list[str] = Field(default_factory=list, max_length=1000)
    chapters: list[str] = Field(min_length=1, max_length=1000)
    format: Format = Format.CBZ
    lecture: Lecture = Lecture.WEBTOON
    grouping: Grouping = Grouping.CHAPTER
    size: int | None = None
    replace: bool = False  # recréer les livres existants des chapitres demandés (série seule, pas un groupe)


class GroupPlanIn(BaseModel):
    """Répartition prévue d'un téléchargement de groupe, calculée sans créer de tâche (mêmes champs que `JobIn`)."""

    group: int
    chapters: list[str] = Field(default_factory=list, max_length=1000)
    prefer: str | None = None
    redo: list[str] = Field(default_factory=list, max_length=1000)


class GroupIn(BaseModel):
    urls: list[str] = Field(min_length=2, max_length=20)
    title: str | None = Field(default=None, max_length=200)


class PreferredIn(BaseModel):
    url: str


class ReadSourceIn(BaseModel):
    url: str | None = None  # None : choix automatique


class MemberIn(BaseModel):
    url: str


class ProgressIn(BaseModel):
    url: str = Field(max_length=URL_LENGTH)
    kind: ReadKind
    name: str = Field(max_length=300)
    chapter: str | None = Field(default=None, pattern=NUM_RE)
    title: str | None = Field(default=None, max_length=300)
    page: int = Field(default=0, ge=READER_PAGE.min, le=READER_PAGE.max)


class SeenItemsIn(BaseModel):
    items: dict[str, int] = Field(max_length=2000)  # nombre de séries par envoi


class PrefsIn(BaseModel):
    url: str = Field(max_length=URL_LENGTH)
    lecture: Lecture
    format: Format
    grouping: Grouping
    size: int = Field(default=BATCH_SIZE.default, ge=BATCH_SIZE.min, le=BATCH_SIZE.max)


class ReaderPrefs(BaseModel):
    """Réglages de lecture propres à une série ; un champ absent suit le réglage général."""

    layout: Literal[READER_LAYOUTS] | None = None
    direction: Literal[READER_DIRECTIONS] | None = None
    fit: Literal[READER_FITS] | None = None
    cover: Literal['on', 'off'] | None = None


class ReaderPrefsIn(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=20)  # plusieurs adresses pour une série rassemblée
    prefs: ReaderPrefs  # vide : la série revient au réglage général


class FollowIn(BaseModel):
    url: str
    follow: bool
    auto_download: bool = False


class FollowSettingsIn(BaseModel):
    """Mise à jour partielle : un champ absent (None) reste inchangé ; `quiet` vide coupe les heures calmes."""

    enabled: bool | None = None
    interval_hours: float | None = Field(default=None, ge=FOLLOW_INTERVAL_HOURS.min, le=FOLLOW_INTERVAL_HOURS.max)
    quiet: str | None = Field(default=None, max_length=5)
    max_chapters: int | None = Field(default=None, ge=FOLLOW_MAX_CHAPTERS.min, le=FOLLOW_MAX_CHAPTERS.max)


class SettingIn(BaseModel):
    key: str
    value: str


class LoginIn(BaseModel):
    password: str = Field(max_length=PASSWORD_LENGTH.max)


class SetupIn(BaseModel):
    password: str = Field(max_length=PASSWORD_LENGTH.max)


class PasswordChangeIn(BaseModel):
    current: str = Field(max_length=PASSWORD_LENGTH.max)
    new: str = Field(max_length=PASSWORD_LENGTH.max)
