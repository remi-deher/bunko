"""Mangas Origines : simple HTTP, sans navigateur."""

import html
import json
import re
import time
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlparse

from bunko import http
from bunko.config import library_root, series_override

from . import register
from .base import Source, safe_cover
from .contracts import DiscoveryMap, SearchHit, SeriesMeta, VolumeMap, empty_meta

BASE = 'https://mangas-origines.fr'
IMAGE_PATH = '/wp-content/uploads/WP-manga/data/'


class Parser(HTMLParser):
    """Résultats de recherche de Mangas Origines. Le lien d'une carte contient aussi la note, le genre et le type
    (« 4.8 Solo Leveling Action · Manhwa ») : on prend le titre dans `.ori-card-title`, à défaut l'`alt` de la couverture,
    et seulement en dernier recours le texte entier du lien (débarrassé de sa note)."""

    def __init__(self):
        super().__init__()
        self.links = {}
        self.covers = {}
        self.quality = {}
        self.href = None
        self.cover = None
        self.text = []
        self.title_parts = []
        self.alt = None
        self.in_title = False
        self.title = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and a.get('property') == 'og:title':
            self.title = a.get('content')
        if tag == 'a':
            u = a.get('href', '')
            p = urlparse(u)
            if p.hostname == 'mangas-origines.fr' and re.fullmatch(r'/oeuvre/[a-zA-Z0-9-]+/?', p.path):
                self.href = u
                self.text = []
                self.title_parts = []
                self.alt = None
                self.cover = None
                self.in_title = False
        elif self.href:
            if tag == 'span' and 'ori-card-title' in (a.get('class') or '').split():
                self.in_title = True
            elif tag == 'img':
                if a.get('alt') and self.alt is None:
                    self.alt = a['alt']
                if self.cover is None:
                    self.cover = a.get('data-src') or a.get('data-lazy-src') or a.get('src')

    def handle_data(self, data):
        if self.href:
            self.text.append(data)
            if self.in_title:
                self.title_parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'span' and self.in_title:
            self.in_title = False
        if tag == 'a' and self.href:
            norm = lambda t: ' '.join(t.split())
            u = self.href
            full = re.sub(r'^\d(?:[.,]\d)?\s+', '', norm(' '.join(self.text)))
            best = (
                (2, norm(''.join(self.title_parts)))
                if norm(''.join(self.title_parts))
                else (1, norm(self.alt or ''))
                if norm(self.alt or '')
                else (0, full)
            )
            q, title = best
            if title and len(title) > 2:
                old = self.links.get(u)
                if old is None or q > self.quality[u] or (q == self.quality[u] and len(title) > len(old)):
                    self.links[u] = title
                    self.quality[u] = q
                    if self.cover:
                        self.covers[u] = self.cover
            self.href = None


class MetaParser(HTMLParser):
    """Couverture et titre d'une page de série : `og:image`, `<h1>` (le plus propre) puis `og:title` sans son suffixe de site."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.h1 = []
        self.in_h1 = False
        self.seen_h1 = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and a.get('property') in ('og:image', 'og:title') and a.get('content'):
            self.meta.setdefault(a['property'], a['content'])
        if tag == 'h1' and not self.seen_h1:
            self.in_h1 = True

    def handle_data(self, data):
        if self.in_h1:
            self.h1.append(data)

    def handle_endtag(self, tag):
        if tag == 'h1' and self.in_h1:
            self.in_h1 = False
            self.seen_h1 = True

    def title(self):
        t = ' '.join(''.join(self.h1).split())
        if not t:
            t = re.sub(r'\s+Scan FR\b.*$', '', ' '.join((self.meta.get('og:title') or '').split()))
        return t[:200] or None


def is_chapter_image(url: str) -> bool:
    parsed = urlparse(url)
    return bool(
        parsed.scheme in ('http', 'https')
        and parsed.hostname == 'mangas-origines.fr'
        and parsed.path.startswith(IMAGE_PATH)
        and re.search(r'\.(?:jpe?g|png|webp|gif|avif)$', parsed.path, re.I)
    )


def preloaded_images(text: str) -> list[str]:
    """Planches du tableau JavaScript `chapter_preloaded_images`. En lecture « page par page », le HTML n'a qu'une `<img>`
    mais ce tableau donne tout le chapitre ; il est absent ou vide en lecture « liste"."""
    match = re.search(r'chapter_preloaded_images\s*=\s*(\[.*?\])\s*[;,\n]', text, re.S)
    if not match:
        return []
    try:
        urls = json.loads(match.group(1))
    except ValueError:
        return []
    return list(dict.fromkeys(u for u in urls if isinstance(u, str) and is_chapter_image(u)))


