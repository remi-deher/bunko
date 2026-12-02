"""Validation et écriture atomique des images et autres fichiers."""

import os
import tempfile
from pathlib import Path

from PIL import Image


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
