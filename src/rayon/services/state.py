"""État de l'interface : progression de lecture, chapitres lus, nouveautés, préréglages, réglages."""

import re
import time

from rayon import db
from rayon.db import connect
from rayon.errors import AppError
from rayon.models import NUM_RE, Prefs, Progress

SETTINGS = {
    'theme': ('auto', 'light', 'dark'),
    'sort': ('recent', 'az', 'unread', 'chapters'),
    'mode': ('scroll', 'page', 'page-rtl'),
}


def check_progress(b):
    if b.kind not in ('book', 'images', 'preview'):
        raise ValueError('Type de lecture invalide.')


def check_prefs(b):
    if (
        b.format not in ('cbz', 'pdf', 'les-deux')
        or b.lecture not in ('manga', 'webtoon')
        or b.grouping not in ('chapitre', 'ensemble', 'lots')
    ):
        raise ValueError('Réglages invalides.')


def put_progress(c, b, ts=None):
    db.save_reading(c, b.url, b.kind, b.name, b.chapter, b.title, b.page, ts or time.time())
    if b.chapter:
        db.mark_read(c, b.url, b.chapter)


def put_prefs(c, b):
    for u in (b.url, '*'):
        db.save_prefs(c, u, b.lecture, b.format, b.grouping, b.size)


def state_view():
    with connect() as c:
        read = {}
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
            'settings': {r['key']: r['value'] for r in db.list_settings(c) if r['key'] in SETTINGS},
        }


def save_progress(b):
    try:
        check_progress(b)
    except ValueError as e:
        raise AppError(400, str(e))
    with connect() as c:
        put_progress(c, b)
    return {'ok': True}


def save_seen(b):
    if any(n < 0 or n > 100000 for n in b.items.values()):
        raise AppError(400, 'Valeur invalide.')
    with connect() as c:
        db.save_seen(c, b.items.items())
    return {'ok': True}


def save_prefs(b):
    try:
        check_prefs(b)
    except ValueError as e:
        raise AppError(400, str(e))
    with connect() as c:
        put_prefs(c, b)
    return {'ok': True}


def save_setting(b):
    if b.key not in SETTINGS or b.value not in SETTINGS[b.key]:
        raise AppError(400, 'Réglage invalide.')
    with connect() as c:
        db.save_setting(c, b.key, b.value)
    return {'ok': True}


def import_state(b):
    """Migration unique des anciennes données du navigateur ; ne remplace jamais ce que la base contient déjà."""
    n = 0
    with connect() as c:
        for url, v in (b.get('progress') or {}).items():
            try:
                p = Progress(
                    url=url,
                    kind=v.get('kind'),
                    name=v.get('name'),
                    chapter=v.get('chapter'),
                    title=v.get('title'),
                    page=v.get('page') or 0,
                )
                check_progress(p)
                if not db.has_reading(c, url):
                    put_progress(c, p, (v.get('ts') or time.time() * 1000) / 1000)
                    n += 1
            except (ValueError, AttributeError, TypeError):
                continue
        for url, chs in (b.get('read') or {}).items():
            for ch in (chs or {}) if isinstance(chs, dict) else ():
                if isinstance(ch, str) and re.fullmatch(NUM_RE, ch) and isinstance(url, str) and len(url) <= 2000:
                    db.mark_read(c, url, ch)
        for url, cnt in (b.get('seen') or {}).items():
            if isinstance(cnt, int) and 0 <= cnt <= 100000 and isinstance(url, str) and len(url) <= 2000:
                db.add_seen(c, url, cnt)
        for url, v in (b.get('prefs') or {}).items():
            try:
                p = Prefs(
                    url=url,
                    lecture=v.get('lecture'),
                    format=v.get('format'),
                    grouping=v.get('grouping'),
                    size=v.get('size') or 10,
                )
                check_prefs(p)
                db.add_prefs(c, url, p.lecture, p.format, p.grouping, p.size)
            except (ValueError, AttributeError, TypeError):
                continue
        for k, v in (b.get('settings') or {}).items():
            if k in SETTINGS and v in SETTINGS[k]:
                db.add_setting(c, k, v)
    return {'ok': True, 'progress': n}
