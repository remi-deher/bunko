"""Couvertures copiées localement (hors ligne, sans hotlink)."""

import hashlib
import io
import logging
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageOps

from bunko import sources
from bunko.config import COVERS, DATA
from bunko.download.images import atomic_target
from bunko.errors import NotFoundError, SourceUnavailableError
from bunko.image_fetch import fetch_image
from bunko.media import IMG_EXT, image_extension

log = logging.getLogger(__name__)

COVER_NAME_RE = re.compile(r'[0-9a-f]{12}(?:-[0-9a-f]{4}|[0-9a-f]{4})(?:' + '|'.join(map(re.escape, IMG_EXT)) + ')')
LOCAL = 'local:'  # valeur enregistrée d'une couverture copiée dans data/covers : `local:<nom>`
MAX_COVER_BYTES = 8_000_000
THUMB_SIZE = (480, 720)

# Couvertures distantes servies par le proxy (résultats de recherche, séries dont la copie locale a échoué).
REMOTE = DATA / 'cover-cache'
REMOTE_TTL = 14 * 86400  # secondes
REMOTE_MAX_FILES = 600
FAILURE_TTL = 300  # une couverture qui vient d'échouer n'est pas redemandée pendant 5 minutes
_failures: dict[str, float] = {}
COVER_KEY_RE = re.compile(r'[0-9a-f]{32}')
KNOWN_MAX = 4000  # couvertures fournies par les sources et encore récupérables (les plus anciennes partent d'abord)
_known: OrderedDict[str, str] = OrderedDict()
_known_lock = threading.Lock()


def _encode_thumbnail(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        has_alpha = img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info)
        img = img.convert('RGBA' if has_alpha else 'RGB')
        img.thumbnail(THUMB_SIZE, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='WEBP', quality=82, method=4)
        return buf.getvalue()


def _thumbnail(url: str, referer: str | None = None) -> bytes:
    """Miniature WebP d'une image distante (couverture), récupérée avec les en-têtes de sa source ; erreur si ce n'est pas une
    image ou si elle dépasse MAX_COVER_BYTES."""
    data = fetch_image(url, referer, retries=1, max_bytes=MAX_COVER_BYTES)
    if not image_extension(data) or len(data) > MAX_COVER_BYTES:
        raise ValueError('image de couverture invalide')
    return _encode_thumbnail(data)


def is_local(value: str | None) -> bool:
    """Vrai pour une couverture copiée localement (`local:<nom>`)."""
    return bool(value) and value.startswith(LOCAL)  # type: ignore[union-attr]


def public_url(value: str | None) -> str | None:
    """Adresse à donner à l'interface pour la couverture enregistrée d'une série : fichier local, sinon proxy."""
    if not value:
        return None
    return '/api/covers/' + value[len(LOCAL) :] if is_local(value) else proxy_url(value)


def cache_cover(url: str, cover: str | None) -> str | None:
    """Copie et redimensionne la couverture dans data/covers (miniature WebP). Repli : adresse distante."""
    if not cover:
        return None
    try:
        thumb = _thumbnail(cover, url)
        prefix = hashlib.sha256(url.encode()).hexdigest()[:12]
        content_tag = hashlib.sha256(thumb).hexdigest()[:4]
        name = f'{prefix}-{content_tag}.webp'
        COVERS.mkdir(exist_ok=True)
        atomic_target(COVERS / name, lambda t: t.write_bytes(thumb))
        for old in COVERS.glob(f'{prefix}*'):
            if old.name != name and old.is_file() and not old.is_symlink():
                old.unlink(missing_ok=True)
        return LOCAL + name
    except Exception as exc:
        log.warning('Couverture non mise en cache (%s) : %s', cover, exc)
        return cover