class ImageParser(HTMLParser):
    def __init__(self, page_url):
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.images = []
        self.seen = set()

    def handle_starttag(self, tag, attrs):
        if tag.lower() != 'img':
            return
        attrs = dict(attrs)
        # Certains lecteurs chargent les véritables URL via des attributs lazy-load.
        for name in ('data-src', 'data-lazy-src', 'data-original', 'src', 'data-srcset', 'srcset'):
            value = attrs.get(name, '')
            for candidate in value.split(','):
                parts = candidate.strip().split()
                if not parts:
                    continue
                url = urljoin(self.page_url, html.unescape(parts[0]))
                if is_chapter_image(url):
                    if url not in self.seen:
                        self.seen.add(url)
                        self.images.append(url)
                    return


class ChapterParser(HTMLParser):
    """Liens de la page d'une série : chapitres (`chapitre-N`, `chapitre-N-M`, préfixe `z-` accepté), volumes (`volume-N`)
    et, en dernier recours, parties décimales écrites avec un tiret bas (`chapitre-404_1` = 404.1)."""

    def __init__(self, series_url):
        super().__init__(convert_charrefs=True)
        self.series_url = series_url
        self.chapters = {}
        self.volumes = {}
        self.underscored = {}

    def handle_starttag(self, tag, attrs):
        if tag.lower() != 'a':
            return
        url = urljoin(self.series_url, dict(attrs).get('href', ''))
        parsed, series = urlparse(url), urlparse(self.series_url)
        if parsed.scheme not in ('http', 'https') or parsed.hostname != series.hostname:
            return
        # Certaines séries préfixent leurs chapitres de « z- » (« z-chapitre-380 »), les rangeant après leurs volumes.
        base = re.escape(series.path)
        clean = f'{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip("/")}/'
        for pattern, target in (
            (r'(?:z-)?chapitre-(\d+)(?:[.-](\d+))?', self.chapters),
            (r'volume-(\d+)(?:[.-](\d+))?', self.volumes),
            (r'(?:z-)?chapitre-(\d+)(?:_(\d+))', self.underscored),
        ):
            match = re.fullmatch(base + pattern + r'/?', parsed.path, re.I)
            if match:
                whole, fraction = match.groups()
                number = Decimal(whole + ('.' + fraction if fraction else ''))
                # Refuse les variantes numériques ambiguës au lieu de mélanger deux chapitres.
                if number in target and target[number] != clean:
                    raise RuntimeError(f'plusieurs URL trouvées pour le numéro {number}')
                target[number] = clean
                return

    def result(self):
        """(chapitres, volumes) ; une partie en tiret bas n'est retenue que si le même numéro n'existe pas déjà."""
        chapters = {**{n: u for n, u in self.underscored.items() if n not in self.chapters}, **self.chapters}
        return chapters, self.volumes


