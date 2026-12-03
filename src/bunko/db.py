"""Base SQLite : connexion, schéma, migrations légères et toutes les requêtes SQL de l'application.

Les fonctions d'accès prennent la connexion `c` en premier argument : l'appelant garde la maîtrise de la transaction
(`with connect() as c:`) et peut enchaîner plusieurs opérations de façon atomique. Elles ne contiennent aucune règle
métier : seulement du SQL, et renvoient des `Record` (lignes dont les colonnes JSON sont déjà décodées) ou des valeurs
simples. Le JSON n'est écrit et lu qu'ici : les services manipulent des listes et des dictionnaires.
"""

import json
import sqlite3
import time
from contextlib import contextmanager

from bunko.config import DB_PATH, library_root
from bunko.contracts.enums import ACTIVE_JOB_STATUSES, JobStatus

_TABLES = """CREATE TABLE IF NOT EXISTS series(url TEXT PRIMARY KEY,slug TEXT NOT NULL,title TEXT NOT NULL,chapters TEXT NOT NULL DEFAULT '[]',updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,url TEXT NOT NULL,selection TEXT NOT NULL,format TEXT NOT NULL,lecture TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER,status TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '',created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS series_groups(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL DEFAULT '',preferred TEXT,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reading(url TEXT PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,chapter TEXT,title TEXT,page INTEGER NOT NULL DEFAULT 0,updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS read_chapters(url TEXT NOT NULL,chapter TEXT NOT NULL,PRIMARY KEY(url,chapter));
CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY,count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS prefs(url TEXT PRIMARY KEY,lecture TEXT NOT NULL,format TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tracked_chapters(slug TEXT NOT NULL,chapter TEXT NOT NULL,formats TEXT NOT NULL DEFAULT '[]',PRIMARY KEY(slug,chapter));
CREATE TABLE IF NOT EXISTS tracked_books(slug TEXT NOT NULL,name TEXT NOT NULL,chapters TEXT NOT NULL DEFAULT '[]',formats TEXT NOT NULL DEFAULT '[]',PRIMARY KEY(slug,name));
CREATE TABLE IF NOT EXISTS refresh_failures(url TEXT PRIMARY KEY,count INTEGER NOT NULL,last REAL NOT NULL);
CREATE TABLE IF NOT EXISTS libraries(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,path TEXT NOT NULL UNIQUE,is_default INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reader_prefs(url TEXT PRIMARY KEY,meta TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS series_metadata(url TEXT PRIMARY KEY,meta TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS book_metadata(url TEXT NOT NULL,name TEXT NOT NULL,meta TEXT NOT NULL DEFAULT '{}',PRIMARY KEY(url,name));"""

_INDEXES = """CREATE INDEX IF NOT EXISTS idx_jobs_url_id ON jobs(url, id);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_series_library ON series(library_id);
CREATE INDEX IF NOT EXISTS idx_series_group ON series(group_id);
CREATE INDEX IF NOT EXISTS idx_series_follow_check ON series(follow, last_check);"""

SCHEMA_VERSION = 6

# Les tâches qui n'ont pas fini avant l'arrêt du serveur sont marquées interrompues (au démarrage de l'application seulement).
_RESET_JOBS = (
    f"UPDATE jobs SET status='{JobStatus.INTERRUPTED}',detail='Interrompu lors du redémarrage ; relancez la sélection.' "
    f"WHERE status IN ('{JobStatus.PENDING}','{JobStatus.RUNNING}')"
)

