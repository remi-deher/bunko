"""Couche d'accès SQLite : règles « ne jamais écraser », ordre des membres, annulation."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Pas d'effet de bord sur les autres tests : dossier de données par défaut jetable, et base propre à cette classe.
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from rayon import db

A, B, C = 'https://a.example/s/1', 'https://b.example/s/2', 'https://c.example/s/3'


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
        self.assertEqual((row['title'], row['cover'], row['chapter_urls']), ('Titre 2', 'local:x.jpg', '{"1": "u1"}'))
        self.assertEqual(row['chapters'], '["1", "2", "3"]')

    def test_stub_never_replaces_existing_series(self):
        with db.connect() as c:
            db.save_chapters(c, B, 'b', 'Vrai titre', ['1'], None, None)
            db.add_series_stub(c, B, 'b', 'Autre')
            db.add_series_stub(c, 'https://new.example/s', 'n', 'Nouveau')
            self.assertEqual(db.get_series(c, B)['title'], 'Vrai titre')
            self.assertEqual(db.get_series(c, 'https://new.example/s')['chapters'], '[]')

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
            self.assertEqual(db.get_job(c, job)['progress'], '{"chapter": "1"}')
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


if __name__ == '__main__':
    unittest.main()
