"""Stratégies de lecture des planches déjà accessibles dans une session de navigateur."""

import json
import time

from bunko.download.pages import save_pages


def wait_for_canvas_group(browser, timeout=20):
    deadline = time.monotonic() + timeout
    while True:
        groups = browser.closed_canvas_groups()
        if len(groups) == 1 and groups[0]:
            return groups[0]
        if time.monotonic() >= deadline:
            raise RuntimeError('images du lecteur introuvables ou structure ambiguë')
        time.sleep(1)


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


def dom_image_urls(browser, selector, timeout=20):
    """Lit les URL HTTP de balises img en ordre DOM, pour un lecteur à liste fixe."""
    collection = f'document.querySelectorAll({json.dumps(selector)})'
    deadline = time.monotonic() + timeout
    while not (count := browser.evaluate(f'return {collection}.length')):
        if time.monotonic() >= deadline:
            raise RuntimeError('aucune planche trouvée dans le lecteur')
        time.sleep(0.2)
    urls = []
    for index in range(count):
        element = f'{collection}[{index}]'
        browser.evaluate(f'{element}.scrollIntoView({{block:"center"}})')
        deadline = time.monotonic() + timeout
        while True:
            url = browser.evaluate(f'const img = {element}; return img?.complete && img.naturalWidth && img.currentSrc')
            if url:
                if not url.startswith(('https://', 'http://')):
                    raise RuntimeError(f'page {index + 1} : image sans adresse HTTP')
                urls.append(url)
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f'page {index + 1} : image non chargée')
            time.sleep(0.2)
    if browser.evaluate(f'return {collection}.length') != count:
        raise RuntimeError('le nombre de planches a changé pendant la lecture')
    return urls
