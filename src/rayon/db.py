"""Base SQLite : connexion, schéma, migrations légères et toutes les requêtes SQL de l'application.

Les fonctions d'accès prennent la connexion `c` en premier argument : l'appelant garde la maîtrise de la transaction
(`with connect() as c:`) et peut enchaîner plusieurs opérations de façon atomique. Elles ne contiennent aucune règle
métier : seulement du SQL, et renvoient des `sqlite3.Row` ou des valeurs simples.
"""

import json
import sqlite3
import time

from rayon.config import DB_PATH, import_library_path
from rayon.naming import slug_title

SCHEMA = """CREATE TABLE IF NOT EXISTS series(url TEXT PRIMARY KEY,slug TEXT NOT NULL,title TEXT NOT NULL,chapters TEXT NOT NULL DEFAULT '[]',updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,url TEXT NOT NULL,selection TEXT NOT NULL,format TEXT NOT NULL,lecture TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER,status TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '',created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS series_groups(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL DEFAULT '',preferred TEXT,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reading(url TEXT PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,chapter TEXT,title TEXT,page INTEGER NOT NULL DEFAULT 0,updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS read_chapters(url TEXT NOT NULL,chapter TEXT NOT NULL,PRIMARY KEY(url,chapter));
CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY,count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS prefs(url TEXT PRIMARY KEY,lecture TEXT NOT NULL,format TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
UPDATE jobs SET status='interrompu',detail='Interrompu lors du redémarrage ; relancez la sélection.' WHERE status IN ('en attente','en cours');"""

# Colonnes ajoutées après coup : (table, colonne, définition).
ADDED_COLUMNS = (
    ('series', 'cover', 'TEXT'),
    ('series', 'chapter_urls', "TEXT NOT NULL DEFAULT '{}'"),
    ('jobs', 'progress', "TEXT NOT NULL DEFAULT ''"),
    ('series', 'group_id', 'INTEGER'),
    ('jobs', 'batch', 'TEXT'),
)


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    """Crée le schéma, ajoute les colonnes manquantes et importe l'ancien suivi (sans rien écraser)."""
    with connect() as c:
        c.executescript(SCHEMA)
        for table, col, ddl in ADDED_COLUMNS:
            if col not in [r['name'] for r in c.execute(f'PRAGMA table_info({table})')]:
                c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}')
        path = import_library_path()
        if path.exists():
            try:
                for slug, entry in json.loads(path.read_text()).items():
                    if isinstance(entry, dict) and entry.get('url'):
                        add_series_stub(c, entry['url'], slug, slug_title(slug))
            except (ValueError, OSError):
                pass


# --- Séries ---------------------------------------------------------------
def get_series(c, url):
    return c.execute('SELECT * FROM series WHERE url=?', (url,)).fetchone()


def list_series(c):
    """Toutes les séries, la plus récemment actualisée d'abord."""
    return c.execute('SELECT * FROM series ORDER BY updated DESC').fetchall()


def series_titles(c):
    """{url: titre} de toutes les séries."""
    return {r['url']: r['title'] for r in c.execute('SELECT url,title FROM series')}


def add_series_stub(c, url, slug, title):
    """Série importée sans chapitres ; ne remplace jamais une série existante."""
    c.execute(
        'INSERT OR IGNORE INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',
        (url, slug, title, '[]', time.time()),
    )


def save_chapters(c, url, slug, title, chapters, cover, chapter_urls):
    """Crée ou met à jour une série. Une couverture absente (None) ne remplace pas l'existante ; une table d'adresses
    de chapitres vide ne remplace pas l'existante."""
    urls_json = json.dumps(chapter_urls or {})
    c.execute(
        'INSERT INTO series(url,slug,title,chapters,updated,cover,chapter_urls) VALUES(?,?,?,?,?,?,?) '
        'ON CONFLICT(url) DO UPDATE SET chapters=excluded.chapters,updated=excluded.updated,title=excluded.title,'
        'cover=COALESCE(excluded.cover,series.cover),'
        "chapter_urls=CASE WHEN ?='{}' THEN series.chapter_urls ELSE excluded.chapter_urls END",
        (url, slug, title, json.dumps(chapters), time.time(), cover, urls_json, urls_json),
    )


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
    c.execute('UPDATE series_groups SET preferred=? WHERE id=?', (url, gid))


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
def insert_job(c, url, selection, fmt, lecture, grouping, size, batch=None):
    return c.execute(
        'INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created,batch) VALUES(?,?,?,?,?,?,?,?,?)',
        (url, selection, fmt, lecture, grouping, size, 'en attente', time.time(), batch),
    ).lastrowid


def get_job(c, job):
    return c.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()


def job_status(c, job):
    return c.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()['status']


def list_jobs(c, limit=100):
    """Les tâches les plus récentes d'abord."""
    return c.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT ?', (limit,)).fetchall()


def series_jobs(c, url):
    """Tâches d'une série (id, sélection, statut), dans l'ordre de création."""
    return c.execute('SELECT id,selection,status FROM jobs WHERE url=? ORDER BY id', (url,)).fetchall()


def start_job(c, job):
    c.execute("UPDATE jobs SET status='en cours' WHERE id=?", (job,))


def set_job_status(c, job, status):
    c.execute('UPDATE jobs SET status=? WHERE id=?', (status, job))


def set_job_log(c, job, detail, progress):
    c.execute('UPDATE jobs SET detail=?,progress=? WHERE id=?', (detail, json.dumps(progress), job))


def fail_job(c, job, detail):
    c.execute("UPDATE jobs SET status='erreur',detail=? WHERE id=?", (detail, job))


def cancel_job(c, job):
    """Annule une tâche en attente ou en cours ; renvoie False si elle n'était pas active."""
    cur = c.execute("UPDATE jobs SET status='annulé' WHERE id=? AND status IN ('en attente','en cours')", (job,))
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


def list_settings(c):
    return c.execute('SELECT key,value FROM settings').fetchall()


def save_setting(c, key, value):
    c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, value))


def add_setting(c, key, value):
    """Ne remplace jamais un réglage existant."""
    c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)', (key, value))
