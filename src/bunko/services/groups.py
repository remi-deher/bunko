"""Groupes : une même série présente sur plusieurs sources (liaison, pas fusion).
Chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches ; le groupe ne fait que les relier."""

import json
from typing import Any

from bunko import db
from bunko.contracts import CHAPTER_STATE_RANK, ChapterState, EventType
from bunko.db import connect
from bunko.errors import ConflictError, InvalidInputError, NotFoundError
from bunko.events import bus
from bunko.naming import canon_chapter, clean_title, num
from bunko.services.library import canon, series_details_many, source_name

STATE_RANK = list(CHAPTER_STATE_RANK)


def create_group(raw_urls: list[str], title: str | None) -> dict[str, int]:
    """Relie 2 fiches ou plus, au plus une par source."""
    urls = [canon(u) for u in raw_urls]
    if len(set(urls)) != len(urls):
        raise InvalidInputError('Choisissez des fiches différentes.')
    with connect() as c:
        rows = [db.get_series(c, u) for u in urls]
        if not all(rows):
            raise NotFoundError('Une des séries n’est pas enregistrée.')
        names = [source_name(u) for u in urls]
        if len(set(names)) != len(names):
            raise ConflictError('Deux fiches viennent de la même source.')
        if any(r['group_id'] for r in rows):
            raise ConflictError('Une de ces fiches fait déjà partie d’un groupe.')
        gid = db.create_group(c, clean_title(title) or rows[0]['title'], urls[0])
        db.assign_group(c, gid, urls)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'group', 'group_id': gid})
    return {'id': gid}


def _require_group(c, gid: int) -> None:
    if not db.group_exists(c, gid):
        raise NotFoundError('Groupe introuvable.')


def add_member(gid: int, raw_url: str) -> dict[str, bool]:
    """Ajoute une fiche (d'une source encore absente du groupe) à un groupe existant."""
    u = canon(raw_url)
    with connect() as c:
        _require_group(c, gid)
        row = db.get_series(c, u)
        if not row:
            raise NotFoundError('Cette série n’est pas enregistrée.')
        if row['group_id']:
            raise ConflictError('Cette fiche fait déjà partie d’un groupe.')
        present = {source_name(url) for url in db.group_member_urls(c, gid)}
        if source_name(u) in present:
            raise ConflictError('Le groupe contient déjà une fiche de cette source.')
        db.set_series_group(c, u, gid)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'group', 'group_id': gid})
    return {'ok': True}


def remove_member(gid: int, raw_url: str) -> dict[str, bool]:
    """Retire une fiche d'un groupe de 3 fiches ou plus (à deux, on dissocie le groupe). Rien n'est supprimé."""
    u = canon(raw_url)
    with connect() as c:
        _require_group(c, gid)
        urls = db.group_member_urls(c, gid)
        if u not in urls:
            raise InvalidInputError('Cette fiche ne fait pas partie du groupe.')
        if len(urls) <= 2:
            raise ConflictError('Un groupe garde au moins deux fiches : dissociez-le plutôt.')
        db.set_series_group(c, u, None)
        db.replace_group_preferred(c, gid, u, next(x for x in urls if x != u))
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'group', 'group_id': gid})
    return {'ok': True}


def delete_group(gid: int) -> dict[str, bool]:
    """Dissocie les fiches : ni les fiches, ni les fichiers, ni les tâches ne sont touchés."""
    with connect() as c:
        _require_group(c, gid)
        db.clear_group(c, gid)
        db.delete_group(c, gid)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'group', 'group_id': gid})
    return {'ok': True}


def set_preferred(gid: int, raw_url: str) -> dict[str, bool]:
    u = canon(raw_url)
    with connect() as c:
        if not db.is_group_member(c, u, gid):
            raise InvalidInputError('Cette fiche ne fait pas partie du groupe.')
        db.set_group_preferred(c, gid, u)
    bus.publish(EventType.LIBRARY_UPDATED, {'reason': 'group', 'group_id': gid})
    return {'ok': True}


def _priority(g, urls: list[str], pref: str) -> list[str]:
    """Ordre dans lequel les sources sont essayées : la préférée, puis les replis dans l'ordre mémorisé, puis les autres."""
    try:
        saved = json.loads(g['priority'] or '[]')
    except ValueError:
        saved = []
    wanted = [pref, *[u for u in saved if isinstance(u, str)], *urls]
    return [u for u in dict.fromkeys(wanted) if u in urls]