# Colonnes ajoutées après coup : (table, colonne, définition).
ADDED_COLUMNS = (
    ('series', 'cover', 'TEXT'),
    ('series', 'chapter_urls', "TEXT NOT NULL DEFAULT '{}'"),
    ('jobs', 'progress', "TEXT NOT NULL DEFAULT ''"),
    ('series', 'group_id', 'INTEGER'),
    ('jobs', 'batch', 'TEXT'),
    ('jobs', 'replace', 'INTEGER NOT NULL DEFAULT 0'),
    ('series', 'follow', 'INTEGER NOT NULL DEFAULT 0'),
    ('series', 'auto_download', 'INTEGER NOT NULL DEFAULT 0'),
    ('series', 'last_check', 'REAL'),
    ('series', 'last_new', 'REAL'),
    ('tracked_chapters', 'lecture', 'TEXT'),
    ('tracked_chapters', 'destination', 'TEXT'),
    ('tracked_books', 'lecture', 'TEXT'),
    ('tracked_books', 'destination', 'TEXT'),
    ('series', 'library_id', 'INTEGER'),
    ('series_groups', 'priority', "TEXT NOT NULL DEFAULT '[]'"),
    ('series_groups', 'read_from', 'TEXT'),
    ('libraries', 'layout', "TEXT NOT NULL DEFAULT 'bunko'"),
    ('series', 'folder', 'TEXT'),  # dossier d'une série rangée pour un lecteur externe (NULL : rangement de Bunko)
)

DEFAULT_LIBRARY_NAME = 'Bibliothèque'

# Colonnes stockées en JSON, quelle que soit la table → type Python attendu (valeur vide ou illisible : type vide).
JSON_COLUMNS: dict[str, type] = {
    'chapters': list,  # series, tracked_books
    'chapter_urls': dict,  # series : {chapitre: adresse}
    'progress': dict,  # jobs : progression structurée
    'priority': list,  # series_groups : ordre des sources
    'formats': list,  # tracked_chapters, tracked_books
    'meta': dict,  # series_metadata, book_metadata : champs ComicInfo ; reader_prefs : lecture
}


def _decode(value, kind: type):
    if not value:
        return kind()
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return kind()
    return data if isinstance(data, kind) else kind()


class Record(dict):
    """Ligne de la base : dict (colonne → valeur) dont les colonnes JSON sont décodées. `r[0]` lit la première colonne
    (agrégats `COUNT(*)`, `PRAGMA`), comme avec `sqlite3.Row`."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _record(cursor: sqlite3.Cursor, row: tuple) -> Record:
    out = Record()
    for (name, *_), value in zip(cursor.description, row, strict=True):
        kind = JSON_COLUMNS.get(name)
        out[name] = _decode(value, kind) if kind else value
    return out


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = _record
    conn.execute('PRAGMA synchronous=NORMAL')
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def ensure_schema(c):
    """Crée les tables/index manquants et ajoute les colonnes ajoutées après coup. Court-circuité par `user_version`."""
    version = c.execute('PRAGMA user_version').fetchone()[0]
    if version < SCHEMA_VERSION:
        c.executescript(_TABLES)
        for table, col, ddl in ADDED_COLUMNS:
            if col not in [r['name'] for r in c.execute(f'PRAGMA table_info({table})')]:
                c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}')
        c.executescript(_INDEXES)
        _seed_default_library(c, attach_unassigned=True)
        c.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
    else:
        _seed_default_library(c, attach_unassigned=False)


def _seed_default_library(c, attach_unassigned=True):
    """Garantit l'existence de la bibliothèque par défaut (dossier `library_root()`) et y rattache les séries qui n'en ont pas.
    Idempotent : sans effet une fois la bibliothèque créée, et sans danger si plusieurs processus l'appellent en même temps."""
    root = str(library_root())
    default = c.execute('SELECT path FROM libraries WHERE is_default=1').fetchone()
    if default is None:
        c.execute(
            'INSERT OR IGNORE INTO libraries(name,path,is_default,created) VALUES(?,?,1,?)',
            (DEFAULT_LIBRARY_NAME, root, time.time()),
        )
        attach_unassigned = True
    elif default['path'] != root:  # `MANGA_LIBRARY_DIR` fait foi pour la bibliothèque par défaut
        c.execute('UPDATE OR IGNORE libraries SET path=? WHERE is_default=1', (root,))
    if attach_unassigned:
        c.execute('UPDATE series SET library_id=(SELECT id FROM libraries WHERE is_default=1) WHERE library_id IS NULL')


