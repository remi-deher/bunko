"""Bibliothèque : séries, états des chapitres, livres présents sur le disque."""

import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from rayon import sources
from rayon.config import DATA, import_library_path
from rayon.db import connect
from rayon.download.selection import chapter_label
from rayon.errors import AppError
from rayon.naming import clean_title, legacy_slug_title, num, slug_title
from rayon.services.covers import cache_cover


def source_of(url):
    source = sources.for_url(url)
    if source is None:
        raise AppError(400, 'Source inconnue pour cette adresse.')
    return source


def source_name(url):
    source = sources.for_url(url)
    return source.name if source else (urlparse(url).hostname or '?')


def canon(url):
    """Adresse canonique d'une série ; 400 si elle n'est reconnue par aucune source."""
    try:
        return sources.series_url_and_slug(url)[0]
    except ValueError as e:
        raise AppError(400, str(e))


def book_dir(url):
    try:
        _, slug = sources.series_url_and_slug(url)
    except ValueError as e:
        raise AppError(400, str(e))
    return sources.for_slug(slug).books_dir(slug)


# --- Suivi : fichiers de suivi du script (lecture seule ici) -------------
def tracking(slug):
    """Entrées de suivi pour une série : (chapitres terminés, livres regroupés)."""
    done = {}
    books = {}
    for path in (DATA / 'suivi-scripts.json', import_library_path()):
        try:
            entry = json.loads(Path(path).read_text()).get(slug) or {}
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(entry, dict):
            continue
        for k, v in (entry.get('completed') or {}).items():
            if isinstance(v, dict):
                done.setdefault(k, v)
        for k, v in (entry.get('books') or {}).items():
            if isinstance(v, dict):
                books.setdefault(k, v)
    return done, books


def chapter_states(url, chapters):
    """État de chaque chapitre : telecharge | en-cours | en-attente | erreur | interrompu | incertain.
    Un fichier seul ne suffit pas : il faut une trace de suivi qui le confirme."""
    _, slug = sources.series_url_and_slug(url)
    directory = book_dir(url)
    done, books = tracking(slug)
    covered = {}
    states = {}
    for name, b in books.items():
        files = [directory / f'{name}.{f}' for f in b.get('formats', [])]
        ok = bool(files) and all(f.is_file() for f in files)
        for ch in b.get('chapters', []):
            covered[str(ch)] = (ok, b.get('formats', []), name)
    try:
        present = {p.stem for p in directory.iterdir() if p.is_file() and p.suffix.lower() in ('.cbz', '.pdf')}
    except OSError:
        present = set()
    with connect() as c:
        jobs = [dict(x) for x in c.execute('SELECT id,selection,status FROM jobs WHERE url=? ORDER BY id', (url,))]
    last = {}
    for j in jobs:
        for ch in j['selection'].split(','):
            last[ch] = j['status']
    for ch in chapters:
        label = chapter_label(num(ch))
        if ch in done:
            fmts = done[ch].get('formats', [])
            ok = all((directory / f'{label}.{f}').is_file() for f in fmts) and bool(fmts)
            info = {
                'state': 'telecharge' if ok else 'incertain',
                'formats': fmts,
                'note': '' if ok else 'Suivi présent mais fichier introuvable.',
                'book': label if label in present else None,
            }
        elif ch in covered:
            ok, fmts, stem = covered[ch]
            info = {
                'state': 'telecharge' if ok else 'incertain',
                'formats': fmts,
                'note': 'Inclus dans un livre regroupé.' if ok else 'Livre regroupé introuvable.',
                'book': stem if stem in present else None,
            }
        elif label in present:
            info = {'state': 'incertain', 'formats': [], 'note': 'Fichier présent mais non confirmé par le suivi.', 'book': label}
        else:
            info = {'state': 'aucun', 'formats': [], 'note': '', 'book': None}
        st = last.get(ch)
        if st in ('en attente', 'en cours'):
            info.update(state='en-attente' if st == 'en attente' else 'en-cours', note='Dans une tâche active.')
        elif info['state'] not in ('telecharge',) and st in ('erreur', 'interrompu', 'annulé'):
            info.update(
                state='erreur' if st == 'erreur' else 'interrompu',
                note='Dernière tâche en erreur.' if st == 'erreur' else 'Dernière tâche interrompue.',
            )
        states[ch] = info
    return states


