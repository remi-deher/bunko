"""Couvertures copiées localement (hors ligne, sans hotlink)."""

import hashlib
import io
import logging
import re
from pathlib import Path

from PIL import Image

from bunko import http
from bunko.config import COVERS
from bunko.download.images import atomic_target, image_extension
from bunko.errors import NotFoundError

log = logging.getLogger(__name__)

COVER_NAME_RE = re.compile(r'[0-9a-f]{16}\.(?:jpg|png|webp|gif|avif)')


def cache_cover(url: str, cover: str | None) -> str | None:
    """Copie la couverture dans data/covers. Repli : adresse distante."""
    if not cover:
        return None
    try:
        data, _ = http.fetch(cover, referer=url, retries=1)
        ext = image_extension(data)
        if not ext or len(data) > 8_000_000:
            raise ValueError('image de couverture invalide')
        Image.open(io.BytesIO(data)).verify()
        name = hashlib.sha256(url.encode()).hexdigest()[:16] + ext
        COVERS.mkdir(exist_ok=True)
        atomic_target(COVERS / name, lambda t: t.write_bytes(data))
        return 'local:' + name
    except Exception as exc:
        log.warning('Couverture non mise en cache (%s) : %s', cover, exc)
        return cover


def resolve_cover_file(name: str) -> Path:
    """Valide le nom et renvoie le chemin local d'une couverture mise en cache."""
    if not COVER_NAME_RE.fullmatch(name):
        raise NotFoundError('Couverture introuvable.')
    p = COVERS / name
    if p.is_symlink() or not p.is_file():
        raise NotFoundError('Couverture introuvable.')
    return p
