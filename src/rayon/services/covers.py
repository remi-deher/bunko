"""Couvertures copiées localement (hors ligne, sans hotlink)."""
import hashlib
import io

from rayon.config import COVERS
from rayon.download import engine as core


def cache_cover(url, cover):
    """Copie la couverture dans data/covers. Repli : adresse distante."""
    if not cover:
        return None
    try:
        data, _ = core.fetch(cover, referer=url, retries=1)
        ext = core.image_extension(data)
        if not ext or len(data) > 8_000_000:
            raise ValueError('image de couverture invalide')
        core.Image.open(io.BytesIO(data)).verify()
        name = hashlib.sha256(url.encode()).hexdigest()[:16] + ext
        COVERS.mkdir(exist_ok=True)
        core.atomic_target(COVERS / name, lambda t: t.write_bytes(data))
        return 'local:' + name
    except Exception:
        return cover