class MangasOrigines(Source):
    id = 'mangas-origines'
    name = 'Mangas Origines'
    short = 'MO'
    hosts = ('mangas-origines.fr',)
    url_hint = 'mangas-origines.fr/oeuvre/...'
    order = 0
    can_preview = True

    def __init__(self):
        self._series_cache = {}

    def parse_url(self, parsed):
        match = re.fullmatch(r'/oeuvre/([a-zA-Z0-9-]+)/?', parsed.path)
        if not match:
            return None
        slug = match.group(1).lower()
        return f'{BASE}/oeuvre/{slug}/', slug

    def search(self, q: str) -> list[SearchHit]:
        content, _ = http.fetch(BASE + '/?' + urlencode({'s': q, 'post_type': 'wp-manga'}), retries=2)
        text = content.decode('utf-8', 'replace')
        p = Parser()
        p.feed(text)
        # Un résultat unique redirige vers la fiche de la série : pas de carte, mais la page donne titre et couverture.
        canonical = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', text)
        parsed = self.parse_url(urlparse(canonical.group(1))) if canonical else None
        if parsed:
            page = MetaParser()
            page.feed(text)
            title = page.title()
            if title and q.casefold() in title.casefold():
                p.links.setdefault(parsed[0], title)
            if page.meta.get('og:image'):
                p.covers.setdefault(parsed[0], page.meta['og:image'])
        hits: list[SearchHit] = []
        for u, name in p.links.items():
            if q.casefold() not in name.casefold():
                continue
            hit: SearchHit = {'url': u, 'title': name[:120], 'source': self.name}
            cover = safe_cover(p.covers.get(u), u)
            if cover:
                hit['cover'] = cover
            hits.append(hit)
        return hits

    def meta(self, url: str) -> SeriesMeta:
        try:
            content, _ = http.fetch(url)
            p = MetaParser()
            p.feed(content.decode('utf-8', 'replace'))
            return {'cover': safe_cover(p.meta.get('og:image'), url), 'title': p.title()}
        except Exception:
            return empty_meta()

    def _listing(self, series_url: str, pause: float) -> tuple[DiscoveryMap, VolumeMap]:
        if series_url not in self._series_cache:
            content, content_type = http.fetch(series_url)
            time.sleep(pause)
            if content_type not in ('text/html', 'application/xhtml+xml'):
                raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
            listing = ChapterParser(series_url)
            listing.feed(content.decode('utf-8', errors='replace'))
            chapters, volumes = listing.result()
            if not chapters and not volumes:
                raise RuntimeError('aucun chapitre ni volume trouvé sur la page de la série')
            self._series_cache[series_url] = (chapters, volumes)
        chapters, volumes = self._series_cache[series_url]
        return chapters.copy(), volumes.copy()

    def discover(self, series_url: str, pause: float = 0, progress=None) -> DiscoveryMap:
        return self._listing(series_url, pause)[0]  # vide pour une série qui n'a que des volumes

    def discover_volumes(self, series_url: str, pause: float = 0, progress=None) -> VolumeMap:
        return self._listing(series_url, pause)[1]

    def chapter_image_urls(self, page: str, content: bytes) -> list[str]:
        text = content.decode('utf-8', errors='replace')
        reader = ImageParser(page)
        reader.feed(text)
        preloaded = preloaded_images(text)
        return preloaded if len(preloaded) > len(reader.images) else reader.images

    def preview_images(self, page: str) -> list[str]:
        content, _ = http.fetch(page)
        return self.chapter_image_urls(page, content)

    # Disposition : <racine>/<slug>/{images,livres}. Une série peut être redirigée vers d'anciens dossiers
    # avec MANGA_IMAGES_DIR_<SLUG> et MANGA_BOOKS_DIR_<SLUG> (ex. MANGA_IMAGES_DIR_MA_SERIE).
    def library_dir(self, root: Path | None = None) -> Path:
        return root or library_root()

    def images_dir(self, slug: str, root: Path | None = None) -> Path:
        return series_override('MANGA_IMAGES_DIR', slug) or super().images_dir(slug, root)

    def books_dir(self, slug: str, root: Path | None = None) -> Path:
        return series_override('MANGA_BOOKS_DIR', slug) or super().books_dir(slug, root)


register(MangasOrigines())
