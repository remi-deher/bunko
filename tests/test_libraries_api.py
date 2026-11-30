"""API des bibliothèques : CRUD, explorateur de dossiers confiné aux racines autorisées, rattachement des séries."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from fastapi.testclient import TestClient

from bunko import db
from bunko.api.app import app
from bunko.services import libraries
from bunko.services import lookup as lookup_service

URL = 'https://mangas-origines.fr/oeuvre/demo-lib/'


def fake_lookup(kind, arg):
    return {'url': arg, 'slug': 'demo-lib', 'chapters': ['1', '2'], 'cover': None}


class LibrariesApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'racine'
        self.root.mkdir()
        self.saved = db.DB_PATH
        self.addCleanup(setattr, db, 'DB_PATH', self.saved)
        db.DB_PATH = Path(self.tmp.name) / 'test.sqlite3'
        env = patch.dict(
            os.environ,
            {'BUNKO_LIBRARY_ROOTS': str(self.root), 'MANGA_LIBRARY_DIR': str(self.root / 'principale')},
        )
        env.start()
        self.addCleanup(env.stop)
        lookup = patch.object(lookup_service, 'lookup', fake_lookup)
        lookup.start()
        self.addCleanup(lookup.stop)
        db.init()
        self.c = TestClient(app)

    def create(self, name='Livres', sub='livres'):
        return self.c.post('/api/libraries', json={'name': name, 'path': str(self.root / sub)})

    # --- CRUD ---
    def test_list_starts_with_default_library(self):
        rows = self.c.get('/api/libraries').json()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['is_default'], rows[0]['path']), (True, str(self.root / 'principale')))

    def test_create_makes_the_folder_and_lists_it(self):
        r = self.create()
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue((self.root / 'livres').is_dir())
        self.assertEqual([x['name'] for x in self.c.get('/api/libraries').json()], ['Bibliothèque', 'Livres'])

    def test_create_rejects_duplicate_path_outside_root_relative_and_traversal(self):
        self.assertEqual(self.create().status_code, 200)
        self.assertEqual(self.create('Autre').status_code, 409)
        outside = Path(self.tmp.name) / 'dehors'
        for path in (str(outside), 'relatif/dossier', str(self.root / '..' / 'dehors')):
            r = self.c.post('/api/libraries', json={'name': 'X', 'path': path})
            self.assertEqual(r.status_code, 400, path)
        self.assertFalse(outside.exists())

    def test_create_rejects_symlink_leaving_the_root(self):
        outside = Path(self.tmp.name) / 'ailleurs'
        outside.mkdir()
        (self.root / 'lien').symlink_to(outside)
        r = self.c.post('/api/libraries', json={'name': 'X', 'path': str(self.root / 'lien' / 'sub')})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(list(outside.iterdir()), [])

    def test_create_rejects_a_file_and_an_empty_name(self):
        (self.root / 'fichier').write_text('x')
        self.assertEqual(self.c.post('/api/libraries', json={'name': 'X', 'path': str(self.root / 'fichier')}).status_code, 400)
        self.assertEqual(self.c.post('/api/libraries', json={'name': '   ', 'path': str(self.root / 'a')}).status_code, 400)

    def test_rename_and_path_rules(self):
        lid = self.create().json()['id']
        r = self.c.patch(f'/api/libraries/{lid}', json={'name': 'BD', 'path': str(self.root / 'bd')})
        self.assertEqual((r.status_code, r.json()['name'], r.json()['path']), (200, 'BD', str(self.root / 'bd')))
        default = self.c.get('/api/libraries').json()[0]['id']
        self.assertEqual(self.c.patch(f'/api/libraries/{default}', json={'path': str(self.root / 'x')}).status_code, 409)
        self.assertEqual(self.c.patch(f'/api/libraries/{default}', json={'name': 'Principale'}).json()['name'], 'Principale')
        self.assertEqual(self.c.patch('/api/libraries/999', json={'name': 'X'}).status_code, 404)

    def test_path_cannot_change_when_library_has_series(self):
        lid = self.create().json()['id']
        self.c.post('/api/series', json={'url': URL, 'library_id': lid})
        r = self.c.patch(f'/api/libraries/{lid}', json={'path': str(self.root / 'ailleurs')})
        self.assertEqual(r.status_code, 409)

    def test_delete_rules_and_files_are_kept(self):
        default = self.c.get('/api/libraries').json()[0]['id']
        self.assertEqual(self.c.delete(f'/api/libraries/{default}').status_code, 409)
        lid = self.create().json()['id']
        (self.root / 'livres' / 'garde.txt').write_text('x')
        self.c.post('/api/series', json={'url': URL, 'library_id': lid})
        self.assertEqual(self.c.delete(f'/api/libraries/{lid}').status_code, 409)
        empty = self.create('Vide', 'vide').json()['id']
        self.assertEqual(self.c.delete(f'/api/libraries/{empty}').status_code, 200)
        self.assertTrue((self.root / 'vide').is_dir())  # le dossier n'est jamais supprimé
        self.assertEqual(self.c.delete(f'/api/libraries/{empty}').status_code, 404)

    # --- Explorateur ---
    def test_browse_without_path_lists_allowed_roots(self):
        r = self.c.get('/api/libraries/browse').json()
        self.assertEqual((r['path'], r['parent']), (None, None))
        self.assertEqual([e['path'] for e in r['entries']], [str(self.root)])

    def test_browse_creates_a_missing_root(self):
        gone = self.root / 'principale'
        self.assertFalse(gone.exists())
        r = self.c.get('/api/libraries/browse', params={'path': str(self.root)})
        self.assertEqual(r.status_code, 200)
        with patch.dict(os.environ, {'BUNKO_LIBRARY_ROOTS': str(gone)}):
            r = self.c.get('/api/libraries/browse', params={'path': str(gone)})
            self.assertEqual((r.status_code, r.json()['entries']), (200, []))
        self.assertTrue(gone.is_dir())

    def test_browse_lists_only_visible_subfolders_sorted(self):
        for name in ('b', 'A', '.cache'):
            (self.root / name).mkdir()
        (self.root / 'fichier.txt').write_text('x')
        r = self.c.get('/api/libraries/browse', params={'path': str(self.root)}).json()
        self.assertEqual([e['name'] for e in r['entries']], ['A', 'b'])
        self.assertEqual((r['parent'], r['writable']), (None, True))
        sub = self.c.get('/api/libraries/browse', params={'path': str(self.root / 'b')}).json()
        self.assertEqual(sub['parent'], str(self.root))

    def test_browse_hides_symlinks_leaving_the_root_and_refuses_outside_paths(self):
        outside = Path(self.tmp.name) / 'ailleurs'
        outside.mkdir()
        (self.root / 'sortie').symlink_to(outside)
        (self.root / 'interne').mkdir()
        (self.root / 'alias').symlink_to(self.root / 'interne')
        names = [e['name'] for e in self.c.get('/api/libraries/browse', params={'path': str(self.root)}).json()['entries']]
        self.assertEqual(names, ['alias', 'interne'])
        self.assertNotIn('sortie', names)
        for path in (str(outside), str(self.root / '..'), '/etc', 'relatif'):
            self.assertEqual(self.c.get('/api/libraries/browse', params={'path': path}).status_code, 400, path)
        self.assertEqual(self.c.get('/api/libraries/browse', params={'path': str(self.root / 'absent')}).status_code, 404)

    def test_mkdir(self):
        r = self.c.post('/api/libraries/browse/mkdir', json={'parent': str(self.root), 'name': ' Nouveau '})
        self.assertEqual((r.status_code, r.json()['path']), (200, str(self.root / 'Nouveau')))
        self.assertTrue((self.root / 'Nouveau').is_dir())
        self.assertEqual(
            self.c.post('/api/libraries/browse/mkdir', json={'parent': str(self.root), 'name': 'Nouveau'}).status_code, 409
        )
        for name in ('..', '.', '.cache', 'a/b', 'a\\b'):
            r = self.c.post('/api/libraries/browse/mkdir', json={'parent': str(self.root), 'name': name})
            self.assertEqual(r.status_code, 400, name)
        r = self.c.post('/api/libraries/browse/mkdir', json={'parent': str(Path(self.tmp.name)), 'name': 'x'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(
            self.c.post('/api/libraries/browse/mkdir', json={'parent': str(self.root / 'absent'), 'name': 'x'}).status_code, 404
        )

    def test_default_root_is_the_filesystem_root_without_system_folders(self):
        with patch.dict(os.environ):
            os.environ.pop('BUNKO_LIBRARY_ROOTS')
            self.assertEqual(libraries.allowed_roots(), [Path(os.sep)])
            names = {e['name'] for e in self.c.get('/api/libraries/browse', params={'path': '/'}).json()['entries']}
            self.assertFalse(names & libraries.SYSTEM_DIRS)
            for path in ('/etc', '/usr/share', '/proc'):
                self.assertEqual(self.c.get('/api/libraries/browse', params={'path': path}).status_code, 400, path)
            r = self.c.post('/api/libraries', json={'name': 'X', 'path': '/etc/bibliotheque'})
            self.assertEqual(r.status_code, 400)
            self.assertFalse(Path('/etc/bibliotheque').exists())
            # un dossier hors système (ici le dossier temporaire du test) reste utilisable, comme un montage
            r = self.c.post('/api/libraries', json={'name': 'Montage', 'path': str(self.root / 'montage')})
            self.assertEqual(r.status_code, 200, r.text)

    def test_active_library_setting(self):
        lid = self.create().json()['id']
        for value in ('all', str(lid)):
            self.assertEqual(self.c.post('/api/state/settings', json={'key': 'library', 'value': value}).status_code, 200)
        self.assertEqual(self.c.get('/api/state').json()['settings']['library'], str(lid))
        for value in ('999', 'x', '-1', '', '1.5'):
            self.assertEqual(self.c.post('/api/state/settings', json={'key': 'library', 'value': value}).status_code, 400, value)

    # --- Séries ---
    def test_new_series_goes_to_requested_library_and_exposes_it(self):
        lid = self.create().json()['id']
        r = self.c.post('/api/series', json={'url': URL, 'library_id': lid})
        self.assertEqual((r.status_code, r.json()['library_id']), (200, lid))
        self.assertEqual(self.c.get('/api/series').json()[0]['library_id'], lid)
        # une série déjà enregistrée garde sa bibliothèque
        default = self.c.get('/api/libraries').json()[0]['id']
        self.assertEqual(self.c.post('/api/series', json={'url': URL, 'library_id': default}).json()['library_id'], lid)

    def test_unknown_library_is_refused_for_new_series(self):
        self.assertEqual(self.c.post('/api/series', json={'url': URL, 'library_id': 999}).status_code, 404)
        self.assertEqual(self.c.post('/api/series/refresh', json={'url': URL, 'library_id': 999}).status_code, 404)

    def test_assign_series_only_without_files(self):
        lid = self.create().json()['id']
        self.c.post('/api/series', json={'url': URL})
        r = self.c.put('/api/series/library', json={'url': URL, 'library_id': lid})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get('/api/series/detail', params={'url': URL}).json()['library_id'], lid)
        books = self.root / 'livres' / 'demo-lib' / 'livres'
        books.mkdir(parents=True)
        (books / 'chapitre-001.cbz').write_bytes(b'x')
        default = self.c.get('/api/libraries').json()[0]['id']
        self.assertEqual(self.c.put('/api/series/library', json={'url': URL, 'library_id': default}).status_code, 409)
        self.assertEqual(self.c.put('/api/series/library', json={'url': URL, 'library_id': 999}).status_code, 404)
        self.assertEqual(
            self.c.put('/api/series/library', json={'url': URL.replace('demo-lib', 'inconnue'), 'library_id': lid}).status_code,
            404,
        )


if __name__ == '__main__':
    unittest.main()
