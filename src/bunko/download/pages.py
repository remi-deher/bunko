"""Sauvegarde ordonnée des planches, avec validation et reprise."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from bunko.download.images import atomic_target, valid_image
from bunko.download.progress import noop
from bunko.http import AccessDenied, caused_by
from bunko.media import IMG_EXT, image_extension


def save_pages(folder, pages, read_page, *, extensions=IMG_EXT, ignore_error=False, progress=None, workers=1):
    """read_page retourne les octets de la planche demandée, uniquement si elle manque. Avec `workers` > 1, les planches
    manquantes sont lues par un petit réservoir de fils (read_page doit alors pouvoir être appelée en parallèle) ; les
    résultats, les messages et la progression restent dans l'ordre des planches."""
    emit = progress or noop
    folder.mkdir(parents=True, exist_ok=True)
    images: list[Path] = []
    total = len(pages)

    def fetch_and_write(prefix, page):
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
        return target

    jobs = []  # (index, prefix, page, planche déjà présente)
    for index, page in enumerate(pages, 1):
        prefix = f'{index:03d}'
        existing = [folder / (prefix + ext) for ext in extensions]
        jobs.append((index, prefix, page, next((p for p in existing if p.is_file() and valid_image(p)), None)))

    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='bunko-page') if workers > 1 else None
    futures = {}
    try:
        if pool is not None:
            futures = {
                index: pool.submit(fetch_and_write, prefix, page) for index, prefix, page, available in jobs if not available
            }
        for index, prefix, page, available in jobs:
            if available:
                print(f'  {prefix}/{total:03d} : déjà présente', flush=True)
                images.append(available)
                emit(event='image', image=index, images=total)
                continue
            try:
                target = futures[index].result() if pool is not None else fetch_and_write(prefix, page)
            except (RuntimeError, OSError, ValueError, Image.DecompressionBombError) as exc:
                if not ignore_error or caused_by(exc, AccessDenied):  # un refus du site n'est jamais ignoré
                    raise RuntimeError(f'page {index}/{total} : {exc}') from exc
                print(f'  Attention : image source {index} ignorée ({page}) : {exc}', file=sys.stderr, flush=True)
                continue
            images.append(target)
            print(f'  {prefix}/{total:03d} : enregistrée', flush=True)
            emit(event='image', image=index, images=total)
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)  # une erreur fatale annule les planches qui n'ont pas démarré
    if total and not images:
        raise RuntimeError('aucune image valide : aucun livre ne sera créé')
    if len(images) != total:
        print(
            f'  Attention : chapitre incomplet, {total - len(images)} image(s) ignorée(s) sur {total}.',
            file=sys.stderr,
            flush=True,
        )
    return images, total - len(images)