def init():
    """Prépare la base au démarrage de l'application : schéma, colonnes manquantes, tâches inachevées marquées interrompues."""
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        ensure_schema(c)
        c.execute(_RESET_JOBS)


# --- Séries ---------------------------------------------------------------
def get_series(c, url):
    return c.execute('SELECT * FROM series WHERE url=?', (url,)).fetchone()


def get_series_with_library(c, url):
    return c.execute(
        'SELECT s.*, l.path AS lib_path, l.is_default AS lib_is_default '
        'FROM series s LEFT JOIN libraries l ON l.id=s.library_id WHERE s.url=?',
        (url,),
    ).fetchone()


def get_series_many_with_library(c, urls):
    if not urls:
        return {}
    rows = c.execute(
        f'SELECT s.*, l.path AS lib_path, l.is_default AS lib_is_default '
        f'FROM series s LEFT JOIN libraries l ON l.id=s.library_id WHERE s.url IN ({",".join("?" * len(urls))})',
        tuple(urls),
    ).fetchall()
    return {r['url']: r for r in rows}


def list_series(c):
    """Toutes les séries (avec leur bibliothèque jointe), la plus récemment actualisée d'abord."""
    return c.execute(
        'SELECT s.*, l.path AS lib_path, l.is_default AS lib_is_default '
        'FROM series s LEFT JOIN libraries l ON l.id=s.library_id ORDER BY s.updated DESC'
    ).fetchall()


def series_chapter_urls(c, url):
    """Table {chapitre: url} mémorisée pour une série, ou {}."""
    row = c.execute('SELECT chapter_urls FROM series WHERE url=?', (url,)).fetchone()
    return row['chapter_urls'] if row else {}


def delete_series_records(c, url, slug):
    """Supprime une série et toutes ses traces associées (hors tâches actives, déjà refusées en amont)."""
    c.execute('DELETE FROM reading WHERE url=?', (url,))
    c.execute('DELETE FROM read_chapters WHERE url=?', (url,))
    c.execute('DELETE FROM seen WHERE url=?', (url,))
    c.execute('DELETE FROM prefs WHERE url=?', (url,))
    c.execute('DELETE FROM jobs WHERE url=?', (url,))
    c.execute('DELETE FROM series WHERE url=?', (url,))
    c.execute('DELETE FROM series_metadata WHERE url=?', (url,))
    c.execute('DELETE FROM reader_prefs WHERE url=?', (url,))
    c.execute('DELETE FROM book_metadata WHERE url=?', (url,))
    if not c.execute('SELECT 1 FROM series WHERE slug=?', (slug,)).fetchone():
        c.execute('DELETE FROM tracked_chapters WHERE slug=?', (slug,))
        c.execute('DELETE FROM tracked_books WHERE slug=?', (slug,))


def is_cover_referenced(c, cover_value):
    return bool(c.execute('SELECT 1 FROM series WHERE cover=?', (cover_value,)).fetchone())


def count_series(c):
    return c.execute('SELECT COUNT(*) FROM series').fetchone()[0]


def series_titles(c):
    """{url: titre} de toutes les séries."""
    return {r['url']: r['title'] for r in c.execute('SELECT url,title FROM series')}


def add_series_stub(c, url, slug, title):
    """Série importée sans chapitres ; ne remplace jamais une série existante."""
    c.execute(
        'INSERT OR IGNORE INTO series(url,slug,title,chapters,updated,library_id) '
        'VALUES(?,?,?,?,?,(SELECT id FROM libraries WHERE is_default=1))',
        (url, slug, title, '[]', time.time()),
    )


def save_chapters(c, url, slug, title, chapters, cover, chapter_urls):
    """Crée ou met à jour une série. Une couverture absente (None) ne remplace pas l'existante ; une table d'adresses
    de chapitres vide ne remplace pas l'existante."""
    urls_json = json.dumps(chapter_urls or {})
    c.execute(
        'INSERT INTO series(url,slug,title,chapters,updated,cover,chapter_urls,library_id) '
        'VALUES(?,?,?,?,?,?,?,(SELECT id FROM libraries WHERE is_default=1)) '
        'ON CONFLICT(url) DO UPDATE SET chapters=excluded.chapters,updated=excluded.updated,title=excluded.title,'
        'cover=COALESCE(excluded.cover,series.cover),'
        "chapter_urls=CASE WHEN ?='{}' THEN series.chapter_urls ELSE excluded.chapter_urls END",
        (url, slug, title, json.dumps(chapters), time.time(), cover, urls_json, urls_json),
    )


