"""Aides communes aux sources qui lisent des pages HTML en HTTP simple, sans navigateur.

Une source de ce type hérite de `HttpSource` et ne décrit plus que ce qui est propre au site : la reconnaissance de ses
URL, sa recherche, la lecture de la page d'une série (`parse_listing`) et celle d'une page de chapitre
(`chapter_image_urls`). Lecture des pages, cache de la liste des chapitres, titre et couverture d'une série, liste des
planches d'un chapitre (`ChapterImagesSource`, pour le téléchargement et l'aperçu) et règle des URL d'images sont fournis ici."""

import re
import time
from html.parser import HTMLParser
from urllib.parse import urlparse

from bunko import http
from bunko.cache import TTLCache

from .base import Source, safe_cover
from .contracts import DiscoveryMap, ProgressCallback, SeriesMeta, StopCallback, VolumeMap, empty_meta

HTML_TYPES = ('text/html', 'application/xhtml+xml')
IMAGE_EXT = re.compile(r'\.(?:jpe?g|png|webp|gif|avif)$', re.I)


def fetch_page(url: str, pause: float = 0) -> bytes:
    """Octets d'une page HTML (puis `pause` secondes, par politesse envers le site). RuntimeError si ce n'est pas du HTML."""
    content, content_type = http.fetch(url)
    time.sleep(pause)
    if content_type not in HTML_TYPES:
        raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
    return content


def lazy_src(attrs: dict) -> str | None:
    """Adresse d'une image, y compris quand le site la charge au défilement (`data-src`, `data-lazy-src`)."""
    return attrs.get('data-src') or attrs.get('data-lazy-src') or attrs.get('src')


def on_site(url: str, hosts: tuple[str, ...]) -> bool:
    """Vrai pour une adresse HTTPS d'un de ces domaines ou de leurs sous-domaines."""
    parsed = urlparse(url)
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'https' and any(host == d or host.endswith('.' + d) for d in hosts)


class PageMeta(HTMLParser):
    """Titre et couverture d'une page de série : `og:image`, puis le premier `<h1>` (de la classe donnée s'il y en a une).
    À défaut de `<h1>`, `og:title` privé du suffixe de site `og_title_suffix` (pas de repli si le suffixe est None)."""

    def __init__(self, h1_class: str | None = None, og_title_suffix: re.Pattern | None = None):
        super().__init__(convert_charrefs=True)
        self.h1_class = h1_class
        self.og_title_suffix = og_title_suffix
        self.cover: str | None = None
        self.og_title: str | None = None
        self.parts: list[str] = []
        self.in_h1 = False
        self.seen_h1 = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and a.get('content'):
            if a.get('property') == 'og:image':
                self.cover = self.cover or a['content']
            elif a.get('property') == 'og:title':
                self.og_title = self.og_title or a['content']
        if tag == 'h1' and not self.seen_h1 and (self.h1_class is None or self.h1_class in (a.get('class') or '').split()):
            self.in_h1 = True

    def handle_data(self, data):
        if self.in_h1:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'h1' and self.in_h1:
            self.in_h1, self.seen_h1 = False, True

    def title(self) -> str | None:
        title = ' '.join(''.join(self.parts).split())
        if not title and self.og_title_suffix is not None:
            title = self.og_title_suffix.sub('', ' '.join((self.og_title or '').split()))
        return title[:200] or None


class HttpSource(Source):
    """Base des sources HTML en HTTP simple (voir le docstring du module)."""

    listing_ttl: float = 60  # secondes : `discover` puis `discover_volumes` lisent la même page, une seule fois
    image_path_prefix: str = ''  # chemin que doivent avoir les planches du site ('' : n'importe lequel)
    meta_h1_class: str | None = None  # classe du `<h1>` qui porte le titre de la série (None : le premier `<h1>`)
    meta_title_suffix: re.Pattern | None = None  # suffixe de site à retirer d'`og:title` quand il n'y a pas de `<h1>`

    def __init__(self):
        self._listings: TTLCache[str, tuple[DiscoveryMap, VolumeMap]] = TTLCache(self.listing_ttl, maxsize=50)

    # --- À fournir par le site ---
    def parse_listing(self, series_url: str, page: str) -> tuple[DiscoveryMap, VolumeMap]:
        """Lit la page d'une série → (chapitres, volumes), chacun {numéro: adresse} ; l'un ou l'autre peut être vide."""
        raise NotImplementedError

    def chapter_image_urls(self, page: str, content: bytes) -> list[str]:
        """Adresses des planches d'une page de chapitre (ou de volume), dans l'ordre de lecture."""
        raise NotImplementedError

    # --- Fournis ---
    def listing(self, series_url: str, pause: float = 0) -> tuple[DiscoveryMap, VolumeMap]:
        cached = self._listings.get(series_url)
        if cached is None:
            page = fetch_page(series_url, pause).decode('utf-8', errors='replace')
            chapters, volumes = self.parse_listing(series_url, page)
            if not chapters and not volumes:
                raise RuntimeError('aucun chapitre ni volume trouvé sur la page de la série')
            cached = (chapters, volumes)
            self._listings.set(series_url, cached)
        return dict(cached[0]), dict(cached[1])

    def discover(
        self,
        series_url: str,
        pause: float = 0,
        progress: ProgressCallback | None = None,
        stop: StopCallback | None = None,
    ) -> DiscoveryMap:
        return self.listing(series_url, pause)[0]  # vide pour une série qui n'a que des volumes

    def discover_volumes(self, series_url: str, pause: float = 0, progress: ProgressCallback | None = None) -> VolumeMap:
        return self.listing(series_url, pause)[1]

    def meta(self, url: str) -> SeriesMeta:
        try:
            page = PageMeta(self.meta_h1_class, self.meta_title_suffix)
            page.feed(fetch_page(url).decode('utf-8', 'replace'))
            return {'cover': safe_cover(page.cover, url), 'title': page.title()}
        except Exception:
            return empty_meta()

    def chapter_images(self, page: str, pause: float = 0) -> list[str]:
        return self.chapter_image_urls(page, fetch_page(page, pause))

    def accepts_image(self, url: str) -> bool:
        """Règle des adresses de planches : HTTPS, domaine d'images de la source, chemin du site, extension d'image."""
        parsed = urlparse(url)
        return (
            parsed.scheme == 'https'
            and self.serves_image(url)
            and parsed.path.startswith(self.image_path_prefix)
            and bool(IMAGE_EXT.search(parsed.path))
        )
