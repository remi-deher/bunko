"""Validation et écriture atomique des images et autres fichiers."""

import os
import tempfile
from pathlib import Path

from PIL import Image

IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif')


def image_extension(data):
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return '.gif'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return '.webp'
    if len(data) >= 12 and data[4:8] == b'ftyp' and data[8:12] in (b'avif', b'avis'):
        return '.avif'
    return None


def atomic_target(destination, writer):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix='.' + destination.name + '.', suffix='.part', dir=destination.parent)
    os.close(fd)
    try:
        writer(Path(temp_name))
        os.replace(temp_name, destination)
    finally:
        Path(temp_name).unlink(missing_ok=True)


def valid_image(path):
    try:
        with Image.open(path) as image:
            image.verify()
        return True
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
