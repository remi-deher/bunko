"""Couvertures copiées localement (hors ligne, sans hotlink)."""

import hashlib
import io
import logging
import re
from pathlib import Path

from PIL import Image, ImageOps

from bunko import http
from bunko.config import COVERS
from bunko.download.images import atomic_target, image_extension
from bunko.errors import NotFoundError

log = logging.getLogger(__name__)

COVER_NAME_RE = re.compile(r'[0-9a-f]{12}(?:-[0-9a-f]{4}|[0-9a-f]{4})\.(?:jpg|png|webp|gif|avif)')
MAX_COVER_BYTES = 8_000_000
THUMB_SIZE = (480, 720)


def _encode_thumbnail(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        has_alpha = img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info)
        img = img.convert('RGBA' if has_alpha else 'RGB')
        img.thumbnail(THUMB_SIZE, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='WEBP', quality=82, method=4)
        return buf.getvalue()


def cache_cover(url: str, cover: str | None) -> str | None:
    """Copie et redimensionne la couverture dans data/covers (miniature WebP). Repli : adresse distante."""
    if not cover:
        return None
    try:
        data, _ = http.fetch(cover, referer=url, retries=1, max_bytes=MAX_COVER_BYTES)
        ext = image_extension(data)
        if not ext or len(data) > MAX_COVER_BYTES:
            raise ValueError('image de couverture invalide')
        thumb = _encode_thumbnail(data)
        prefix = hashlib.sha256(url.encode()).hexdigest()[:12]
        content_tag = hashlib.sha256(thumb).hexdigest()[:4]
        name = f'{prefix}-{content_tag}.webp'
        COVERS.mkdir(exist_ok=True)
        atomic_target(COVERS / name, lambda t: t.write_bytes(thumb))
        for old in COVERS.glob(f'{prefix}*'):
            if old.name != name and old.is_file() and not old.is_symlink():
                old.unlink(missing_ok=True)
        return 'local:' + name
    except Exception as exc:
        log.warning('Couverture non mise en cache (%s) : %s', cover, exc)
        return cover


def remove_cached_cover(cover_value: str | None) -> None:
    """Supprime du disque une couverture `local:<nom>` si elle existe."""
    if not cover_value or not cover_value.startswith('local:'):
        return
    name = cover_value[6:]
    if not COVER_NAME_RE.fullmatch(name):
        return
    p = COVERS / name
    if p.is_file() and not p.is_symlink():
        p.unlink(missing_ok=True)


def resolve_cover_file(name: str) -> Path:
    """Valide le nom et renvoie le chemin local d'une couverture mise en cache."""
    if not COVER_NAME_RE.fullmatch(name):
        raise NotFoundError('Couverture introuvable.')
    p = COVERS / name
    if p.is_symlink() or not p.is_file():
        raise NotFoundError('Couverture introuvable.')
    return p
