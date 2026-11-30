"""Couvertures copiées localement (hors ligne, sans hotlink)."""

import hashlib
import io

from PIL import Image

from rayon.config import COVERS
from rayon.download import http
from rayon.download.images import atomic_target, image_extension


def cache_cover(url, cover):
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
    except Exception:
        return cover