# --- Métadonnées ComicInfo ----------------------------------------------------
def series_metadata(c, url):
    row = c.execute('SELECT meta FROM series_metadata WHERE url=?', (url,)).fetchone()
    return row['meta'] if row else {}


def books_metadata(c, url):
    """{nom du livre: champs retouchés}."""
    return {r['name']: r['meta'] for r in c.execute('SELECT name,meta FROM book_metadata WHERE url=?', (url,))}


def save_series_metadata(c, url, meta):
    if meta:
        c.execute('INSERT OR REPLACE INTO series_metadata(url,meta) VALUES(?,?)', (url, json.dumps(meta)))
    else:
        c.execute('DELETE FROM series_metadata WHERE url=?', (url,))


def save_book_metadata(c, url, name, meta):
    if meta:
        c.execute('INSERT OR REPLACE INTO book_metadata(url,name,meta) VALUES(?,?,?)', (url, name, json.dumps(meta)))
    else:
        c.execute('DELETE FROM book_metadata WHERE url=? AND name=?', (url, name))


# --- Bibliothèques ----------------------------------------------------------
def default_library(c):
    return c.execute('SELECT * FROM libraries WHERE is_default=1').fetchone()


def series_library(c, url):
    """Bibliothèque d'une série (la bibliothèque par défaut si la série n'est pas rattachée ou n'existe pas encore)."""
    row = c.execute('SELECT l.* FROM series s JOIN libraries l ON l.id=s.library_id WHERE s.url=?', (url,)).fetchone()
    return row or default_library(c)


def list_libraries(c):
    """Toutes les bibliothèques avec leur nombre de séries, la bibliothèque par défaut d'abord."""
    return c.execute(
        'SELECT l.*,(SELECT COUNT(*) FROM series s WHERE s.library_id=l.id) AS series_count '
        'FROM libraries l ORDER BY l.is_default DESC,l.name COLLATE NOCASE,l.id'
    ).fetchall()


def get_library(c, lid):
    return c.execute('SELECT * FROM libraries WHERE id=?', (lid,)).fetchone()


def create_library(c, name, path, layout):
    return c.execute(
        'INSERT INTO libraries(name,path,is_default,created,layout) VALUES(?,?,0,?,?)', (name, path, time.time(), layout)
    ).lastrowid


def update_library(c, lid, name, path, layout):
    c.execute('UPDATE libraries SET name=?,path=?,layout=? WHERE id=?', (name, path, layout, lid))


def library_folders(c, lid, url):
    """Dossiers de série déjà pris dans une bibliothèque par d'autres séries que `url`."""
    rows = c.execute('SELECT folder FROM series WHERE library_id=? AND url<>? AND folder IS NOT NULL', (lid, url))
    return [r['folder'] for r in rows]


def series_folder(c, url):
    row = c.execute('SELECT folder FROM series WHERE url=?', (url,)).fetchone()
    return row['folder'] if row else None


def set_series_folder(c, url, folder):
    c.execute('UPDATE series SET folder=? WHERE url=?', (folder, url))


def delete_library(c, lid):
    c.execute('DELETE FROM libraries WHERE id=? AND is_default=0', (lid,))


def count_series_in_library(c, lid):
    return c.execute('SELECT COUNT(*) FROM series WHERE library_id=?', (lid,)).fetchone()[0]


def set_series_library(c, url, lid):
    c.execute('UPDATE series SET library_id=? WHERE url=?', (lid, url))