def list_books(url):
    """Livres regroupés par nom de base (CBZ et PDF ensemble)."""
    directory = book_dir(url)
    _, slug = sources.series_url_and_slug(url)
    if not directory.is_dir():
        return []
    _, tracked = tracking(slug)
    groups = {}
    for p in sorted(directory.iterdir()):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.cbz', '.pdf'):
            st = p.stat()
            g = groups.setdefault(p.stem, {'name': p.stem, 'files': [], 'size': 0, 'modified': st.st_mtime})
            g['files'].append({'name': p.name, 'format': p.suffix[1:].lower(), 'size': st.st_size})
            g['size'] += st.st_size
            g['modified'] = max(g['modified'], st.st_mtime)
    out = []
    for stem, g in groups.items():
        m = re.fullmatch(r'chapitre-(\d+)(?:-(\d+))?', stem)
        if m:
            first = m.group(1).lstrip('0') or '0'
            g.update(kind='chapitre', chapters=[first if not m.group(2) else f'{first}.{m.group(2)}'])
        elif stem in tracked:
            g.update(kind='regroupement', chapters=tracked[stem].get('chapters', []))
        elif stem.startswith('livre-chapitres-'):
            g.update(kind='regroupement', chapters=[])
        else:
            g.update(kind='autre', chapters=[])
        out.append(g)
    return out


def series_row(row):
    d = dict(row)
    d['chapters'] = json.loads(d['chapters'])
    d['source'] = source_name(d['url'])
    try:
        d['urls'] = json.loads(d.pop('chapter_urls', '{}') or '{}')
    except ValueError:
        d['urls'] = {}
    cover = d.get('cover') or ''
    d['cover'] = ('/api/covers/' + cover[6:]) if cover.startswith('local:') else (cover or None)
    books = list_books(d['url'])
    d['book_count'] = len(books)
    d['book_size'] = sum(x['size'] for x in books)
    return d


def list_series():
    """Toutes les séries (sans les adresses de chapitres), avec le titre et la source préférée de leur groupe."""
    with connect() as c:
        rows = [series_row(x) for x in c.execute('SELECT * FROM series ORDER BY updated DESC')]
        groups = {g['id']: g for g in c.execute('SELECT * FROM series_groups')}
    for r in rows:
        r.pop('urls', None)
        g = groups.get(r.get('group_id'))
        if g:
            r['group_title'] = g['title']
            r['group_preferred'] = g['preferred']
    return rows


def series_detail(url):
    """Fiche d'une série déjà enregistrée, sans interroger la source."""
    u = canon(url)
    with connect() as c:
        row = c.execute('SELECT * FROM series WHERE url=?', (u,)).fetchone()
    if not row:
        raise AppError(404, 'Série non enregistrée.')
    d = series_row(row)
    d['states'] = chapter_states(u, d['chapters'])
    d['books'] = list_books(u)
    return d


def save_series(url, slug, title_in, data):
    """Enregistre une liste de chapitres, sans jamais remplacer une liste existante par une liste vide ou incomplète."""
    chapters = data.get('chapters') or []
    if not chapters:
        raise ValueError('La source a renvoyé une liste vide ; la liste précédente est conservée.')
    cover = cache_cover(url, data.get('cover'))
    with connect() as c:
        old = c.execute('SELECT title,chapters FROM series WHERE url=?', (url,)).fetchone()
        before = len(json.loads(old['chapters'])) if old else 0
        if before >= 10 and len(chapters) < 0.8 * before:
            raise ValueError(
                f'La nouvelle liste semble incomplète ({len(chapters)} chapitres au lieu de {before}) ; '
                'la liste précédente est conservée.'
            )
        # Un titre choisi (recherche, saisie) ou lu sur la page est conservé ; un titre jamais choisi, reconstruit à partir de
        # l'adresse par une ancienne version, est remplacé par le titre de la page (ou, à défaut, par un repli plus propre).
        auto = bool(old) and old['title'] in (legacy_slug_title(slug), slug_title(slug))
        if clean_title(title_in):
            title = clean_title(title_in)
        elif old and not auto:
            title = old['title']
        else:
            title = clean_title(data.get('title')) or (slug_title(slug) if auto or not old else old['title'])
        urls = data.get('urls') or None
        c.execute(
            'INSERT INTO series(url,slug,title,chapters,updated,cover,chapter_urls) VALUES(?,?,?,?,?,?,?) '
            'ON CONFLICT(url) DO UPDATE SET chapters=excluded.chapters,updated=excluded.updated,title=excluded.title,'
            'cover=COALESCE(excluded.cover,series.cover),'
            "chapter_urls=CASE WHEN ?='{}' THEN series.chapter_urls ELSE excluded.chapter_urls END",
            (url, slug, title, json.dumps(chapters), time.time(), cover, json.dumps(urls or {}), json.dumps(urls or {})),
        )
