"""Couche d'accès SQLite : règles « ne jamais écraser », ordre des membres, annulation."""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

# Pas d'effet de bord sur les autres tests : dossier de données par défaut jetable, et base propre à cette classe.
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from bunko import db

A, B, C = 'https://a.example/s/1', 'https://b.example/s/2', 'https://c.example/s/3'
FA, FB = 'https://f.example/s/a', 'https://f.example/s/b'  # tests du suivi : séparés des séries des tests de groupes


class Db(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.saved = db.DB_PATH
        db.DB_PATH = Path(cls.tmp.name) / 'test.sqlite3'
        db.init()

    @classmethod
    def tearDownClass(cls):
        db.DB_PATH = cls.saved
        cls.tmp.cleanup()

    def test_save_chapters_keeps_cover_and_urls_when_absent(self):
        with db.connect() as c:
            db.save_chapters(c, A, 'a', 'Titre', ['1', '2'], 'local:x.jpg', {'1': 'u1'})
            db.save_chapters(c, A, 'a', 'Titre 2', ['1', '2', '3'], None, None)
            row = db.get_series(c, A)
        self.assertEqual((row['title'], row['cover'], row['chapter_urls']), ('Titre 2', 'local:x.jpg', {'1': 'u1'}))
        self.assertEqual(row['chapters'], ['1', '2', '3'])

    def test_stub_never_replaces_existing_series(self):
        with db.connect() as c:
            db.save_chapters(c, B, 'b', 'Vrai titre', ['1'], None, None)
            db.add_series_stub(c, B, 'b', 'Autre')
            db.add_series_stub(c, 'https://new.example/s', 'n', 'Nouveau')
            self.assertEqual(db.get_series(c, B)['title'], 'Vrai titre')
            self.assertEqual(db.get_series(c, 'https://new.example/s')['chapters'], [])

    def test_group_members_order_and_preferred(self):
        with db.connect() as c:
            for u, s in ((C, 'c'), (A, 'a')):
                db.save_chapters(c, u, s, s, ['1'], None, None)
            gid = db.create_group(c, 'G', C)
            db.assign_group(c, gid, [C, A])
            self.assertEqual(db.group_member_urls(c, gid), [C, A])  # ordre de la table
            self.assertEqual(db.group_member_urls(c, gid, sort=True), [A, C])  # triées
            db.replace_group_preferred(c, gid, A, A)  # inchangé : la préférée est C
            self.assertEqual(db.get_group(c, gid)['preferred'], C)
            db.replace_group_preferred(c, gid, C, A)
            self.assertEqual(db.get_group(c, gid)['preferred'], A)
            self.assertTrue(db.is_group_member(c, A, gid))
            db.set_series_group(c, A, None)
            self.assertFalse(db.is_group_member(c, A, gid))
            db.clear_group(c, gid)
            db.delete_group(c, gid)
            self.assertFalse(db.group_exists(c, gid))

    def test_jobs_lifecycle(self):
        with db.connect() as c:
            job = db.insert_job(c, A, '1,2', 'cbz', 'manga', 'chapitre', None)
            batch = db.insert_job(c, A, '3', 'pdf', 'webtoon', 'lots', 5, batch='ab12')
            self.assertEqual(db.job_status(c, job), 'en attente')
            self.assertEqual(db.get_job(c, batch)['batch'], 'ab12')
            db.start_job(c, job)
            db.set_job_log(c, job, 'ligne', {'chapter': '1'})
            self.assertEqual(db.get_job(c, job)['progress'], {'chapter': '1'})
            self.assertTrue(db.cancel_job(c, job))
            self.assertFalse(db.cancel_job(c, job))  # déjà annulée : plus active
            db.fail_job(c, batch, 'boum')
            self.assertEqual((db.job_status(c, batch), db.get_job(c, batch)['detail']), ('erreur', 'boum'))
            ids = [r['id'] for r in db.list_jobs(c)]
            self.assertEqual(ids, sorted(ids, reverse=True))
            self.assertEqual([r['id'] for r in db.series_jobs(c, A)], sorted(ids))

    def test_add_variants_do_not_overwrite(self):
        with db.connect() as c:
            db.save_setting(c, 'theme', 'dark')
            db.add_setting(c, 'theme', 'light')
            db.save_seen(c, [('u', 5)])
            db.add_seen(c, 'u', 9)
            db.save_prefs(c, 'u', 'manga', 'pdf', 'ensemble', 3)
            db.add_prefs(c, 'u', 'webtoon', 'cbz', 'chapitre', 10)
            self.assertEqual({r['key']: r['value'] for r in db.list_settings(c)}['theme'], 'dark')
            self.assertEqual({r['url']: r['count'] for r in db.list_seen(c)}['u'], 5)
            self.assertEqual({r['url']: r['lecture'] for r in db.list_prefs(c)}['u'], 'manga')
            db.save_reading(c, 'u', 'book', 'n', '1', 't', 2, 1.0)
            db.mark_read(c, 'u', '1')
            db.mark_read(c, 'u', '1')
            self.assertTrue(db.has_reading(c, 'u'))
            self.assertEqual(len([r for r in db.list_read_chapters(c) if r['url'] == 'u']), 1)

    def test_follow_columns_and_ordering(self):
        with db.connect() as c:
            db.save_chapters(c, FA, 'fa', 'FA', ['1'], None, None)
            db.save_chapters(c, FB, 'b', 'B', ['1'], None, None)
            row = db.get_series(c, FA)
            self.assertEqual((row['follow'], row['auto_download'], row['last_check'], row['last_new']), (0, 0, None, None))
            self.assertEqual(db.list_followed(c), [])
            db.set_follow(c, FA, True, auto_download=True)
            db.set_follow(c, FB, True)
            db.mark_checked(c, FB, 100.0)
            self.assertEqual([r['url'] for r in db.list_followed(c)], [FA, FB])  # jamais vérifiée d'abord
            self.assertEqual(db.get_series(c, FA)['auto_download'], 1)
            db.set_follow(c, FA, False, auto_download=True)  # couper le suivi coupe aussi le téléchargement auto
            self.assertEqual((db.get_series(c, FA)['follow'], db.get_series(c, FA)['auto_download']), (0, 0))
            db.mark_new_chapters(c, FB, 200.0)
            self.assertEqual(db.get_series(c, FB)['last_new'], 200.0)

    def test_follow_columns_added_to_existing_database(self):
        old = db.DB_PATH
        db.DB_PATH = Path(self.tmp.name) / 'legacy.sqlite3'
        try:
            conn = sqlite3.connect(db.DB_PATH)
            conn.execute(
                'CREATE TABLE series(url TEXT PRIMARY KEY,slug TEXT NOT NULL,title TEXT NOT NULL,'
                "chapters TEXT NOT NULL DEFAULT '[]',updated REAL NOT NULL)"
            )
            conn.execute("INSERT INTO series(url,slug,title,updated) VALUES('u','s','T',1)")
            conn.commit()
            conn.close()
            db.init()
            with db.connect() as c:
                row = db.get_series(c, 'u')
                self.assertEqual((row['title'], row['follow'], row['auto_download']), ('T', 0, 0))
        finally:
            db.DB_PATH = old

    def test_wal_mode_and_connection_closed(self):
        with db.connect() as c:
            mode = c.execute('PRAGMA journal_mode').fetchone()[0]
        self.assertEqual(mode.lower(), 'wal')
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute('SELECT 1')

    def test_tracking_tables_import_and_replace_rules(self):
        blob1 = {
            's1': {
                'completed': {'1': {'formats': ['cbz']}},
                'books': {'livre-chapitres-1-2': {'chapters': ['1', '2'], 'formats': ['cbz']}},
            }
        }
        blob2 = {
            's1': {
                'completed': {'1': {'formats': ['pdf']}, '2': {'formats': ['cbz']}},
                'books': {'livre-chapitres-1-2': {'chapters': ['1', '2'], 'formats': ['cbz', 'pdf']}},
            }
        }
        with db.connect() as c:
            db.import_tracking_blob(c, blob1, replace=True)
            db.import_tracking_blob(c, blob2, replace=False)  # ne remplace pas chapitre 1 ni le livre existant
            chs = {r['chapter']: r['formats'] for r in db.list_tracked_chapters(c, 's1')}
            bks = {r['name']: r['formats'] for r in db.list_tracked_books(c, 's1')}
            self.assertEqual(chs, {'1': ['cbz'], '2': ['cbz']})
            self.assertEqual(bks['livre-chapitres-1-2'], ['cbz'])
            db.import_tracking_blob(c, blob2, replace=True)  # remplace
            chs = {r['chapter']: r['formats'] for r in db.list_tracked_chapters(c, 's1')}
            self.assertEqual(chs['1'], ['pdf'])

    def test_tracking_entry_roundtrip_keeps_lecture_and_removes_only_named_books(self):
        completed = {'1': {'formats': ['cbz'], 'lecture': 'manga', 'destination': '/livres'}}
        books = {'a': {'chapters': ['1', '2'], 'formats': ['cbz']}, 'b': {'chapters': ['3'], 'formats': ['pdf']}}
        with db.connect() as c:
            db.save_tracking_entry(c, 's2', completed, books)
            self.assertEqual(db.load_tracking_entry(c, 's2'), (completed, books))
            # une autre tâche a créé le livre « c » entre-temps : un enregistrement sans lui ne doit pas l'effacer
            db.save_tracking_entry(c, 's2', {}, {'c': {'chapters': ['4'], 'formats': ['cbz']}})
            db.save_tracking_entry(c, 's2', completed, {'a': books['a']}, removed_books=['b'])
            _, got = db.load_tracking_entry(c, 's2')
            self.assertEqual(sorted(got), ['a', 'c'])

    def test_ensure_schema_does_not_touch_running_jobs(self):
        with db.connect() as c:
            db.ensure_schema(c)
            jid = db.insert_job(c, 'https://x/', '1', 'cbz', 'webtoon', 'chapitre', None)
            c.execute("UPDATE jobs SET status='en cours' WHERE id=?", (jid,))
        with db.connect() as c:
            db.ensure_schema(c)  # appelé par le sous-processus de téléchargement
            self.assertEqual(db.get_job(c, jid)['status'], 'en cours')
        db.init()  # démarrage de l'application : les tâches inachevées sont interrompues
        with db.connect() as c:
            self.assertEqual(db.get_job(c, jid)['status'], 'interrompu')
            c.execute('DELETE FROM jobs WHERE id=?', (jid,))


class Records(unittest.TestCase):
    """Les colonnes JSON sont décodées une seule fois, par `db` : les services reçoivent des listes et des dictionnaires."""

    @classmethod
    def setUpClass(cls):
        db.init()

    def test_json_columns_are_decoded_and_bad_values_become_empty(self):
        url = 'https://mangas-origines.fr/oeuvre/rec-a/'
        with db.connect() as c:
            db.save_chapters(c, url, 'rec-a', 'Rec', ['1', '2'], None, {'1': 'https://x/1'})
            row = db.get_series(c, url)
            self.assertEqual((row['chapters'], row['chapter_urls']), (['1', '2'], {'1': 'https://x/1'}))
            job = db.insert_job(c, url, '1', 'cbz', 'webtoon', 'chapitre', None)
            self.assertEqual(db.get_job(c, job)['progress'], {})  # colonne vide
            c.execute("UPDATE series SET chapters='pas du json', chapter_urls='[1]' WHERE url=?", (url,))
            row = db.get_series(c, url)
            self.assertEqual((row['chapters'], row['chapter_urls']), ([], {}))  # illisible ou mauvais type : vide

    def test_records_behave_like_rows(self):
        with db.connect() as c:
            row = c.execute('SELECT COUNT(*) AS n, 7 AS sept').fetchone()
            self.assertEqual((row[0], row[1], row['sept']), (row['n'], 7, 7))
            self.assertEqual(dict(row), {'n': row['n'], 'sept': 7})
            self.assertEqual(db.count_series(c), c.execute('SELECT COUNT(*) FROM series').fetchone()[0])

    def test_sql_and_json_stay_in_db(self):
        src = Path(__file__).resolve().parent.parent / 'src' / 'bunko'
        for path in (src / 'services').glob('*.py'):
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('.execute(', text, f'{path.name} : le SQL appartient à db.py')
            for column in db.JSON_COLUMNS:
                self.assertNotIn(f"json.loads(row['{column}']", text, path.name)


if __name__ == '__main__':
    unittest.main()