# --- Suivi automatique ------------------------------------------------------
def set_follow(c, url, follow, auto_download=False):
    """Active ou coupe le suivi d'une série ; le téléchargement automatique n'a de sens que si elle est suivie."""
    c.execute('UPDATE series SET follow=?,auto_download=? WHERE url=?', (int(follow), int(follow and auto_download), url))


def list_followed(c):
    """Séries suivies, la moins récemment vérifiée d'abord (jamais vérifiée en premier)."""
    return c.execute('SELECT * FROM series WHERE follow=1 ORDER BY COALESCE(last_check,0),url').fetchall()


def mark_checked(c, url, ts=None):
    c.execute('UPDATE series SET last_check=? WHERE url=?', (ts or time.time(), url))


def reset_checks(c):
    """Rend toutes les séries suivies dues (vérification immédiate demandée)."""
    c.execute('UPDATE series SET last_check=NULL WHERE follow=1')


def mark_new_chapters(c, url, ts=None):
    c.execute('UPDATE series SET last_new=? WHERE url=?', (ts or time.time(), url))


# --- Groupes de séries ------------------------------------------------------
def group_exists(c, gid):
    return bool(c.execute('SELECT 1 FROM series_groups WHERE id=?', (gid,)).fetchone())


def get_group(c, gid):
    return c.execute('SELECT * FROM series_groups WHERE id=?', (gid,)).fetchone()


def list_groups(c):
    """{id: groupe} de tous les groupes."""
    return {g['id']: g for g in c.execute('SELECT * FROM series_groups')}


def create_group(c, title, preferred):
    return c.execute(
        'INSERT INTO series_groups(title,preferred,created) VALUES(?,?,?)', (title, preferred, time.time())
    ).lastrowid


def delete_group(c, gid):
    c.execute('DELETE FROM series_groups WHERE id=?', (gid,))


def set_group_preferred(c, gid, url):
    """Choisit la source préférée ; elle passe en tête de l'ordre de priorité, l'ancienne préférée devenant le premier repli."""
    row = c.execute('SELECT preferred,priority FROM series_groups WHERE id=?', (gid,)).fetchone()
    old = [row['preferred']] if row and row['preferred'] else []
    prior = [u for u in row['priority'] if isinstance(u, str)] if row else []
    order = [url] + [u for u in [*old, *prior] if u != url]
    c.execute('UPDATE series_groups SET preferred=?,priority=? WHERE id=?', (url, json.dumps(list(dict.fromkeys(order))), gid))


def set_group_read_from(c, gid, url):
    """Source choisie pour la lecture (None : automatique)."""
    c.execute('UPDATE series_groups SET read_from=? WHERE id=?', (url, gid))


def replace_group_preferred(c, gid, old_url, new_url):
    """Change la source préférée seulement si c'était `old_url`."""
    c.execute('UPDATE series_groups SET preferred=? WHERE id=? AND preferred=?', (new_url, gid, old_url))


def group_member_urls(c, gid, sort=False):
    """Adresses des fiches d'un groupe (dans l'ordre de la table, ou triées par adresse avec `sort`)."""
    sql = 'SELECT url FROM series WHERE group_id=?' + (' ORDER BY url' if sort else '')
    return [r['url'] for r in c.execute(sql, (gid,))]


def assign_group(c, gid, urls):
    """Rattache ces fiches au groupe."""
    c.execute(f'UPDATE series SET group_id=? WHERE url IN ({",".join("?" * len(urls))})', (gid, *urls))


def set_series_group(c, url, gid):
    """Rattache une fiche à un groupe (`gid` None : la détache)."""
    c.execute('UPDATE series SET group_id=? WHERE url=?', (gid, url))


def clear_group(c, gid):
    """Détache toutes les fiches d'un groupe."""
    c.execute('UPDATE series SET group_id=NULL WHERE group_id=?', (gid,))


def is_group_member(c, url, gid):
    return bool(c.execute('SELECT 1 FROM series WHERE url=? AND group_id=?', (url, gid)).fetchone())