def remove_cached_cover(cover_value: str | None) -> None:
    """Supprime du disque une couverture `local:<nom>` si elle existe."""
    if not is_local(cover_value):
        return
    name = cover_value[len(LOCAL) :]  # type: ignore[index]
    if not COVER_NAME_RE.fullmatch(name):
        return
    p = COVERS / name
    if p.is_file() and not p.is_symlink():
        p.unlink(missing_ok=True)


def resolve_cover_file(name: str) -> Path:
    """Valide le nom et renvoie le chemin local d'une couverture mise en cache. Le chemin est retrouvé en parcourant le
    dossier (comme pour les couvertures distantes) : il vient du disque, jamais de la requête, qui ne sert qu'à comparer."""
    if not COVER_NAME_RE.fullmatch(name):
        raise NotFoundError('Couverture introuvable.')
    found = next((p for p in COVERS.iterdir() if p.name == name), None) if COVERS.is_dir() else None
    if found is None or found.is_symlink() or not found.is_file():
        raise NotFoundError('Couverture introuvable.')
    return found


def proxy_url(url: str | None) -> str | None:
    """Adresse à donner à l'interface pour une couverture distante : `/api/cover/<clé>`. La clé désigne une couverture qu'une
    source vient elle-même de fournir ; la requête ne contient donc jamais d'adresse à télécharger. Une adresse qu'aucune
    source ne sert (ou déjà locale) est rendue telle quelle."""
    if not url or url.startswith('/') or sources.for_image_url(url) is None:
        return url
    key = hashlib.sha256(url.encode()).hexdigest()[:32]
    with _known_lock:
        _known[key] = url
        _known.move_to_end(key)
        while len(_known) > KNOWN_MAX:
            _known.popitem(last=False)
    return f'/api/cover/{key}'


def _fresh_copy(key: str) -> Path | None:
    """Copie en cache encore fraîche de la clé. Le chemin est retrouvé en parcourant le dossier : il vient du disque, jamais
    de la requête (la clé ne sert qu'à comparer)."""
    now = time.time()
    for path in REMOTE.glob('*.webp'):
        if path.stem == key and path.is_file() and not path.is_symlink() and now - path.stat().st_mtime < REMOTE_TTL:
            return path
    return None


def remote_cover(key: str) -> Path:
    """Miniature WebP d'une couverture distante désignée par sa clé, récupérée par le serveur avec les en-têtes que la
    source impose, et gardée 14 jours. Une copie encore fraîche est servie même après un redémarrage."""
    if not COVER_KEY_RE.fullmatch(key):
        raise NotFoundError('Couverture introuvable.')
    cached = _fresh_copy(key)
    if cached is not None:
        return cached
    with _known_lock:
        url = _known.get(key)  # l'adresse vient de la mémoire du serveur : la requête ne la contrôle pas
    if url is None:
        raise NotFoundError('Couverture introuvable.')
    now = time.time()
    if now - _failures.get(url, 0) < FAILURE_TTL:
        raise SourceUnavailableError('Couverture indisponible.')
    try:
        thumb = _thumbnail(url)
    except Exception as exc:
        _failures[url] = now
        log.warning('Couverture distante indisponible (%s) : %s', url, exc)
        raise SourceUnavailableError('Couverture indisponible.') from exc
    _failures.pop(url, None)
    REMOTE.mkdir(exist_ok=True)
    path = REMOTE / (hashlib.sha256(url.encode()).hexdigest()[:32] + '.webp')  # nom calculé sur l'adresse du serveur
    atomic_target(path, lambda temp: temp.write_bytes(thumb))
    _prune_remote()
    return path


def _prune_remote() -> None:
    """Garde au plus REMOTE_MAX_FILES copies : les plus anciennes partent d'abord."""
    files = [p for p in REMOTE.glob('*.webp') if p.is_file() and not p.is_symlink()]
    for old in sorted(files, key=lambda p: p.stat().st_mtime)[: max(0, len(files) - REMOTE_MAX_FILES)]:
        old.unlink(missing_ok=True)
