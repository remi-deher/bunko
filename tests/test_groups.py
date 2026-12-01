"""Groupes : libellés de chapitres canoniques et unification de deux sources."""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', str(Path(TMP) / 'data'))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from bunko import db
from bunko.errors import InvalidInputError
from bunko.naming import canon_chapter
from bunko.services import groups, jobs


class CanonChapter(unittest.TestCase):
    def test_equivalent_spellings_share_one_label(self):
        for raw, expected in [
            ('12', '12'),
            ('012', '12'),
            ('12.0', '12'),
            ('12.00', '12'),
            ('12,0', '12'),
            ('12.50', '12.5'),
            ('12.5', '12.5'),
            ('100', '100'),
            ('0', '0'),
            ('0.0', '0'),
            ('10.05', '10.05'),
        ]:
            self.assertEqual(canon_chapter(raw), expected, raw)

    def test_non_numeric_label_is_kept(self):
        self.assertEqual(canon_chapter('extra'), 'extra')


class GroupUnion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    def test_chapters_written_differently_are_one_chapter(self):
        mo, eps = 'https://mangas-origines.fr/oeuvre/ov-a/', 'https://epsilonsoft.to/serie/ov-b'
        with db.connect() as c:
            db.save_chapters(c, mo, 'ov-a', 'Overgeared', ['1', '2', '3.0', '4.50'], None, None)
            db.save_chapters(c, eps, 'epsilonsoft:ov-b', 'Overgeared', ['1', '2', '3', '4.5', '5', '6'], None, None)
            gid = db.create_group(c, 'Overgeared', mo)
            db.assign_group(c, gid, [mo, eps])
        d = groups.group_detail(gid)
        self.assertEqual(d['chapters'], ['1', '2', '3', '4.5', '5', '6'])
        self.assertEqual(set(d['by_source']['3']), {'Mangas Origines', 'EpsilonSoft'})
        self.assertEqual(set(d['by_source']['6']), {'EpsilonSoft'})

    def test_plan_accepts_any_spelling_and_falls_back_to_other_source(self):
        mo, eps = 'https://mangas-origines.fr/oeuvre/pl-a/', 'https://epsilonsoft.to/serie/pl-b'
        with db.connect() as c:
            db.save_chapters(c, mo, 'pl-a', 'Plan', ['1', '2'], None, None)
            db.save_chapters(c, eps, 'epsilonsoft:pl-b', 'Plan', ['1', '2', '3'], None, None)
            gid = db.create_group(c, 'Plan', mo)
            db.assign_group(c, gid, [mo, eps])
        plan, skipped, _ = jobs.plan_group_download(gid, ['2.0', '3', '03'], None, [])
        self.assertEqual(plan, {mo: ['2'], eps: ['3']})
        self.assertEqual(skipped, [])

    def test_fallback_order_follows_the_preferred_source_history(self):
        a, b, c3 = (
            'https://mangas-origines.fr/oeuvre/or-a/',
            'https://epsilonsoft.to/serie/or-b',
            'https://epsilonsoft.to/serie/or-c',
        )
        with db.connect() as c:
            db.save_chapters(c, a, 'or-a', 'Ordre', ['1'], None, None)
            db.save_chapters(c, b, 'epsilonsoft:or-b', 'Ordre', ['1', '2'], None, None)
            db.save_chapters(c, c3, 'epsilonsoft:or-c', 'Ordre', ['2'], None, None)
            gid = db.create_group(c, 'Ordre', a)
            db.assign_group(c, gid, [a, b, c3])
            db.set_group_preferred(c, gid, c3)
            db.set_group_preferred(c, gid, b)
        d = groups.group_detail(gid)
        self.assertEqual(d['order'], [b, c3, a])
        self.assertEqual([m['url'] for m in d['members']], [b, c3, a])
        plan, _, order = jobs.plan_group_download(gid, ['1', '2'], None, [])
        self.assertEqual(order, [b, c3, a])
        self.assertEqual(plan, {b: ['1', '2']})
        plan, _, _ = jobs.plan_group_download(gid, ['1', '2'], c3, [])
        self.assertEqual(plan, {c3: ['2'], b: ['1']})

    def test_read_source_is_remembered_validated_and_cleared(self):
        a, b = 'https://mangas-origines.fr/oeuvre/rs-a/', 'https://epsilonsoft.to/serie/rs-b'
        other = 'https://mangas-origines.fr/oeuvre/rs-x/'
        with db.connect() as c:
            db.save_chapters(c, a, 'rs-a', 'Lire', ['1', '2'], None, None)
            db.save_chapters(c, b, 'epsilonsoft:rs-b', 'Lire', ['1', '2'], None, None)
            db.save_chapters(c, other, 'rs-x', 'Autre', ['1'], None, None)
            gid = db.create_group(c, 'Lire', a)
            db.assign_group(c, gid, [a, b])
        self.assertIsNone(groups.group_detail(gid)['read_from'])
        groups.set_read_source(gid, b)
        d = groups.group_detail(gid)
        self.assertEqual(d['read_from'], b)
        self.assertEqual(set(d['by_source']['1']), {'Mangas Origines', 'EpsilonSoft'})
        self.assertEqual(d['by_source']['1']['EpsilonSoft']['state'], 'aucun')
        with self.assertRaises(InvalidInputError):
            groups.set_read_source(gid, other)
        groups.set_read_source(gid, None)
        self.assertIsNone(groups.group_detail(gid)['read_from'])


class Migration(unittest.TestCase):
    def test_database_from_1_1_gets_the_priority_column(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        c.execute(
            "CREATE TABLE series_groups(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL DEFAULT '',preferred TEXT,created REAL NOT NULL)"
        )
        c.execute('PRAGMA user_version = 1')
        db.ensure_schema(c)
        cols = [r['name'] for r in c.execute('PRAGMA table_info(series_groups)')]
        self.assertIn('priority', cols)
        self.assertIn('read_from', cols)
        self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0], db.SCHEMA_VERSION)


if __name__ == '__main__':
    unittest.main()
