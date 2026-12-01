"""MangaDex : API officielle (JSON), sans navigateur. Seuls les chapitres français hébergés par MangaDex sont gérés ;
les chapitres à lien externe (`externalUrl`) ne sont pas téléchargeables et sont écartés."""

import json
import re
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlencode

from bunko import http

from . import register
from .base import Source, safe_cover
from .contracts import DiscoveryMap, ProgressCallback, SearchHit, SeriesMeta, empty_meta

SITE = 'https://mangadex.org'
API = 'https://api.mangadex.org'
LANGUAGE = 'fr'
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
PAGE_SIZE = 500  # maximum de l'API pour un flux de chapitres
SEARCH_LIMIT = 12  # chaque résultat est vérifié par une requête (voir `has_chapters`)
USER_AGENT = 'Bunko/1.0'  # MangaDex renvoie un challenge aux User-Agent qui imitent un navigateur
API_PAUSE = 0.25  # l'API tolère environ 5 requêtes par seconde


def api_json(path: str, params: list[tuple[str, str | int]] | None = None) -> dict:
    url = API + path + ('?' + urlencode(params) if params else '')
    content, _ = http.fetch(url, retries=3, user_agent=USER_AGENT)
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise RuntimeError("réponse inattendue de l'API MangaDex (accès bloqué ?)") from exc
    if not isinstance(data, dict) or data.get('result') == 'error':
        raise RuntimeError("l'API MangaDex a refusé la requête")
    return data


def pick_title(attributes: dict) -> str:
    """Titre français s'il existe, sinon le titre principal, sinon le premier titre alternatif."""
    titles = attributes.get('title') or {}
    alternatives = {}
    for alt in attributes.get('altTitles') or []:
        for lang, value in alt.items():
            alternatives.setdefault(lang, value)
    for candidate in (
        titles.get(LANGUAGE),
        alternatives.get(LANGUAGE),
        titles.get('en'),
        alternatives.get('en'),
        next(iter(titles.values()), None),
        next(iter(alternatives.values()), None),
    ):
        if candidate:
            return ' '.join(candidate.split())[:200]
    return ''


def cover_url(manga: dict) -> str | None:
    for rel in manga.get('relationships') or []:
        name = (rel.get('attributes') or {}).get('fileName')
        if rel.get('type') == 'cover_art' and name:
            return f'https://uploads.mangadex.org/covers/{manga["id"]}/{name}.256.jpg'
    return None


def chapter_number(value: str | None) -> Decimal | None:
    """Numéro de chapitre, ou None pour un one-shot, un « extra » ou un numéro illisible."""
    if not value or not re.fullmatch(r'\d{1,5}(?:\.\d{1,3})?', value.strip()):
        return None
    try:
        return Decimal(value.strip())
    except InvalidOperation:
        return None


def is_readable(attributes: dict, now: datetime) -> bool:
    """Faux pour un chapitre planifié : le flux le liste avant sa date, mais `at-home` répond 404 jusque-là."""
    try:
        return datetime.fromisoformat(attributes['readableAt']) <= now
    except (KeyError, TypeError, ValueError):
        return True


def has_chapters(manga_id: str) -> bool:
    """`availableTranslatedLanguage` reste à jour après le retrait de chapitres : on vérifie qu'il en reste. En cas d'échec, on garde la série."""
    try:
        data = api_json(
            f'/manga/{manga_id}/feed',
            [('translatedLanguage[]', LANGUAGE), ('includeExternalUrl', 0), ('limit', 1)],
        )
    except RuntimeError:
        return True
    time.sleep(API_PAUSE)
    return int(data.get('total') or 0) > 0


