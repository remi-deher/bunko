"""`ComicInfo.xml` des livres CBZ : valeurs automatiques, retouches de l'utilisateur et écriture.

Une valeur vient, de la moins à la plus prioritaire : des valeurs automatiques (titre de la série, numéro, langue), des
retouches de la série, puis des retouches du livre. Un champ vide laisse la valeur du niveau précédent. Le nombre de pages
et les signets sont toujours calculés à partir du fichier.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from decimal import Decimal

from bunko.naming import canon_chapter, is_volume, unit_title, volume_number

NAME = 'ComicInfo.xml'
DEFAULT_LANGUAGE = 'fr'
MANGA_RTL, MANGA_NO = 'YesAndRightToLeft', 'No'
SERIES_FIELDS = ('Series', 'Writer', 'Penciller', 'Publisher', 'Genre', 'Summary', 'LanguageISO', 'Manga')
BOOK_FIELDS = ('Title', 'Number', 'Year', 'Writer', 'Summary')
# Ordre d'écriture des éléments gérés ; les éléments inconnus d'un fichier existant sont conservés après eux.
ORDER = (
    'Title',
    'Series',
    'Number',
    'Volume',
    'Summary',
    'Year',
    'Writer',
    'Penciller',
    'Publisher',
    'Genre',
    'PageCount',
    'LanguageISO',
    'Manga',
)
# Caractères de contrôle et non-caractères interdits en XML ; les demi-codets isolés sont retirés à part (voir `_text`).
_FORBIDDEN = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def _text(value: str) -> str:
    """Texte qu'un document XML accepte."""
    return _FORBIDDEN.sub('', value.encode(errors='ignore').decode()).strip()


def clean(fields: Mapping[str, str | None] | None, allowed: Sequence[str]) -> dict[str, str]:
    """Champs autorisés et non vides, sans les caractères qu'un document XML refuse."""
    out = {}
    for key in allowed:
        value = _text(str((fields or {}).get(key) or ''))
        if value:
            out[key] = value
    return out


def defaults(series_title: str | None, chapters: Sequence[str]) -> dict[str, str]:
    """Valeurs automatiques d'un livre qui contient `chapters` (clés de chapitres ou de volumes)."""
    out = {'Series': series_title or '', 'LanguageISO': DEFAULT_LANGUAGE}
    keys = [Decimal(str(c)) for c in chapters]
    if len(keys) == 1:
        key = keys[0]
        if is_volume(key):
            out['Volume'] = canon_chapter(volume_number(key))
        else:
            out['Number'] = canon_chapter(key)
        out['Title'] = unit_title(key)
    elif keys:
        first, last = unit_title(keys[0]), unit_title(keys[-1])
        if is_volume(keys[0]) == is_volume(keys[-1]):
            word = 'Volumes' if is_volume(keys[0]) else 'Chapitres'
            out['Title'] = f'{word} {first.split()[-1]} à {last.split()[-1]}'
        else:
            out['Title'] = f'{first} à {last}'
    return clean(out, ORDER)


def merge(automatic: Mapping[str, str], series: Mapping[str, str] | None, book: Mapping[str, str] | None) -> dict[str, str]:
    return {**automatic, **clean(series, SERIES_FIELDS), **clean(book, BOOK_FIELDS)}


def build(
    fields: Mapping[str, str],
    page_count: int,
    mode: str = 'webtoon',
    bookmarks: Sequence[tuple[int, str]] | None = None,
    existing: ET.Element | None = None,
) -> bytes:
    """Contenu du `ComicInfo.xml`. `existing` : fichier déjà présent dans le livre, dont on conserve les signets, le sens de
    lecture (sauf retouche) et les éléments que Bunko ne gère pas."""
    values = dict(fields)
    previous = existing.findtext('Manga') if existing is not None else None
    values.setdefault('Manga', previous or (MANGA_RTL if mode == 'manga' else MANGA_NO))
    values['PageCount'] = str(page_count)
    root = ET.Element('ComicInfo')
    for tag in ORDER:
        if values.get(tag):
            ET.SubElement(root, tag).text = values[tag]
    if bookmarks:
        pages = ET.SubElement(root, 'Pages')
        for index, title in bookmarks:
            ET.SubElement(pages, 'Page', Image=str(index), Bookmark=title)
    if existing is not None:
        root.extend(child for child in existing if child.tag not in ORDER)
    ET.indent(root)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
