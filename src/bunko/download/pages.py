"""Sauvegarde ordonnée des planches, avec validation et reprise."""

import sys
from pathlib import Path

from PIL import Image

from bunko.download.images import atomic_target, valid_image
from bunko.download.progress import noop
from bunko.http import AccessDenied, caused_by
from bunko.media import IMG_EXT, image_extension


def save_pages(folder, pages, read_page, *, extensions=IMG_EXT, ignore_error=False, progress=None):
    """read_page retourne les octets de la planche demandée, uniquement si elle manque."""
    emit = progress or noop
    folder.mkdir(parents=True, exist_ok=True)
    images: list[Path] = []
    total = len(pages)
    for index, page in enumerate(pages, 1):
        prefix = f'{index:03d}'
        existing = [folder / (prefix + ext) for ext in extensions]
        available = next((p for p in existing if p.is_file() and valid_image(p)), None)
        if available:
            print(f'  {prefix}/{total:03d} : déjà présente', flush=True)
            images.append(available)
            emit(event='image', image=index, images=total)
            continue
        try:
            data = read_page(page)
            extension = image_extension(data)
            if extension not in extensions:
                raise RuntimeError('format d’image non reconnu')
            target = folder / (prefix + extension)

            def write_image(temp: Path) -> None:
                temp.write_bytes(data)
                if not valid_image(temp):
                    raise RuntimeError('image endommagée ou format non pris en charge')

            atomic_target(target, write_image)
        except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
            if not ignore_error or caused_by(exc, AccessDenied):  # un refus du site n'est jamais ignoré
                raise RuntimeError(f'page {index}/{total} : {exc}') from exc
            print(f'  Attention : image source {index} ignorée ({page}) : {exc}', file=sys.stderr, flush=True)
            continue
        images.append(target)
        print(f'  {prefix}/{total:03d} : enregistrée', flush=True)
        emit(event='image', image=index, images=total)
    if total and not images:
        raise RuntimeError('aucune image valide : aucun livre ne sera créé')
    if len(images) != total:
        print(
            f'  Attention : chapitre incomplet, {total - len(images)} image(s) ignorée(s) sur {total}.',
            file=sys.stderr,
            flush=True,
        )
    return images, total - len(images)