class MangaDex(Source):
    id = 'mangadex'
    name = 'MangaDex'
    short = 'MD'
    hosts = ('mangadex.org',)
    image_hosts = ('mangadex.org', 'mangadex.network')  # couvertures (uploads.mangadex.org) et planches (nœuds MD@Home)
    user_agent = USER_AGENT
    url_hint = 'mangadex.org/title/...'
    slug_prefix = 'mangadex:'
    order = 2
    can_preview = True

    def parse_url(self, parsed):
        match = re.fullmatch(rf'/title/({UUID})(?:/[^/]*)?/?', parsed.path, re.I)
        if not match:
            return None
        manga_id = match.group(1).lower()
        return f'{SITE}/title/{manga_id}', f'{self.slug_prefix}{manga_id}'

    @staticmethod
    def _manga_id(series_url: str) -> str:
        match = re.search(UUID, series_url, re.I)
        if not match:
            raise RuntimeError('adresse de série MangaDex invalide')
        return match.group(0).lower()

    def search(self, q: str) -> list[SearchHit]:
        data = api_json(
            '/manga',
            [
                ('title', q),
                ('limit', SEARCH_LIMIT),
                ('availableTranslatedLanguage[]', LANGUAGE),
                ('includes[]', 'cover_art'),
                ('order[relevance]', 'desc'),
            ],
        )
        hits: list[SearchHit] = []
        for manga in data.get('data') or []:
            title = pick_title(manga.get('attributes') or {})
            if not title or not re.fullmatch(UUID, manga.get('id', ''), re.I) or not has_chapters(manga['id'].lower()):
                continue
            hit: SearchHit = {'url': f'{SITE}/title/{manga["id"].lower()}', 'title': title[:120], 'source': self.name}
            cover = safe_cover(cover_url(manga), SITE)
            if cover:
                hit['cover'] = cover
            hits.append(hit)
        return hits

    def meta(self, url: str) -> SeriesMeta:
        try:
            manga = api_json(f'/manga/{self._manga_id(url)}', [('includes[]', 'cover_art')]).get('data') or {}
            return {'cover': safe_cover(cover_url(manga), SITE), 'title': pick_title(manga.get('attributes') or {}) or None}
        except Exception:
            return empty_meta()

    def discover(self, series_url: str, pause: float = 0, progress: ProgressCallback | None = None) -> DiscoveryMap:
        manga_id = self._manga_id(series_url)
        best: dict[Decimal, tuple[int, str]] = {}  # numéro -> (pages, id) ; en cas de doublon, la version la plus complète
        offset = 0
        now = datetime.now(UTC)
        while True:
            data = api_json(
                f'/manga/{manga_id}/feed',
                [
                    ('translatedLanguage[]', LANGUAGE),
                    ('includeExternalUrl', 0),
                    ('order[chapter]', 'asc'),
                    ('limit', PAGE_SIZE),
                    ('offset', offset),
                ],
            )
            items = data.get('data') or []
            for item in items:
                attributes = item.get('attributes') or {}
                number = chapter_number(attributes.get('chapter'))
                pages = int(attributes.get('pages') or 0)
                if number is None or pages <= 0 or attributes.get('externalUrl') or not is_readable(attributes, now):
                    continue
                if not re.fullmatch(UUID, item.get('id', ''), re.I):
                    continue
                if number not in best or pages > best[number][0]:
                    best[number] = (pages, item['id'].lower())
            offset += len(items)
            if not items or offset >= int(data.get('total') or 0):
                break
            time.sleep(max(pause, API_PAUSE))
        if not best:
            raise RuntimeError('aucun chapitre français hébergé par MangaDex pour cette série')
        return {number: f'{SITE}/chapter/{chapter_id}' for number, (_, chapter_id) in best.items()}

    def preview_images(self, page: str) -> list[str]:
        match = re.fullmatch(rf'{re.escape(SITE)}/chapter/({UUID})/?', page, re.I)
        if not match:
            raise RuntimeError('adresse de chapitre MangaDex invalide')
        data = api_json(f'/at-home/server/{match.group(1).lower()}')
        chapter = data.get('chapter') or {}
        base, digest, files = data.get('baseUrl'), chapter.get('hash'), chapter.get('data') or []
        if not (base and digest and files):
            return []
        return [f'{base.rstrip("/")}/data/{digest}/{name}' for name in files]

    def download_chapter(
        self,
        label: str,
        page: str,
        root: Path,
        pause: float,
        ignore_error: bool = False,
        progress: ProgressCallback | None = None,
    ) -> tuple[list[Path], int]:
        from bunko.download.chapters import download_image_urls

        urls = self.preview_images(page)
        time.sleep(max(pause, API_PAUSE))
        if not urls:
            raise RuntimeError('aucune image renvoyée par MangaDex pour ce chapitre')
        return download_image_urls(root / label, urls, page, pause, ignore_error, progress)


register(MangaDex())
