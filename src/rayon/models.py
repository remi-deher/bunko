"""Corps de requêtes de l'API."""

from pydantic import BaseModel, Field

NUM_RE = r'\d+(?:\.\d+)?'


class Series(BaseModel):
    url: str
    title: str | None = Field(default=None, max_length=200)


class Job(BaseModel):
    url: str | None = None
    group: int | None = None
    prefer: str | None = None
    redo: list[str] = Field(default_factory=list, max_length=1000)
    chapters: list[str] = Field(min_length=1, max_length=1000)
    format: str = 'cbz'
    lecture: str = 'webtoon'
    grouping: str = 'chapitre'
    size: int | None = None


class GroupIn(BaseModel):
    urls: list[str] = Field(min_length=2, max_length=20)
    title: str | None = Field(default=None, max_length=200)


class Preferred(BaseModel):
    url: str


class Member(BaseModel):
    url: str


class Progress(BaseModel):
    url: str = Field(max_length=2000)
    kind: str
    name: str = Field(max_length=300)
    chapter: str | None = Field(default=None, pattern=NUM_RE)
    title: str | None = Field(default=None, max_length=300)
    page: int = Field(default=0, ge=0, le=100000)


class SeenItems(BaseModel):
    items: dict[str, int] = Field(max_length=2000)


class Prefs(BaseModel):
    url: str = Field(max_length=2000)
    lecture: str
    format: str
    grouping: str
    size: int = Field(default=10, ge=1, le=1000)


class Setting(BaseModel):
    key: str
    value: str
