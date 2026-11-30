"""Contrat commun des sources (sites de lecture). Une source = une sous-classe de `Source`, enregistrée par `register`."""
from pathlib import Path
from urllib.parse import urljoin, urlparse


def safe_cover(url, base):
    """Adresse de couverture absolue http(s), ou None."""
    if not url:
        return None
    url = urljoin(base, url.strip())
    return url if urlparse(url).scheme in ('http', 'https') and len(url) < 2000 else None


class Source:
    # --- Identité (à renseigner) ---
    id = ''                  # clé stable : API (/api/search/<id>), préfixe de dossier
    name = ''                # nom affiché
    short = ''               # pastille courte
    hosts = ()               # noms d'hôte reconnus
    url_hint = ''            # forme d'URL attendue, pour le message d'erreur
    slug_prefix = ''         # préfixe des slugs de cette source ('' = source historique, sans préfixe)
    order = 100              # ordre d'affichage et de reconnaissance des URL
    # --- Capacités ---
    needs_browser = False    # navigateur nécessaire : worker persistant, préchauffe
    failure_cooldown = False # délai imposé après des échecs d'actualisation
    can_preview = False      # aperçu d'un chapitre non téléchargé

    # --- Obligatoire ---
    def parse_url(self, parsed):
        """URL de série reconnue → (url canonique, slug) ; sinon None. `parsed` : urlparse déjà validé."""
        raise NotImplementedError

    def search(self, q):
        """→ [{'url','title','source'}] (le champ 'source' vaut `self.name`)."""
        raise NotImplementedError

    def discover(self, series_url, pause=0, progress=None):
        """→ {Decimal(numéro): url du chapitre}."""
        raise NotImplementedError

    # --- Optionnel ---
    def meta(self, url):
        """→ {'cover': str|None, 'title': str|None}. Ne doit jamais lever."""
        return {'cover': None, 'title': None}

    def chapter_image_urls(self, page, content):
        """Sources par HTTP : adresses des images, à partir du HTML de la page du chapitre."""
        raise NotImplementedError

    def download_chapter(self, label, page, root, pause, ignore_error=False, progress=None):
        """→ (liste d'images, nombre ignoré). Par défaut : page HTTP puis `chapter_image_urls`.
        `progress(event='image', image=i, images=n)` est appelé après chaque image (voir rayon.download.progress)."""
        from rayon.download.chapters import download_http_chapter  # import tardif : chapters importe le registre
        return download_http_chapter(self, label, page, root, pause, ignore_error, progress)

    def preview_images(self, page):
        """Aperçu : adresses des images d'un chapitre (si `can_preview`). Lève RuntimeError."""
        raise NotImplementedError

    def warm(self, timeout=45):
        """Prépare le navigateur (sources `needs_browser`)."""

    def close(self):
        """Libère les ressources."""

    # --- Dossiers locaux ---
    def local_slug(self, slug):
        return slug[len(self.slug_prefix):] if self.slug_prefix and slug.startswith(self.slug_prefix) else slug

    def library_dir(self):
        return Path.home() / 'Mangas' / self.id

    def images_dir(self, slug):
        return self.library_dir() / self.local_slug(slug) / 'images'

    def books_dir(self, slug):
        return self.library_dir() / self.local_slug(slug) / 'livres'