# --- Tâches de téléchargement ------------------------------------------------
def insert_job(c, url, selection, fmt, lecture, grouping, size, batch=None, replace=False):
    return c.execute(
        'INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created,batch,replace) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (url, selection, fmt, lecture, grouping, size, JobStatus.PENDING, time.time(), batch, int(bool(replace))),
    ).lastrowid


def get_job(c, job):
    return c.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()


def job_status(c, job):
    return c.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()['status']


def list_jobs(c, limit=100):
    """Les tâches les plus récentes d'abord."""
    return c.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT ?', (limit,)).fetchall()


def job_history_series(c, offset, limit):
    """Séries ayant des tâches finies (ni en attente ni en cours), la plus récemment téléchargée d'abord : (lignes, total).
    Chaque ligne donne l'adresse, le nombre de tâches, d'erreurs, et la date et le statut de la dernière."""
    active = ','.join('?' * len(ACTIVE_JOB_STATUSES))
    rows = c.execute(
        f"""SELECT g.url, g.count, g.errors, j.created AS last, j.status AS last_status
            FROM (SELECT url, COUNT(*) AS count, SUM(status=?) AS errors, MAX(id) AS last_id
                  FROM jobs WHERE status NOT IN ({active}) GROUP BY url) g
            JOIN jobs j ON j.id = g.last_id
            ORDER BY g.last_id DESC LIMIT ? OFFSET ?""",
        (JobStatus.ERROR, *ACTIVE_JOB_STATUSES, limit, offset),
    ).fetchall()
    total = c.execute(f'SELECT COUNT(DISTINCT url) FROM jobs WHERE status NOT IN ({active})', ACTIVE_JOB_STATUSES).fetchone()[0]
    return rows, total


def job_history_of(c, url):
    """Tâches finies d'une série, la plus récente d'abord."""
    active = ','.join('?' * len(ACTIVE_JOB_STATUSES))
    return c.execute(
        f'SELECT * FROM jobs WHERE url=? AND status NOT IN ({active}) ORDER BY id DESC', (url, *ACTIVE_JOB_STATUSES)
    ).fetchall()


def series_jobs(c, url):
    """Tâches d'une série (id, sélection, statut), dans l'ordre de création."""
    return c.execute('SELECT id,selection,status FROM jobs WHERE url=? ORDER BY id', (url,)).fetchall()


def series_jobs_many(c, urls):
    """{url: [tâches]} de plusieurs séries en une seule requête, dans l'ordre de création."""
    out = {u: [] for u in urls}
    if not urls:
        return out
    for r in c.execute(
        f'SELECT url,id,selection,status FROM jobs WHERE url IN ({",".join("?" * len(urls))}) ORDER BY id',
        tuple(urls),
    ):
        out[r['url']].append(r)
    return out


def has_active_jobs(c, url):
    return bool(
        c.execute(
            f'SELECT 1 FROM jobs WHERE url=? AND status IN ({",".join("?" * len(ACTIVE_JOB_STATUSES))}) LIMIT 1',
            (url, *ACTIVE_JOB_STATUSES),
        ).fetchone()
    )


def start_job(c, job):
    c.execute('UPDATE jobs SET status=? WHERE id=?', (JobStatus.RUNNING, job))


def set_job_status(c, job, status):
    c.execute('UPDATE jobs SET status=? WHERE id=?', (status, job))


def set_job_log(c, job, detail, progress):
    c.execute('UPDATE jobs SET detail=?,progress=? WHERE id=?', (detail, json.dumps(progress), job))


def fail_job(c, job, detail):
    c.execute('UPDATE jobs SET status=?,detail=? WHERE id=?', (JobStatus.ERROR, detail, job))


def cancel_job(c, job):
    """Annule une tâche en attente ou en cours ; renvoie False si elle n'était pas active."""
    cur = c.execute(
        f'UPDATE jobs SET status=? WHERE id=? AND status IN ({",".join("?" * len(ACTIVE_JOB_STATUSES))})',
        (JobStatus.CANCELLED, job, *ACTIVE_JOB_STATUSES),
    )
    return bool(cur.rowcount)


