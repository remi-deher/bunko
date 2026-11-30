"""Base SQLite : connexion, schéma et migrations légères."""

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
                        c.execute(
                            'INSERT OR IGNORE INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',
                            (entry['url'], slug, slug_title(slug), '[]', time.time()),
                        )
            except (ValueError, OSError):
                pass
