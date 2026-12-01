"""Contrats d'entrée (corps de requêtes HTTP) validés par Pydantic."""

from pydantic import BaseModel, Field

from bunko.contracts.enums import Format, Grouping, Lecture, ReadKind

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


class LibraryPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    path: str | None = Field(default=None, min_length=1, max_length=4096)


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
    url: str = Field(max_length=2000)
    kind: ReadKind
    name: str = Field(max_length=300)
    chapter: str | None = Field(default=None, pattern=NUM_RE)
    title: str | None = Field(default=None, max_length=300)
    page: int = Field(default=0, ge=0, le=100000)


class SeenItemsIn(BaseModel):
    items: dict[str, int] = Field(max_length=2000)


class PrefsIn(BaseModel):
    url: str = Field(max_length=2000)
    lecture: Lecture
    format: Format
    grouping: Grouping
    size: int = Field(default=10, ge=1, le=1000)


class FollowIn(BaseModel):
    url: str
    follow: bool
    auto_download: bool = False


class FollowSettingsIn(BaseModel):
    """Mise à jour partielle : un champ absent (None) reste inchangé ; `quiet` vide coupe les heures calmes."""

    enabled: bool | None = None
    interval_hours: float | None = Field(default=None, ge=1, le=168)
    quiet: str | None = Field(default=None, max_length=5)
    max_chapters: int | None = Field(default=None, ge=1, le=200)


class SettingIn(BaseModel):
    key: str
    value: str


class LoginIn(BaseModel):
    password: str = Field(max_length=256)


class SetupIn(BaseModel):
    password: str = Field(max_length=256)


class PasswordChangeIn(BaseModel):
    current: str = Field(max_length=256)
    new: str = Field(max_length=256)
