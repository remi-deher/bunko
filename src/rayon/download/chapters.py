"""Téléchargement des images d'un chapitre."""

import sys
import time

from PIL import Image

from rayon import sources
from rayon.download import http
from rayon.download.images import IMG_EXT, atomic_target, image_extension, valid_image
from rayon.download.progress import noop
from rayon.download.selection import label_number


def download_chapter(label, page, source, pause, ignore_error=False, progress=noop):
    """Télécharge un chapitre avec la source qui possède cette adresse ; renvoie (images, nombre ignoré)."""
    print(f'{label} : lecture de {page}', flush=True)
    progress(event='chapter', chapter=label_number(label))
    owner = sources.for_url(page)
    if owner is None:
        raise RuntimeError(f'aucune source ne gère cette adresse : {page}')
    return owner.download_chapter(label, page, source, pause, ignore_error, progress)


def download_http_chapter(owner, label, page, source, pause, ignore_error=False, progress=noop):
    """Téléchargement générique des sources HTTP : la source fournit les adresses d'images de la page."""
    progress = progress or noop
    content, content_type = http.fetch(page)
    time.sleep(pause)
    if content_type not in ('text/html', 'application/xhtml+xml'):
        raise RuntimeError(f'la page reçue ne semble pas être du HTML ({content_type})')
    image_urls = owner.chapter_image_urls(page, content)
    if not image_urls:
        raise RuntimeError('aucune image trouvée : structure du site différente ou accès bloqué')
    folder = source / label
    folder.mkdir(parents=True, exist_ok=True)
    images = []
    total = len(image_urls)
    for index, url in enumerate(image_urls, 1):
        prefix = f'{index:03d}'
        existing = [folder / (prefix + ext) for ext in IMG_EXT]
        available = next((p for p in existing if p.is_file() and valid_image(p)), None)
        if available:
            print(f'  {prefix}/{total:03d} : déjà présente', flush=True)
            images.append(available)
            progress(event='image', image=index, images=total)
            continue
        try:
            data, _ = http.fetch(url, referer=page)
            time.sleep(pause)
            extension = image_extension(data)
            if not extension:
                raise RuntimeError(f'la page {index} ne contient pas une image reconnue : {url}')
            target = folder / (prefix + extension)

            def write_image(temp):
                temp.write_bytes(data)
                if not valid_image(temp):
                    raise RuntimeError(f'image {index} endommagée ou format non pris en charge')

            atomic_target(target, write_image)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            if not ignore_error or 'HTTP 403' in str(exc):
                raise
            print(f'  Attention : image source {index} ignorée ({url}) : {exc}', file=sys.stderr, flush=True)
            continue
        images.append(target)
        print(f'  {prefix}/{total:03d} : enregistrée', flush=True)
        progress(event='image', image=index, images=total)
    if not images:
        raise RuntimeError('aucune image valide : aucun livre ne sera créé')
    if len(images) != total:
        print(
            f'  Attention : chapitre incomplet, {total - len(images)} image(s) ignorée(s) sur {total}.',
            file=sys.stderr,
            flush=True,
        )
    return images, total - len(images)
