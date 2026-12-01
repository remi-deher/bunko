"""Sushi-Scan : simple HTTP, sans navigateur. Thème de la famille MangaStream : la liste des chapitres est dans le HTML
de la série, et les planches d'un chapitre sont dans le JSON de `ts_reader.run(...)`.

Le site mêle des « Chapitre N » et des « Volume N » (tomes entiers) dans une même liste ; seuls les chapitres sont gérés,
car les numéros de volumes entreraient en collision avec ceux des chapitres."""

import json
import re
import time
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse

from bunko import http

from . import register
from .base import Source, safe_cover
from .contracts import DiscoveryMap, ProgressCallback, SearchHit, SeriesMeta, empty_meta

HOST = 'sushiscan.net'
BASE = f'https://{HOST}'
IMAGE_EXT = re.compile(r'\.(?:jpe?g|png|webp|gif|avif)$', re.I)
CHAPTER_LABEL = re.compile(r'Chapitre\s+(\d{1,5})(?:[.,](\d{1,3}))?', re.I)


def on_site(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == 'https' and (parsed.hostname == HOST or (parsed.hostname or '').endswith('.' + HOST))


class SearchParser(HTMLParser):
    """Cartes de résultat `div.bsx` du conteneur `div.listupd` : lien de la série (attribut `title`), couverture et type
    (Manga, Novel…). Les cartes de la barre latérale (séries populaires) ne sont pas des résultats et sont ignorées."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = {}
        self.depth = 0  # profondeur de div dans `div.listupd` ; 0 = hors des résultats
        self.href = None
        self.title = None
        self.cover = None
        self.kind = ''
        self.in_kind = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'div':
            if self.depth:
                self.depth += 1
            elif 'listupd' in (a.get('class') or '').split():
                self.depth = 1
        if not self.depth:
            return
        if tag == 'a' and self.href is None:
            path = urlparse(a.get('href', '')).path
            if on_site(a.get('href', '')) and re.fullmatch(r'/catalogue/[a-z0-9-]+/?', path):
                self.href, self.title = a['href'], a.get('title')
                self.cover, self.kind = None, ''
        elif self.href:
            if tag == 'span' and 'typename' in (a.get('class') or '').split():
                self.in_kind = True
            elif tag == 'img' and self.cover is None:
                self.cover = a.get('data-src') or a.get('data-lazy-src') or a.get('src')
                self.title = self.title or a.get('alt')

    def handle_data(self, data):
        if self.in_kind:
            self.kind += data

    def handle_endtag(self, tag):
        if tag == 'div' and self.depth:
            self.depth -= 1
        if tag == 'span':
            self.in_kind = False
        elif tag == 'a' and self.href:
            title = ' '.join((self.title or '').split())
            if title and 'novel' not in self.kind.casefold():
                self.cards.setdefault(self.href, (title, self.cover))
            self.href = None


class MetaParser(HTMLParser):
    """Titre (`h1.entry-title`) et couverture (`og:image`) d'une page de série."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cover = None
        self.parts = []
        self.in_title = False
        self.done = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and a.get('property') == 'og:image' and a.get('content'):
            self.cover = self.cover or a['content']
        if tag == 'h1' and 'entry-title' in (a.get('class') or '').split() and not self.done:
            self.in_title = True

    def handle_data(self, data):
        if self.in_title:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'h1' and self.in_title:
            self.in_title, self.done = False, True

    def title(self):
        return ' '.join(''.join(self.parts).split())[:200] or None


class ChapterParser(HTMLParser):
    """Liste `#chapterlist` : chaque `<li data-num="Chapitre N">` contient le lien du chapitre."""

    def __init__(self, series_url):
        super().__init__(convert_charrefs=True)
        self.series_url = series_url
        self.label = None
        self.chapters = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'li' and 'data-num' in a:
            self.label = a['data-num']
        elif tag == 'a' and self.label is not None:
            match = CHAPTER_LABEL.fullmatch(' '.join(self.label.split()))
            url = urljoin(self.series_url, a.get('href', ''))
            self.label = None
            if not match or not on_site(url):
                return  # « Volume N », libellé inattendu ou lien hors du site
            whole, fraction = match.groups()
            number = Decimal(whole + ('.' + fraction if fraction else ''))
            clean = url.split('#')[0].split('?')[0]
            if number in self.chapters and self.chapters[number] != clean:
                raise RuntimeError(f'plusieurs URL trouvées pour le chapitre {number}')
            self.chapters[number] = clean


def reader_images(content: bytes) -> list[str]:
    """Adresses des planches du JSON `ts_reader.run({...})`, dans l'ordre de lecture ; [] si absent ou protégé."""
    text = content.decode('utf-8', 'replace')
    start = text.find('ts_reader.run(')
    if start < 0:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(text, start + len('ts_reader.run('))
    except ValueError:
        return []
    servers = [s for s in (data.get('sources') or []) if isinstance(s, dict) and s.get('images')]
    wanted = next((s for s in servers if s.get('source') == data.get('defaultSource')), servers[0] if servers else None)
    images = []
    for url in (wanted or {}).get('images') or []:
        if isinstance(url, str) and on_site(url) and IMAGE_EXT.search(urlparse(url).path) and url not in images:
            images.append(url)
    return images


class SushiScan(Source):
    id = 'sushiscan'
    name = 'Sushi-Scan'
    short = 'SS'
    hosts = (HOST,)
    url_hint = 'sushiscan.net/catalogue/...'
    slug_prefix = 'sushiscan:'
    order = 3
    can_preview = True

    def parse_url(self, parsed):
        match = re.fullmatch(r'/catalogue/([a-zA-Z0-9-]+)/?', parsed.path)
        if not match:
            return None
        slug = match.group(1).lower()
        return f'{BASE}/catalogue/{slug}/', f'{self.slug_prefix}{slug}'

    def search(self, q: str) -> list[SearchHit]:
        content, _ = http.fetch(BASE + '/?' + urlencode({'s': q}), retries=2)
        parser = SearchParser()
        parser.feed(content.decode('utf-8', 'replace'))
        hits: list[SearchHit] = []
        for url, (title, cover) in parser.cards.items():
            parsed = self.parse_url(urlparse(url))
            if not parsed:
                continue
            hit: SearchHit = {'url': parsed[0], 'title': title[:120], 'source': self.name}
            image = safe_cover(cover, url)
            if image:
                hit['cover'] = image
            hits.append(hit)
        return hits

    def meta(self, url: str) -> SeriesMeta:
        try:
            content, _ = http.fetch(url)
            parser = MetaParser()
            parser.feed(content.decode('utf-8', 'replace'))
            return {'cover': safe_cover(parser.cover, url), 'title': parser.title()}
        except Exception:
            return empty_meta()

    def discover(self, series_url: str, pause: float = 0, progress: ProgressCallback | None = None) -> DiscoveryMap:
        content, content_type = http.fetch(series_url)
        time.sleep(pause)
        if content_type not in ('text/html', 'application/xhtml+xml'):
            raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
        listing = ChapterParser(series_url)
        listing.feed(content.decode('utf-8', errors='replace'))
        if not listing.chapters:
            raise RuntimeError('aucun chapitre trouvé sur la page de la série (seuls les chapitres sont gérés, pas les volumes)')
        return listing.chapters

    def chapter_image_urls(self, page: str, content: bytes) -> list[str]:
        return reader_images(content)

    def preview_images(self, page: str) -> list[str]:
        content, _ = http.fetch(page)
        return self.chapter_image_urls(page, content)


register(SushiScan())
