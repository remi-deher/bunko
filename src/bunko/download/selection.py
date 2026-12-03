"""Numéros de chapitres : noms de fichiers, sélection (« 1-10,12,14.5 ») et noms de livres regroupés."""

import hashlib
import re
from decimal import Decimal

from bunko.naming import is_volume, volume_key, volume_number


def chapter_label(number):
    """Nom de fichier d'un chapitre (« chapitre-010-5 ») ou d'un volume (« volume-003 », clé `bunko.naming.volume_key`)."""
    prefix = 'chapitre'
    if is_volume(number):
        prefix, number = 'volume', volume_number(number)
    whole, dot, fraction = format(number, 'f').partition('.')
    return f'{prefix}-{int(whole):03d}' + (f'-{fraction}' if dot else '')


def label_number(label):
    """Numéro (clé) d'un nom de chapitre ou de volume : « chapitre-010-5 » → « 10.5 », « volume-003 » → « 10003 »."""
    volume = label.startswith('volume-')
    whole, _, fraction = label.removeprefix('chapitre-').removeprefix('volume-').partition('-')
    number = (whole.lstrip('0') or '0') + ('.' + fraction if fraction else '')
    return format(volume_key(Decimal(number)), 'f') if volume else number


LABEL_RE = re.compile(r'(?:chapitre|volume)-\d+(?:-\d+)?')


def label_key(label):
    """Numéro (clé) d'un nom de livre de chapitre ou de volume, ou None si le nom n'en est pas un (livre regroupé…)."""
    return label_number(label) if LABEL_RE.fullmatch(label) else None


def book_stem(label, prefix=None):
    """Nom (sans extension) du livre d'un chapitre. Sans `prefix` : le nom historique (« chapitre-010-5 ») ; avec le nom du
    dossier de la série (rangement pour lecteur externe) : « Ma série - ch. 010.5 » ou « Ma série - vol. 003 »."""
    if not prefix:
        return label
    unit = 'vol' if label.startswith('volume-') else 'ch'
    return f'{prefix} - {unit}. {label.split("-", 1)[1].replace("-", ".")}'


def stem_key(stem, prefix=None):
    """Numéro (clé) d'un livre de chapitre ou de volume d'après son nom, ou None (livre regroupé, fichier étranger)."""
    if not prefix:
        return label_key(stem)
    match = re.fullmatch(re.escape(prefix) + r' - (ch|vol)\. (\d+)(?:\.(\d+))?', stem)
    if not match:
        return None
    unit = 'volume' if match[1] == 'vol' else 'chapitre'
    return label_number(f'{unit}-{match[2]}' + (f'-{match[3]}' if match[3] else ''))


def is_grouped_stem(stem, prefix=None):
    if not prefix:
        return stem.startswith('livre-chapitres-')
    return bool(re.fullmatch(re.escape(prefix) + r' - (?:ch|vol)\. [\d.]+-[\d.]+ \[[0-9a-f]{10}\]', stem))


def explicit_selection_numbers(selection):
    """Liste des chapitres si `selection` ne contient que des numéros explicites (aucune plage `a-b`), sinon None."""
    chosen = []
    seen = set()
    for token in selection.split(','):
        token = token.strip()
        if not re.fullmatch(r'\d+(?:\.\d+)?', token):
            return None
        val = Decimal(token)
        if val not in seen:
            seen.add(val)
            chosen.append(val)
    return sorted(chosen) if chosen else None


def parse_selection(selection, available):
    chosen = set()
    for token in selection.split(','):
        token = token.strip()
        match = re.fullmatch(r'(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?', token)
        if not match:
            raise ValueError(f'sélection invalide : {token!r} ; exemple : 1-10, 12, 14.5')
        start = Decimal(match.group(1))
        end = Decimal(match.group(2)) if match.group(2) else start
        if end < start:
            raise ValueError(f'plage inversée : {token}')
        if start == end and start not in available:
            raise ValueError(f'chapitre {start} introuvable')
        matches = {n for n in available if start <= n <= end}
        if not matches:
            raise ValueError(f'aucun chapitre disponible dans {token}')
        chosen.update(matches)
    return sorted(chosen)


def grouped_name(group, prefix=None):
    # Le condensat distingue les sélections discontinues avec les mêmes bornes.
    identifiers = ','.join(map(str, group))
    digest = hashlib.sha256(identifiers.encode()).hexdigest()[:10]
    first = chapter_label(group[0]).removeprefix('chapitre-')
    last = chapter_label(group[-1]).removeprefix('chapitre-')
    if not prefix:
        return f'livre-chapitres-{first}-a-{last}-{digest}'
    unit = 'vol' if first.startswith('volume-') else 'ch'
    first, last = (x.removeprefix('volume-').replace('-', '.') for x in (first, last))
    return f'{prefix} - {unit}. {first}-{last} [{digest}]'
