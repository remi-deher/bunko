"""Titres et numéros de chapitres."""

import re
from decimal import Decimal

# Un volume (tome entier) est rangé parmi les chapitres de sa série sous la clé VOLUME_BASE + numéro : les deux numérotations
# ne se heurtent jamais, deux sources qui exposent le volume 3 le rangent sous la même clé (donc se regroupent), et tout le
# reste (base, suivi, tâches, sélections) continue de ne manipuler que des nombres. La même constante est dans
# frontend/src/lib/contracts.js, généré par `python -m bunko.contracts.export` (un test vérifie qu'il est à jour).
VOLUME_BASE = Decimal(10000)


def volume_key(number):
    """Clé d'un volume parmi les chapitres de sa série : le volume 3 devient 10003."""
    return VOLUME_BASE + Decimal(number)


def is_volume(key):
    return Decimal(key) >= VOLUME_BASE


def volume_number(key):
    """Numéro de volume d'une clé de volume : 10003 devient 3."""
    return Decimal(key) - VOLUME_BASE


def unit_title(key):
    """« Chapitre 12 » ou « Volume 3 » : titre d'un chapitre ou d'un volume (signets des livres)."""
    key = Decimal(key)
    return (
        f'Volume {format(volume_number(key).normalize(), "f")}' if is_volume(key) else f'Chapitre {format(key.normalize(), "f")}'
    )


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