# --- État de l'interface : lecture, chapitres lus, nouveautés, préréglages, réglages ----
def list_reading(c):
    return c.execute('SELECT * FROM reading').fetchall()


def has_reading(c, url):
    return bool(c.execute('SELECT 1 FROM reading WHERE url=?', (url,)).fetchone())


def save_reading(c, url, kind, name, chapter, title, page, updated):
    c.execute(
        'INSERT INTO reading(url,kind,name,chapter,title,page,updated) VALUES(?,?,?,?,?,?,?) '
        'ON CONFLICT(url) DO UPDATE SET kind=excluded.kind,name=excluded.name,chapter=excluded.chapter,'
        'title=excluded.title,page=excluded.page,updated=excluded.updated',
        (url, kind, name, chapter, title, page, updated),
    )


def list_read_chapters(c):
    return c.execute('SELECT url,chapter FROM read_chapters').fetchall()


def mark_read(c, url, chapter):
    c.execute('INSERT OR IGNORE INTO read_chapters(url,chapter) VALUES(?,?)', (url, chapter))


def list_seen(c):
    return c.execute('SELECT url,count FROM seen').fetchall()


def save_seen(c, items):
    """items : [(url, nombre)] ; remplace les valeurs existantes."""
    c.executemany('INSERT INTO seen(url,count) VALUES(?,?) ON CONFLICT(url) DO UPDATE SET count=excluded.count', list(items))


def add_seen(c, url, count):
    """Ne remplace jamais une valeur existante."""
    c.execute('INSERT OR IGNORE INTO seen(url,count) VALUES(?,?)', (url, count))


def list_prefs(c):
    return c.execute('SELECT * FROM prefs').fetchall()


def get_prefs(c, url):
    """Réglages de la série, sinon les derniers réglages choisis (`*`), sinon None."""
    return (
        c.execute('SELECT * FROM prefs WHERE url=?', (url,)).fetchone()
        or c.execute("SELECT * FROM prefs WHERE url='*'").fetchone()
    )


def save_prefs(c, url, lecture, fmt, grouping, size):
    c.execute(
        'INSERT INTO prefs(url,lecture,format,grouping,size) VALUES(?,?,?,?,?) '
        'ON CONFLICT(url) DO UPDATE SET lecture=excluded.lecture,format=excluded.format,'
        'grouping=excluded.grouping,size=excluded.size',
        (url, lecture, fmt, grouping, size),
    )


def add_prefs(c, url, lecture, fmt, grouping, size):
    """Ne remplace jamais des réglages existants."""
    c.execute(
        'INSERT OR IGNORE INTO prefs(url,lecture,format,grouping,size) VALUES(?,?,?,?,?)',
        (url, lecture, fmt, grouping, size),
    )


def list_reader_prefs(c):
    return c.execute('SELECT url,meta FROM reader_prefs').fetchall()


def save_reader_prefs(c, url, meta):
    if meta:
        c.execute('INSERT OR REPLACE INTO reader_prefs(url,meta) VALUES(?,?)', (url, json.dumps(meta)))
    else:
        c.execute('DELETE FROM reader_prefs WHERE url=?', (url,))


def list_settings(c):
    return c.execute('SELECT key,value FROM settings').fetchall()


def save_setting(c, key, value):
    c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, value))


def add_setting(c, key, value):
    """Ne remplace jamais un réglage existant."""
    c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)', (key, value))


