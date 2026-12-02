"""Contrat commun des sources (sites de lecture).

`bunko.sources` est indépendant du moteur `bunko.download` et de la couche API : une source décrit
uniquement l'identité du site, la reconnaissance d'URL, la recherche et la découverte des chapitres,
ainsi que ses capacités optionnelles (voir `bunko.sources.contracts`).
"""

from decimal import Decimal
from pathlib import Path
from urllib.parse import ParseResult, urljoin, urlparse

from bunko.config import library_root
from bunko.sources.contracts import (
    CapturePreviewSource,
    ChapterImagesSource,
    DiscoveryMap,
    ProgressCallback,
    SearchHit,
    SeriesMeta,
    StopCallback,
    empty_meta,
)


def safe_cover(url: str | None, base: str) -> str | None:
    """Adresse de couverture absolue http(s), ou None."""
    if not url:
        return None
    resolved = urljoin(base, url.strip())
    return resolved if urlparse(resolved).scheme in ('http', 'https') and len(resolved) < 2000 else None


# --- Aides communes aux adaptateurs -------------------------------------------------------------------------------------
SEARCH_TITLE_MAX = 120


def squash(text: str | None) -> str:
    """Texte sur une ligne, espaces multiples réduits à un seul."""
    return ' '.join((text or '').split())


def has_class(attrs: dict, name: str) -> bool:
    """Vrai si la balise HTML (attributs de `HTMLParser`) porte la classe CSS `name`."""
    return name in (attrs.get('class') or '').split()


def on_domains(url: str, domains: tuple[str, ...]) -> bool:
    """Vrai si l'adresse appartient à l'un de ces domaines ou à l'un de leurs sous-domaines."""
    host = (urlparse(url).hostname or '').lower()
    return any(host == d or host.endswith('.' + d) for d in domains)


def unit_number(whole: str, fraction: str | None = None) -> Decimal:
    """Numéro de chapitre ou de volume lu en deux parties (« 12 » et « 5 » → 12.5)."""
    return Decimal(whole + ('.' + fraction if fraction else ''))


def add_unique(found: dict[Decimal, str], number: Decimal, url: str, what: str = 'le numéro') -> None:
    """Range `url` sous `number` ; RuntimeError si ce numéro désigne déjà une autre adresse (variantes ambiguës d'un même
    chapitre : on refuse plutôt que de mélanger deux chapitres)."""
    if number in found and found[number] != url:
        raise RuntimeError(f'plusieurs URL trouvées pour {what} {number}')
    found[number] = url


class Source:
    # --- Identité (à renseigner par chaque adaptateur) ---
    id: str = ''  # clé stable : API (/api/search/<id>), sous-dossier de bibliothèque
    name: str = ''  # nom affiché
    short: str = ''  # pastille courte
    hosts: tuple[str, ...] = ()  # noms d'hôte reconnus
    url_hint: str = ''  # forme d'URL attendue, pour le message d'erreur
    slug_prefix: str = ''  # préfixe des slugs de cette source ('' = source historique, sans préfixe)
    order: int = 100  # ordre d'affichage et de reconnaissance des URL

    # --- Images (couvertures et planches) : ce que la source impose pour qu'on les récupère ---
    image_hosts: tuple[str, ...] = ()  # domaines (sous-domaines compris) qui servent ses images ; à défaut, `hosts`
    user_agent: str | None = None  # User-Agent imposé par le site (None : celui du projet)

    # --- Comportement déclaré (les autres capacités sont les protocoles de `sources.contracts` qu'elle implémente) ---
    needs_browser: bool = False  # navigateur nécessaire : worker persistant, préchauffe (`warm`)
    failure_cooldown: bool = False  # délai imposé après des échecs d'actualisation

    @property
    def can_preview(self) -> bool:
        """Aperçu d'un chapitre non téléchargé : par ses adresses d'images ou par capture dans le navigateur."""
        return isinstance(self, ChapterImagesSource | CapturePreviewSource)

    # --- Contrat principal ---
    def parse_url(self, parsed: ParseResult) -> tuple[str, str] | None:
        """URL de série reconnue → (url canonique, slug) ; sinon None. `parsed` : urlparse déjà validé."""
        raise NotImplementedError

    def search(self, q: str) -> list[SearchHit]:
        """→ [{'url', 'title', 'source'}] (le champ 'source' vaut `self.name`)."""
        raise NotImplementedError

    def discover(
        self,
        series_url: str,
        pause: float = 0,
        progress: ProgressCallback | None = None,
        stop: StopCallback | None = None,
    ) -> DiscoveryMap:
        """→ {Decimal(numéro): url du chapitre}. `stop()` vrai : interrompre une découverte longue (RuntimeError)."""
        raise NotImplementedError

    # --- Métadonnées et cycle de vie optionnels ---
    def meta(self, url: str) -> SeriesMeta:
        """→ {'cover': str | None, 'title': str | None}. Ne doit jamais lever."""
        return empty_meta()

    def warm(self, timeout: float = 45) -> None:
        """Prépare le navigateur (sources `needs_browser`)."""

    def close(self) -> None:
        """Libère les ressources."""

    # --- Images ---
    def serves_image(self, url: str) -> bool:
        """Vrai si l'adresse appartient à un domaine d'images de cette source (ou à l'un de ses sous-domaines)."""
        return on_domains(url, self.image_hosts or self.hosts)

    def image_referer(self, url: str, page: str | None = None) -> str | None:
        """Referer à envoyer pour récupérer une image : la page qui la contient, à défaut l'accueil du site (beaucoup de
        sites refusent une image demandée sans Referer)."""
        return page or (f'https://{self.hosts[0]}/' if self.hosts else None)

    # --- Recherche ---
    def hit(
        self, url: str, title: str, cover: str | None = None, cover_base: str | None = None, chapters: int | None = None
    ) -> SearchHit:
        """Résultat de recherche de cette source : titre sur une ligne et tronqué, couverture rendue absolue (par rapport à
        `cover_base`, à défaut `url`) et gardée seulement si elle est valide, nombre de chapitres s'il est connu."""
        hit: SearchHit = {'url': url, 'title': squash(title)[:SEARCH_TITLE_MAX], 'source': self.name}
        image = safe_cover(cover, cover_base or url)
        if image:
            hit['cover'] = image
        if chapters is not None:
            hit['chapters'] = chapters
        return hit

    # --- Dossiers locaux (basés sur la racine configurable `config.library_root()`) ---
    def local_slug(self, slug: str) -> str:
        return slug[len(self.slug_prefix) :] if self.slug_prefix and slug.startswith(self.slug_prefix) else slug

    def library_dir(self, root: Path | None = None) -> Path:
        """Dossier de la source dans une bibliothèque (`root`, sinon la racine par défaut)."""
        return (root or library_root()) / self.id

    def images_dir(self, slug: str, root: Path | None = None) -> Path:
        return self.library_dir(root) / self.local_slug(slug) / 'images'

    def books_dir(self, slug: str, root: Path | None = None) -> Path:
        return self.library_dir(root) / self.local_slug(slug) / 'livres'