def _canonical(m: dict[str, Any]) -> dict[str, Any]:
    """Copie d'une fiche dont les chapitres sont écrits au libellé canonique (« 12.0 » → « 12 »), pour que deux sources
    qui écrivent différemment le même numéro s'unifient. Les listes enregistrées avant cette règle sont ainsi tolérées."""
    return {
        **m,
        'chapters': sorted({canon_chapter(ch) for ch in m['chapters']}, key=num),
        'states': {canon_chapter(ch): st for ch, st in m['states'].items()},
        'urls': {canon_chapter(ch): u for ch, u in m['urls'].items()},
    }


def set_read_source(gid: int, raw_url: str | None) -> dict[str, bool]:
    """Source dont on lit les chapitres (téléchargés ou en aperçu) ; None : choix automatique."""
    u = canon(raw_url) if raw_url else None
    with connect() as c:
        _require_group(c, gid)
        if u is not None and not db.is_group_member(c, u, gid):
            raise InvalidInputError('Cette fiche ne fait pas partie du groupe.')
        db.set_group_read_from(c, gid, u)
    return {'ok': True}


def group_detail(gid: int) -> dict[str, Any]:
    """Fiche unifiée : même forme que series_detail (chapitres = union, états agrégés, livres de tous les membres)."""
    with connect() as c:
        g = db.get_group(c, gid)
        if not g:
            raise NotFoundError('Groupe introuvable.')
        urls = db.group_member_urls(c, gid, sort=True)
    members = [_canonical(m) for m in series_details_many(urls)]
    if not members:
        raise NotFoundError('Groupe vide.')
    pref = g['preferred'] if g['preferred'] in urls else members[0]['url']
    order = _priority(g, urls, pref)
    members.sort(key=lambda m: order.index(m['url']))  # ordre de priorité : préférée, puis replis
    chapters = sorted({ch for m in members for ch in m['chapters']}, key=num)
    states: dict[str, dict[str, Any]] = {}
    by_source: dict[str, dict[str, dict[str, str | None]]] = {}
    chapter_urls: dict[str, str] = {}
    for ch in chapters:
        per: dict[str, str] = {}
        owners = []
        for m in members:
            if ch not in m['chapters']:
                continue
            st = m['states'].get(ch) or {'state': ChapterState.NONE, 'formats': [], 'note': '', 'book': None}
            per[m['source']] = st['state']
            rank = STATE_RANK.index(st['state']) if st['state'] in STATE_RANK else len(STATE_RANK)
            owners.append((rank, len(owners), m, st))
            by_source.setdefault(ch, {})[m['source']] = {
                'url': m['url'],
                'chapter_url': m['urls'].get(ch),
                'state': st['state'],
                'book': st.get('book'),
            }
            if ch not in chapter_urls and m['urls'].get(ch):
                chapter_urls[ch] = m['urls'][ch]
        _, _, m, st = min(owners, key=lambda x: (x[0], x[1]))  # meilleur état ; à égalité, la source préférée
        states[ch] = {**st, 'owner_url': m['url'], 'source': m['source'], 'per_source': per}
    books = [{**b, 'url': m['url'], 'source': m['source']} for m in members for b in m['books']]
    first = members[0]
    return {
        'group': True,
        'id': gid,
        'title': clean_title(g['title']) or first['title'],
        'url': first['url'],
        'preferred': pref,
        'order': order,
        'read_from': g['read_from'] if g['read_from'] in urls else None,
        'source': ' + '.join(m['source'] for m in members),
        'cover': next((m['cover'] for m in members if m.get('cover')), None),
        'chapters': chapters,
        'urls': chapter_urls,
        'by_source': by_source,
        'states': states,
        'books': books,
        'book_count': len(books),
        'book_size': sum(b['size'] for b in books),
        'updated': max((m['updated'] or 0) for m in members),
        'members': [
            {
                'url': m['url'],
                'source': m['source'],
                'title': m['title'],
                'chapters': len(m['chapters']),
                'chapter_list': m['chapters'],
                'updated': m['updated'],
                'follow': bool(m.get('follow')),
                'auto_download': bool(m.get('auto_download')),
                'last_check': m.get('last_check'),
            }
            for m in members
        ],
    }