# --- Suivi des chapitres et livres téléchargés ------------------------------
def import_tracking_blob(c, data, replace=True):
    """Importe un dictionnaire de suivi (`{slug: {completed, books}}`, ancien format des scripts) dans SQLite."""
    ch_sql = (
        'INSERT INTO tracked_chapters(slug,chapter,formats,lecture,destination) VALUES(?,?,?,?,?) '
        'ON CONFLICT(slug,chapter) DO UPDATE SET formats=excluded.formats,lecture=excluded.lecture,destination=excluded.destination'
        if replace
        else 'INSERT OR IGNORE INTO tracked_chapters(slug,chapter,formats,lecture,destination) VALUES(?,?,?,?,?)'
    )
    bk_sql = (
        'INSERT INTO tracked_books(slug,name,chapters,formats,lecture,destination) VALUES(?,?,?,?,?,?) '
        'ON CONFLICT(slug,name) DO UPDATE SET chapters=excluded.chapters,formats=excluded.formats,'
        'lecture=excluded.lecture,destination=excluded.destination'
        if replace
        else 'INSERT OR IGNORE INTO tracked_books(slug,name,chapters,formats,lecture,destination) VALUES(?,?,?,?,?,?)'
    )
    for slug, entry in data.items():
        if not isinstance(entry, dict):
            continue
        for ch, info in (entry.get('completed') or {}).items():
            if isinstance(info, dict):
                c.execute(
                    ch_sql,
                    (slug, str(ch), json.dumps(info.get('formats') or []), info.get('lecture'), info.get('destination')),
                )
        for name, info in (entry.get('books') or {}).items():
            if isinstance(info, dict):
                c.execute(
                    bk_sql,
                    (
                        slug,
                        str(name),
                        json.dumps(info.get('chapters') or []),
                        json.dumps(info.get('formats') or []),
                        info.get('lecture'),
                        info.get('destination'),
                    ),
                )


def _known(info):
    return {k: v for k, v in info.items() if v is not None}


def load_tracking_entry(c, slug):
    """Suivi d'une série : ({chapitre: {formats, lecture, destination}}, {livre: {chapters, formats, lecture, destination}})."""
    completed = {
        r['chapter']: _known({'formats': r['formats'], 'lecture': r['lecture'], 'destination': r['destination']})
        for r in c.execute('SELECT chapter,formats,lecture,destination FROM tracked_chapters WHERE slug=?', (slug,))
    }
    books = {
        r['name']: _known(
            {
                'chapters': r['chapters'],
                'formats': r['formats'],
                'lecture': r['lecture'],
                'destination': r['destination'],
            }
        )
        for r in c.execute('SELECT name,chapters,formats,lecture,destination FROM tracked_books WHERE slug=?', (slug,))
    }
    return completed, books


def save_tracking_entry(c, slug, completed, books, removed_books=()):
    """Enregistre le suivi d'une série. N'efface que les livres explicitement retirés : une tâche parallèle n'est jamais écrasée."""
    import_tracking_blob(c, {slug: {'completed': completed, 'books': books}}, replace=True)
    for name in removed_books:
        c.execute('DELETE FROM tracked_books WHERE slug=? AND name=?', (slug, name))


def count_tracked_chapters(c):
    return c.execute('SELECT COUNT(*) FROM tracked_chapters').fetchone()[0]


def list_tracked_chapters(c, slug=None):
    if slug is None:
        return c.execute('SELECT slug,chapter,formats FROM tracked_chapters').fetchall()
    return c.execute('SELECT slug,chapter,formats FROM tracked_chapters WHERE slug=?', (slug,)).fetchall()


def list_tracked_books(c, slug=None):
    if slug is None:
        return c.execute('SELECT slug,name,chapters,formats FROM tracked_books').fetchall()
    return c.execute('SELECT slug,name,chapters,formats FROM tracked_books WHERE slug=?', (slug,)).fetchall()


# --- Échecs d'actualisation (délai d'attente conservé après un redémarrage) -----------------------------------------
def list_refresh_failures(c):
    return c.execute('SELECT url,count,last FROM refresh_failures').fetchall()


def get_refresh_failure(c, url):
    return c.execute('SELECT count,last FROM refresh_failures WHERE url=?', (url,)).fetchone()


def set_refresh_failure(c, url, count, last):
    c.execute(
        'INSERT INTO refresh_failures(url,count,last) VALUES(?,?,?) ON CONFLICT(url) DO UPDATE SET count=excluded.count,last=excluded.last',
        (url, count, last),
    )


def delete_refresh_failure(c, url):
    c.execute('DELETE FROM refresh_failures WHERE url=?', (url,))


def clear_refresh_failures(c):
    c.execute('DELETE FROM refresh_failures')
