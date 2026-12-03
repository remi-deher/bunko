"""Stratégies de lecture des planches déjà accessibles dans une session de navigateur."""

import json

from bunko.download.images import atomic_target, valid_image
from bunko.download.pages import save_pages
from bunko.media import IMG_EXT, image_extension
from bunko.waiting import poll_until


def wait_for_canvas_group(browser, timeout=20):
    def single_group():
        groups = browser.closed_canvas_groups()
        return groups[0] if len(groups) == 1 and groups[0] else None

    return poll_until(single_group, timeout, 'images du lecteur introuvables ou structure ambiguë', interval=0.25)


def save_canvas_pages(browser, folder, nodes, viewport_height=2400, progress=None):
    """Capture une liste ordonnée de canevas sélectionnés par la source."""

    def read_canvas(node):
        nonlocal viewport_height
        raw, viewport_height = browser.capture_stable_canvas(node, viewport_height=viewport_height)
        return raw

    return save_pages(folder, nodes, read_canvas, extensions=('.png',), progress=progress)


def save_decoded_images(folder, images, progress=None):
    """Enregistre des planches déjà obtenues sous forme d'octets, dans l'ordre donné."""
    return save_pages(folder, images, lambda image: image, progress=progress)


def save_decoded_image(folder, image, index):
    """Publie atomiquement une planche validée pour le lecteur progressif."""
    extension = image_extension(image)
    if extension not in IMG_EXT:
        raise RuntimeError('format d’image non reconnu')
    target = folder / f'{index:03d}{extension}'

    def write(temp):
        temp.write_bytes(image)
        if not valid_image(temp):
            raise RuntimeError('image endommagée ou format non pris en charge')

    atomic_target(target, write)


def dom_image_urls(browser, selector, timeout=20):
    """Lit les URL HTTP de balises img en ordre DOM, pour un lecteur à liste fixe."""
    collection = f'document.querySelectorAll({json.dumps(selector)})'
    count = poll_until(lambda: browser.evaluate(f'return {collection}.length'), timeout, 'aucune planche trouvée dans le lecteur')
    urls = []
    for index in range(count):
        element = f'{collection}[{index}]'
        browser.evaluate(f'{element}.scrollIntoView({{block:"center"}})')
        url = poll_until(
            lambda element=element: browser.evaluate(
                f'const img = {element}; return img?.complete && img.naturalWidth && img.currentSrc'
            ),
            timeout,
            f'page {index + 1} : image non chargée',
        )
        if not url.startswith(('https://', 'http://')):
            raise RuntimeError(f'page {index + 1} : image sans adresse HTTP')
        urls.append(url)
    if browser.evaluate(f'return {collection}.length') != count:
        raise RuntimeError('le nombre de planches a changé pendant la lecture')
    return urls
