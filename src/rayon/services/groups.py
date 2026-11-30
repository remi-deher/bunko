"""Groupes : une même série présente sur plusieurs sources (liaison, pas fusion).
Chaque fiche garde son URL, ses chapitres, ses fichiers et ses tâches ; le groupe ne fait que les relier."""

import time

from rayon.db import connect
from rayon.errors import AppError
from rayon.naming import clean_title, num
from rayon.services.library import canon, series_detail, source_name

STATE_RANK = ['telecharge', 'en-cours', 'en-attente', 'incertain', 'erreur', 'interrompu', 'aucun']


def create_group(raw_urls, title):
    """Relie 2 fiches ou plus, au plus une par source."""
    urls = [canon(u) for u in raw_urls]
    if len(set(urls)) != len(urls):
        raise AppError(400, 'Choisissez des fiches différentes.')
    with connect() as c:
        rows = [c.execute('SELECT url,title,group_id FROM series WHERE url=?', (u,)).fetchone() for u in urls]
        if not all(rows):
            raise AppError(404, 'Une des séries n’est pas enregistrée.')
        names = [source_name(u) for u in urls]
        if len(set(names)) != len(names):
            raise AppError(409, 'Deux fiches viennent de la même source.')
        if any(r['group_id'] for r in rows):
            raise AppError(409, 'Une de ces fiches fait déjà partie d’un groupe.')
        gid = c.execute(
            'INSERT INTO series_groups(title,preferred,created) VALUES(?,?,?)',
            (clean_title(title) or rows[0]['title'], urls[0], time.time()),
        ).lastrowid
        c.execute(f'UPDATE series SET group_id=? WHERE url IN ({",".join("?" * len(urls))})', (gid, *urls))
    return {'id': gid}


def _require_group(c, gid):
    if not c.execute('SELECT 1 FROM series_groups WHERE id=?', (gid,)).fetchone():
        raise AppError(404, 'Groupe introuvable.')


def add_member(gid, raw_url):
    """Ajoute une fiche (d'une source encore absente du groupe) à un groupe existant."""
    u = canon(raw_url)
    with connect() as c:
        _require_group(c, gid)
        row = c.execute('SELECT group_id FROM series WHERE url=?', (u,)).fetchone()
        if not row:
            raise AppError(404, 'Cette série n’est pas enregistrée.')
        if row['group_id']:
            raise AppError(409, 'Cette fiche fait déjà partie d’un groupe.')
        present = {source_name(r['url']) for r in c.execute('SELECT url FROM series WHERE group_id=?', (gid,))}
        if source_name(u) in present:
            raise AppError(409, 'Le groupe contient déjà une fiche de cette source.')
        c.execute('UPDATE series SET group_id=? WHERE url=?', (gid, u))
    return {'ok': True}


def remove_member(gid, raw_url):
    """Retire une fiche d'un groupe de 3 fiches ou plus (à deux, on dissocie le groupe). Rien n'est supprimé."""
    u = canon(raw_url)
    with connect() as c:
        _require_group(c, gid)
        urls = [r['url'] for r in c.execute('SELECT url FROM series WHERE group_id=?', (gid,))]
        if u not in urls:
            raise AppError(400, 'Cette fiche ne fait pas partie du groupe.')
        if len(urls) <= 2:
            raise AppError(409, 'Un groupe garde au moins deux fiches : dissociez-le plutôt.')
        c.execute('UPDATE series SET group_id=NULL WHERE url=?', (u,))
        c.execute('UPDATE series_groups SET preferred=? WHERE id=? AND preferred=?', (next(x for x in urls if x != u), gid, u))
    return {'ok': True}


def delete_group(gid):
    """Dissocie les fiches : ni les fiches, ni les fichiers, ni les tâches ne sont touchés."""
    with connect() as c:
        _require_group(c, gid)
        c.execute('UPDATE series SET group_id=NULL WHERE group_id=?', (gid,))
        c.execute('DELETE FROM series_groups WHERE id=?', (gid,))
    return {'ok': True}


def set_preferred(gid, raw_url):
    u = canon(raw_url)
    with connect() as c:
        if not c.execute('SELECT 1 FROM series WHERE url=? AND group_id=?', (u, gid)).fetchone():
            raise AppError(400, 'Cette fiche ne fait pas partie du groupe.')
        c.execute('UPDATE series_groups SET preferred=? WHERE id=?', (u, gid))
    return {'ok': True}


def group_detail(gid):
    """Fiche unifiée : même forme que series_detail (chapitres = union, états agrégés, livres de tous les membres)."""
    with connect() as c:
        g = c.execute('SELECT * FROM series_groups WHERE id=?', (gid,)).fetchone()
        if not g:
            raise AppError(404, 'Groupe introuvable.')
        urls = [r['url'] for r in c.execute('SELECT url FROM series WHERE group_id=? ORDER BY url', (gid,))]
    members = [series_detail(u) for u in urls]
    if not members:
        raise AppError(404, 'Groupe vide.')
    pref = g['preferred'] if g['preferred'] in urls else members[0]['url']
    members.sort(key=lambda m: m['url'] != pref)  # source préférée en premier
    chapters = sorted({ch for m in members for ch in m['chapters']}, key=num)
    states = {}
    by_source = {}
    chapter_urls = {}
    for ch in chapters:
        per = {}
        owners = []
        for m in members:
            if ch not in m['chapters']:
                continue
            st = m['states'].get(ch) or {'state': 'aucun', 'formats': [], 'note': '', 'book': None}
            per[m['source']] = st['state']
            rank = STATE_RANK.index(st['state']) if st['state'] in STATE_RANK else len(STATE_RANK)
            owners.append((rank, len(owners), m, st))
            by_source.setdefault(ch, {})[m['source']] = {'url': m['url'], 'chapter_url': m['urls'].get(ch)}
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
            }
            for m in members
        ],
    }
