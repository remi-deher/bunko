"""Titres et numéros de chapitres."""

import re
from decimal import Decimal


def slug_title(slug):
    """Titre de repli quand la source n'en a pas donné : sans le numéro interne de Mangas Origines (« 831-the-beginning… »)."""
    title = slug.split(':')[-1].replace('-', ' ').title()
    return re.sub(r'^\d{3,}\s+', '', title) or title


def legacy_slug_title(slug):
    return slug.split(':')[-1].replace('-', ' ').title()


def clean_title(title):
    title = ' '.join((title or '').split())
    return title[:200] or None


def num(value):
    """Clé de tri d'un numéro de chapitre ; -1 s'il est invalide."""
    try:
        return Decimal(value)
    except Exception:
        return Decimal(-1)


def canon_chapter(value):
    """Libellé canonique d'un numéro de chapitre : « 012 », « 12.0 » et « 12.00 » donnent « 12 » ; « 12.50 » donne « 12.5 ».
    Un libellé qui n'est pas un nombre est renvoyé tel quel. Deux sources unifient leurs chapitres sur ce libellé."""
    try:
        d = Decimal(str(value).strip().replace(',', '.'))
    except Exception:
        return str(value)
    if not d.is_finite():
        return str(value)
    return format(d.normalize(), 'f') if d else '0'
