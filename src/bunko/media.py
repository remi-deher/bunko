"""Formats d'image reconnus par Bunko : extension, type MIME et signature des octets. Une seule table pour les planches,
les couvertures, la visionneuse et la règle des adresses d'images des sources."""

# Extension → type MIME, dans l'ordre de préférence.
IMAGE_TYPES: dict[str, str] = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
    '.avif': 'image/avif',
}
IMG_EXT: tuple[str, ...] = tuple(IMAGE_TYPES)


def image_extension(data: bytes) -> str | None:
    """Extension d'après la signature des octets (pas d'après le nom), ou None si ce n'est pas une image reconnue."""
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


def is_image_name(name: str) -> bool:
    """Vrai si le nom (ou le chemin) a l'extension d'un format d'image reconnu."""
    return name.lower().endswith(IMG_EXT)


def mime_type(name_or_ext: str) -> str:
    """Type MIME d'un nom de fichier ou d'une extension ; `application/octet-stream` si le format est inconnu."""
    return IMAGE_TYPES.get('.' + name_or_ext.lower().rsplit('.', 1)[-1], 'application/octet-stream')
