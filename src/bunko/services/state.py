"""État de l'interface : progression de lecture, chapitres lus, nouveautés, préréglages, réglages."""

import re
import time
from typing import Any

from bunko import db
from bunko.contracts import ALLOWED_SETTINGS, NUM_RE, PrefsIn, ProgressIn, ReaderPrefsIn, SeenItemsIn, SettingIn
from bunko.contracts.limits import SEEN_COUNT, URL_LENGTH
from bunko.contracts.settings import REGISTRY
from bunko.db import connect
from bunko.errors import InvalidInputError
from bunko.services import settings as settings_service


def put_progress(c, b: ProgressIn, ts: float | None = None) -> None:
    db.save_reading(c, b.url, b.kind, b.name, b.chapter, b.title, b.page, ts or time.time())
    if b.chapter:
        db.mark_read(c, b.url, b.chapter)


def put_prefs(c, b: PrefsIn) -> None:
    for u in (b.url, '*'):
        db.save_prefs(c, u, b.lecture, b.format, b.grouping, b.size)


def state_view() -> dict[str, Any]:
    with connect() as c:
        read: dict[str, dict[str, int]] = {}
        for r in db.list_read_chapters(c):
            read.setdefault(r['url'], {})[r['chapter']] = 1
        return {
            'progress': {
                r['url']: {
                    'kind': r['kind'],
                    'name': r['name'],
                    'chapter': r['chapter'],
                    'title': r['title'],
                    'page': r['page'],
                    'ts': int(r['updated'] * 1000),
                }
                for r in db.list_reading(c)
            },
            'read': read,
            'seen': {r['url']: r['count'] for r in db.list_seen(c)},
            'prefs': {
                r['url']: {'lecture': r['lecture'], 'format': r['format'], 'grouping': r['grouping'], 'size': r['size']}
                for r in db.list_prefs(c)
            },
            'reader': {r['url']: r['meta'] for r in db.list_reader_prefs(c)},
            'settings': settings_service.interface_values(c),
        }


def save_progress(b: ProgressIn) -> dict[str, bool]:
    with connect() as c:
        put_progress(c, b)
    return {'ok': True}


def save_seen(b: SeenItemsIn) -> dict[str, bool]:
    if any(not SEEN_COUNT.min <= n <= SEEN_COUNT.max for n in b.items.values()):
        raise InvalidInputError('Valeur invalide.')
    with connect() as c:
        db.save_seen(c, b.items.items())
    return {'ok': True}


def save_prefs(b: PrefsIn) -> dict[str, bool]:
    with connect() as c:
        put_prefs(c, b)
    return {'ok': True}


def save_reader_prefs(b: ReaderPrefsIn) -> dict[str, bool]:
    if not all(_url_ok(u) for u in b.urls):
        raise InvalidInputError('Réglage invalide.')
    with connect() as c:
        for url in b.urls:
            db.save_reader_prefs(c, url, b.prefs.model_dump(exclude_none=True))
    return {'ok': True}


def save_setting(b: SettingIn) -> dict[str, bool]:
    if b.key not in ALLOWED_SETTINGS:  # seuls les réglages de l'interface passent par cette route
        raise InvalidInputError('Réglage invalide.')
    with connect() as c:
        if b.key == 'library' and b.value != 'all':  # identifiant d'une bibliothèque existante
            if not (b.value.isascii() and b.value.isdigit() and db.get_library(c, int(b.value))):
                raise InvalidInputError('Réglage invalide.')
            db.save_setting(c, b.key, b.value)
        else:
            settings_service.save(c, b.key, b.value)
    return {'ok': True}


def _url_ok(url: Any) -> bool:
    return isinstance(url, str) and len(url) <= URL_LENGTH


def import_state(b: dict[str, Any]) -> dict[str, Any]:
    """Migration unique des anciennes données du navigateur ; ne remplace jamais ce que la base contient déjà."""
    n = 0
    with connect() as c:
        for url, v in (b.get('progress') or {}).items():
            try:
                p = ProgressIn(
                    url=url,
                    kind=v.get('kind'),
                    name=v.get('name'),
                    chapter=v.get('chapter'),
                    title=v.get('title'),
                    page=v.get('page') or 0,
                )
                if not db.has_reading(c, url):
                    put_progress(c, p, (v.get('ts') or time.time() * 1000) / 1000)
                    n += 1
            except (ValueError, AttributeError, TypeError):
                continue
        for url, chs in (b.get('read') or {}).items():
            for ch in (chs or {}) if isinstance(chs, dict) else ():
                if isinstance(ch, str) and re.fullmatch(NUM_RE, ch) and _url_ok(url):
                    db.mark_read(c, url, ch)
        for url, cnt in (b.get('seen') or {}).items():
            if isinstance(cnt, int) and SEEN_COUNT.min <= cnt <= SEEN_COUNT.max and _url_ok(url):
                db.add_seen(c, url, cnt)
        for url, v in (b.get('prefs') or {}).items():
            try:
                prefs = PrefsIn(
                    url=url,
                    lecture=v.get('lecture'),
                    format=v.get('format'),
                    grouping=v.get('grouping'),
                    size=v.get('size') or 10,
                )
                db.add_prefs(c, url, prefs.lecture, prefs.format, prefs.grouping, prefs.size)
            except (ValueError, AttributeError, TypeError):
                continue
        for k, v in (b.get('settings') or {}).items():
            if k in ALLOWED_SETTINGS and REGISTRY[k].accepts(v):
                db.add_setting(c, k, v)
    return {'ok': True, 'progress': n}
