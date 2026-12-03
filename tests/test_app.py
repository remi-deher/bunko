import os, sys, time, tempfile, unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.update(
    BUNKO_AUTH='off',
    HOME=TMP,
    MANGA_DATA=str(Path(TMP) / 'data'),
    MANGA_LIBRARY_DIR=str(Path(TMP) / 'Mangas'),
    MANGA_SCRIPT=str(Path(__file__).parent / 'fakes' / 'fake_script.py'),
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from fastapi.testclient import TestClient
import queue, subprocess, threading
from bunko import db as database, sources
from bunko.api.app import app
from bunko.browser.client import BrowserWorker
from bunko import http
from bunko.naming import slug_title
from unittest.mock import patch
from bunko.services import library, refresh, search as search_service
from bunko.browser import pool
from bunko.services import lookup as lookup_service

URL = 'https://mangas-origines.fr/oeuvre/demo/'
CH = ['1', '2', '3', '10', '10.5']


def fake_lookup(kind, arg):
    if kind == 'search':
        return {
            'results': [{'url': URL, 'title': 'Demo', 'source': 'Mangas Origines'}],
            'errors': ['EpsilonSoft : bloqué'],
            'sources': [
                {'name': 'Mangas Origines', 'ok': True, 'count': 1, 'error': None},
                {'name': 'EpsilonSoft', 'ok': False, 'count': 0, 'error': 'bloqué'},
            ],
        }
    return {'url': arg, 'slug': 'demo', 'chapters': CH, 'cover': 'https://exemple/c.jpg'}


lookup_service.lookup = fake_lookup


def wait(c, job, states, t=10):
    end = time.time() + t
    while time.time() < end:
        j = next(x for x in c.get('/api/jobs').json() if x['id'] == job)
        if j['status'] in states:
            return j
        time.sleep(0.1)
    raise AssertionError(j)


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def test_1_search_partial(self):
        d = self.c.get('/api/search?q=demo').json()
        self.assertFalse(d['sources'][1]['ok'])
        self.assertEqual(len(d['results']), 1)

    def test_2_series_and_states(self):
        d = self.c.post('/api/series', json={'url': URL, 'title': '  Demo   Série '}).json()
        self.assertEqual(d['title'], 'Demo Série')
        self.assertEqual(d['cover'], 'https://exemple/c.jpg')
        self.assertTrue(all(v['state'] == 'aucun' for v in d['states'].values()))
        # fichier présent sans suivi -> incertain, jamais "téléchargé"
        books = Path(TMP) / 'Mangas/demo/livres'
        books.mkdir(parents=True)
        (books / 'chapitre-002.cbz').write_bytes(b'x')
        (books / 'chapitre-010-5.pdf').write_bytes(b'x')
        d = self.c.get('/api/series/detail', params={'url': URL}).json()
        self.assertEqual(d['states']['2']['state'], 'incertain')
        self.assertEqual(d['states']['10.5']['state'], 'incertain')
        self.assertEqual(d['states']['1']['state'], 'aucun')
        self.assertEqual(len(d['books']), 2)
        # suivi confirmé -> téléchargé ; suivi sans fichier -> incertain
        with database.connect() as c:
            database.import_tracking_blob(c, {'demo': {'completed': {'2': {'formats': ['cbz']}, '3': {'formats': ['cbz']}}}})
        d = self.c.get('/api/series/detail', params={'url': URL}).json()
        self.assertEqual(d['states']['2']['state'], 'telecharge')
        self.assertEqual(d['states']['3']['state'], 'incertain')

    def test_3_job_progress_and_retry(self):
        os.environ['FAKE_MODE'] = 'fail'
        r = self.c.post(
            '/api/jobs',
            json={
                'url': URL,
                'chapters': ['10', '1', '10.5'],
                'format': 'cbz',
                'lecture': 'manga',
                'grouping': 'lots',
                'size': 2,
            },
        ).json()
        j = wait(self.c, r['id'], ('erreur', 'terminé'))
        self.assertEqual(j['status'], 'erreur')
        self.assertEqual(j['selection'], '1,10,10.5')
        self.assertEqual(j['progress']['chapter'], '10')
        self.assertEqual(j['progress']['started'], 2)
        self.assertEqual(j['title'], 'Demo Série')
        d = self.c.get('/api/series/detail', params={'url': URL}).json()
        self.assertEqual(d['states']['1']['state'], 'erreur')
        os.environ['FAKE_MODE'] = 'ok'
        n = self.c.post(f'/api/jobs/{r["id"]}/retry').json()['id']
        self.assertNotEqual(n, r['id'])
        self.assertEqual(wait(self.c, n, ('erreur', 'terminé'))['status'], 'terminé')
        self.assertEqual(self.c.post(f'/api/jobs/{n}/retry').status_code, 409)

    def test_4_cancel_keeps_nothing_silent(self):
        os.environ['FAKE_MODE'] = 'slow'
        r = self.c.post('/api/jobs', json={'url': URL, 'chapters': ['1', '2']}).json()
        wait(self.c, r['id'], ('en cours',))
        self.assertEqual(self.c.post(f'/api/jobs/{r["id"]}/cancel').status_code, 200)
        time.sleep(0.5)
        j = wait(self.c, r['id'], ('annulé',))
        self.assertEqual(j['status'], 'annulé')
        os.environ['FAKE_MODE'] = 'ok'
        self.assertEqual(self.c.post(f'/api/jobs/{r["id"]}/retry').status_code, 200)

    def test_5_validation_and_download(self):
        self.assertEqual(self.c.post('/api/jobs', json={'url': URL, 'chapters': ['99']}).status_code, 400)
        self.assertEqual(self.c.post('/api/jobs', json={'url': URL, 'chapters': ['1'], 'grouping': 'lots'}).status_code, 400)
        self.assertEqual(self.c.get('/api/books/download', params={'url': URL, 'name': '../x.cbz'}).status_code, 400)
        self.assertEqual(self.c.get('/api/books/download', params={'url': URL, 'name': 'chapitre-002.cbz'}).status_code, 200)
        self.assertEqual(self.c.post('/api/jobs/9999/retry').status_code, 404)

    def test_6_restart_marks_interrupted(self):
        with database.connect() as c:
            c.execute(
                'INSERT INTO jobs(url,selection,format,lecture,grouping,status,created) VALUES(?,?,?,?,?,?,?)',
                (URL, '1', 'cbz', 'manga', 'chapitre', 'en cours', time.time()),
            )
        database.init()
        self.assertEqual(self.c.get('/api/jobs').json()[0]['status'], 'interrompu')


RURL = 'https://mangas-origines.fr/oeuvre/reader/'


class ZReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()
        lookup_service.lookup = lambda k, a: {
            'url': a,
            'slug': 'reader',
            'chapters': CH,
            'cover': None,
            'urls': {x: f'https://mangas-origines.fr/oeuvre/reader/chapitre-{x}/' for x in CH},
        }
        cls.c.post('/api/series', json={'url': RURL})
        import zipfile, io
        from PIL import Image

        b = io.BytesIO()
        Image.new('RGB', (4, 4)).save(b, 'PNG')
        d = Path(TMP) / 'Mangas/reader/livres'
        d.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(d / 'chapitre-001.cbz', 'w') as z:
            for i in (1, 2, 10):
                z.writestr(f'{i:04d}.png', b.getvalue())
            z.writestr(
                'ComicInfo.xml',
                '<ComicInfo><Manga>YesAndRightToLeft</Manga><Pages><Page Image="0" Bookmark="Chapitre 1"/><Page Image="2" Bookmark="Chapitre 2"/></Pages></ComicInfo>',
            )
        (d / 'seul.pdf').write_bytes(b'%PDF-1.4')
        im = Path(TMP) / 'Mangas/reader/images/chapitre-003'
        im.mkdir(parents=True)
        (im / '001.png').write_bytes(b.getvalue())

    @classmethod
    def tearDownClass(cls):
        lookup_service.lookup = fake_lookup
        cls.ctx.__exit__(None, None, None)

    def test_book(self):
        q = {'url': RURL, 'kind': 'book', 'name': 'chapitre-001'}
        d = self.c.get('/api/reader/info', params=q).json()
        self.assertEqual((d['pages'], d['rtl'], len(d['bookmarks'])), (3, True, 2))
        r = self.c.get('/api/reader/page', params={**q, 'i': 2})
        self.assertEqual(r.headers['content-type'], 'image/png')
        self.assertEqual(self.c.get('/api/reader/page', params={**q, 'i': 3}).status_code, 404)

    def test_book_catalog_names_open_in_reader(self):
        directory = Path(TMP) / 'Mangas/reader/livres'
        (directory / 'Tome 1.CBZ').write_bytes((directory / 'chapitre-001.cbz').read_bytes())
        q = {'url': RURL, 'kind': 'book', 'name': 'Tome 1'}
        self.assertIn(q['name'], [b['name'] for b in self.c.get('/api/books', params={'url': RURL}).json()])
        self.assertEqual(self.c.get('/api/reader/info', params=q).json()['pages'], 3)
        response = self.c.get('/api/reader/page', params={**q, 'i': 0})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['content-type'], 'image/png')

    def test_corrupt_cbz_falls_back_to_pdf(self):
        from PIL import Image

        directory = Path(TMP) / 'Mangas/reader/livres'
        (directory / 'secours.cbz').write_bytes(b'archive illisible')
        Image.new('RGB', (2, 2)).save(directory / 'secours.PDF')
        q = {'url': RURL, 'kind': 'book', 'name': 'secours'}
        response = self.c.get('/api/reader/info', params=q)
        self.assertEqual(response.status_code, 200)
        info = response.json()
        self.assertEqual(info['pages'], 0)
        pdf = self.c.get(info['pdf'])
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.headers['content-type'], 'application/pdf')
        self.assertTrue(pdf.headers['content-disposition'].startswith('inline'))

    def test_pdf_only_and_states(self):
        d = self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'book', 'name': 'seul'}).json()
        self.assertEqual(d['pages'], 0)
        self.assertIn('inline=true', d['pdf'])
        st = self.c.get('/api/series/detail', params={'url': RURL}).json()
        self.assertEqual(st['urls']['2'], 'https://mangas-origines.fr/oeuvre/reader/chapitre-2/')

    def test_images(self):
        d = self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'images', 'name': '3'}).json()
        self.assertEqual((d['pages'], d['partial']), (1, True))
        self.assertEqual(
            self.c.get('/api/reader/page', params={'url': RURL, 'kind': 'images', 'name': '3', 'i': 0}).status_code, 200
        )

    def test_security(self):
        for name in ('../x', 'a/b'):
            self.assertIn(
                self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'book', 'name': name}).status_code, (400, 404, 422)
            )
        self.assertEqual(self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'preview', 'name': 'abc'}).status_code, 400)
        self.assertEqual(self.c.get('/api/covers/..%2Fx').status_code, 404)
        self.assertEqual(self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'preview', 'name': '99'}).status_code, 404)

    def test_preview_and_epsilon(self):
        page = 'https://mangas-origines.fr/oeuvre/reader/chapitre-1/'
        html = b'<img src="https://mangas-origines.fr/wp-content/uploads/WP-manga/data/a/1.png"><img data-src="https://evil.example/x.png">'
        import io
        from PIL import Image

        b = io.BytesIO()
        Image.new('RGB', (2, 2)).save(b, 'PNG')
        old = http.fetch
        http.fetch = lambda u, referer=None, retries=3: (html, 'text/html') if u == page else (b.getvalue(), 'image/png')
        try:
            d = self.c.get('/api/reader/info', params={'url': RURL, 'kind': 'preview', 'name': '1'}).json()
            self.assertEqual((d['pages'], d['source_url']), (1, page))
            self.assertEqual(
                self.c.get('/api/reader/page', params={'url': RURL, 'kind': 'preview', 'name': '1', 'i': 0}).status_code, 200
            )
        finally:
            http.fetch = old
        E = 'https://epsilonsoft.to/serie/demo'
        lookup_service.lookup = lambda k, a: {
            'url': a,
            'slug': 'epsilonsoft:demo',
            'chapters': ['1'],
            'cover': None,
            'urls': {'1': E + '/chapter/chapitre-1'},
        }
        self.c.post('/api/series', json={'url': E})

        class Down:  # navigateur d'EpsilonSoft indisponible : l'aperçu échoue proprement, sans lancer de vrai navigateur
            def call(self, *a, **k):
                raise RuntimeError('navigateur indisponible')

        with patch.dict(pool.WORKERS, {'epsilonsoft': Down()}):
            r = self.c.get('/api/reader/info', params={'url': E, 'kind': 'preview', 'name': '1'})
        self.assertEqual(r.status_code, 502)


class ZRefresh(unittest.TestCase):
    """Actualisation asynchrone : progression, annulation, échec, conservation de la liste."""

    @classmethod
    def setUpClass(cls):
        lookup_service.LOOKUP = Path(__file__).parent / 'fakes' / 'fake_lookup.py'
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        refresh.FAILS.clear()

    def start(self, url, mode):
        os.environ['FAKE_LOOKUP'] = mode
        r = self.c.post('/api/series/refresh', json={'url': url})
        return r

    def wait(self, rid, t=10):
        end = time.time() + t
        while time.time() < end:
            s = self.c.get(f'/api/series/refresh/{rid}').json()
            if s['status'] != 'running':
                return s
            time.sleep(0.1)
        raise AssertionError(s)

    def chapters(self, url):
        with database.connect() as c:
            r = c.execute('SELECT chapters FROM series WHERE url=?', (url,)).fetchone()
        return len(r['chapters']) if r else None

    E = 'https://epsilonsoft.to/serie/rf'

    def test_a_success_with_progress(self):
        r = self.start(self.E, 'ok').json()
        self.assertEqual(r['status'], 'running')
        self.assertEqual(r['message'], 'Ouverture de la série…')
        time.sleep(0.15)
        self.assertIn(self.c.get(f'/api/series/refresh/{r["id"]}').json()['phase'], ('open', 'pages'))
        s = self.wait(r['id'])
        self.assertEqual(s['status'], 'done')
        self.assertEqual(self.chapters(self.E), 20)

    def test_b_failure_keeps_list_and_limits_retries(self):
        r = self.start(self.E, 'fail').json()
        s = self.wait(r['id'])
        self.assertEqual(s['status'], 'error')
        self.assertIn('accès n’a pas été obtenu', s['error'])
        self.assertEqual(self.chapters(self.E), 20)
        self.assertGreater(s['retry_after'], 0)
        again = self.start(self.E, 'ok')
        self.assertEqual(again.status_code, 429)  # pas de relance immédiate
        self.assertGreater(int(again.headers['retry-after']), 0)  # même délai que retry_after
        refresh.FAILS[self.E] = (1, time.time() - 31)  # délai écoulé
        self.assertEqual(self.start(self.E, 'ok').status_code, 200)
        self.wait(max(refresh.REFRESH))

    def test_c_cancel_keeps_list_and_kills_process(self):
        r = self.start(self.E, 'slow').json()
        time.sleep(0.4)
        self.assertEqual(self.c.get(f'/api/series/refresh/{r["id"]}').json()['phase'], 'challenge')
        self.assertIn('Vérification de sécurité en cours', self.c.get(f'/api/series/refresh/{r["id"]}').json()['message'])
        p = refresh.REFRESH[r['id']]['proc']
        self.assertEqual(self.c.post(f'/api/series/refresh/{r["id"]}/cancel').json()['status'], 'cancelled')
        p.wait(timeout=5)
        self.assertEqual(p.returncode, 143)
        time.sleep(0.3)
        self.assertEqual(self.c.get(f'/api/series/refresh/{r["id"]}').json()['status'], 'cancelled')
        self.assertEqual(self.chapters(self.E), 20)
        self.assertNotIn(self.E, refresh.FAILS)  # annuler n'est pas un échec

    def test_d_empty_or_incomplete_never_replaces(self):
        for mode in ('empty', 'short'):
            s = self.wait(self.start(self.E, mode).json()['id'])
            self.assertEqual(s['status'], 'error', mode)
            self.assertEqual(self.chapters(self.E), 20)
            refresh.FAILS.clear()
        self.assertIn('incomplète', s['error'])

    def test_e_concurrency_and_mo(self):
        r = self.start(self.E, 'slow').json()
        self.assertEqual(
            self.c.post('/api/series/refresh', json={'url': 'https://mangas-origines.fr/oeuvre/zz/'}).status_code, 409
        )
        self.assertEqual(
            self.c.post('/api/series/refresh', json={'url': self.E}).json()['id'], r['id']
        )  # même série : même suivi
        self.c.post(f'/api/series/refresh/{r["id"]}/cancel')
        time.sleep(0.5)
        for _ in range(50):
            if not refresh.REFRESH[r['id']]['alive']:
                break
            time.sleep(0.1)
        MO = 'https://mangas-origines.fr/oeuvre/zz/'
        s = self.wait(self.start(MO, 'ok').json()['id'])
        self.assertEqual(s['status'], 'done')
        self.assertEqual(self.chapters(MO), 20)
        self.assertEqual(self.c.post('/api/series/refresh', json={'url': 'https://exemple.com/x'}).status_code, 400)


class ZState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def test_progress_read_seen_prefs_settings(self):
        u = 'https://mangas-origines.fr/oeuvre/state/'
        self.assertEqual(self.c.get('/api/state').json()['progress'].get(u), None)
        r = self.c.post('/api/state/progress', json={'url': u, 'kind': 'images', 'name': '3', 'chapter': '3', 'page': 4})
        self.assertEqual(r.status_code, 200)
        self.c.post('/api/state/progress', json={'url': u, 'kind': 'images', 'name': '4', 'chapter': '4', 'page': 0})
        d = self.c.get('/api/state').json()
        self.assertEqual(d['progress'][u]['chapter'], '4')
        self.assertEqual(d['progress'][u]['page'], 0)
        self.assertEqual(d['read'][u], {'3': 1, '4': 1})
        self.assertEqual(self.c.post('/api/state/progress', json={'url': u, 'kind': 'bad', 'name': '1'}).status_code, 422)
        self.assertEqual(
            self.c.post('/api/state/progress', json={'url': u, 'kind': 'book', 'name': '1', 'chapter': 'x'}).status_code, 422
        )
        self.c.post('/api/state/seen', json={'items': {u: 12}})
        self.c.post('/api/state/seen', json={'items': {u: 15}})
        self.assertEqual(self.c.get('/api/state').json()['seen'][u], 15)
        self.assertEqual(
            self.c.post(
                '/api/state/prefs', json={'url': u, 'lecture': 'manga', 'format': 'pdf', 'grouping': 'lots', 'size': 5}
            ).status_code,
            200,
        )
        p = self.c.get('/api/state').json()['prefs']
        self.assertEqual(p[u]['format'], 'pdf')
        self.assertEqual(p['*']['size'], 5)
        self.assertEqual(
            self.c.post('/api/state/prefs', json={'url': u, 'lecture': 'x', 'format': 'pdf', 'grouping': 'lots'}).status_code, 422
        )
        self.assertEqual(self.c.post('/api/state/settings', json={'key': 'theme', 'value': 'dark'}).status_code, 200)
        self.assertEqual(self.c.get('/api/state').json()['settings']['theme'], 'dark')
        self.assertEqual(self.c.post('/api/state/settings', json={'key': 'theme', 'value': 'rose'}).status_code, 400)
        self.assertEqual(self.c.post('/api/state/settings', json={'key': 'autre', 'value': 'x'}).status_code, 400)

    def test_import_never_overwrites(self):
        u = 'https://mangas-origines.fr/oeuvre/import/'
        self.c.post('/api/state/progress', json={'url': u, 'kind': 'book', 'name': 'b', 'chapter': '9', 'page': 2})
        blob = {
            'progress': {
                u: {'kind': 'images', 'name': '1', 'chapter': '1', 'page': 0, 'ts': 1700000000000},
                'https://x/bad': {'kind': 'zzz', 'name': '1'},
            },
            'read': {u: {'1': 1, 'bad': 1}},
            'seen': {u: 7},
            'prefs': {u: {'lecture': 'manga', 'format': 'cbz', 'grouping': 'chapitre', 'size': 10}},
            'settings': {'sort': 'az', 'theme': 'rose'},
        }
        self.assertEqual(self.c.post('/api/state/import', json=blob).status_code, 200)
        d = self.c.get('/api/state').json()
        self.assertEqual(d['progress'][u]['chapter'], '9')
        self.assertNotIn('https://x/bad', d['progress'])
        self.assertEqual(d['read'][u], {'1': 1, '9': 1})
        self.assertEqual(d['seen'][u], 7)
        self.assertEqual(d['prefs'][u]['lecture'], 'manga')
        self.assertEqual(d['settings']['sort'], 'az')
        self.assertNotEqual(d['settings'].get('theme'), 'rose')


class ZSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()
        cls.mo_src = sources.by_id('mangas-origines')
        cls.eps_w = pool.WORKERS['epsilonsoft']

    @classmethod
    def tearDownClass(cls):
        cls.mo_src.__dict__.pop('search', None)
        cls.eps_w.__dict__.pop('call', None)
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        search_service.SEARCH_CACHE.clear()
        self.calls = {'mo': 0, 'eps': 0}

        def mo(q):
            self.calls['mo'] += 1
            return [{'url': 'https://mangas-origines.fr/oeuvre/a/', 'title': 'A ' + q, 'source': 'Mangas Origines'}]

        def eps(cmd, q='', timeout=75):
            self.calls['eps'] += 1
            raise RuntimeError('EpsilonSoft a bloqué la recherche')

        self.mo_src.search = mo
        self.eps_w.call = eps

    def test_sources_are_independent(self):
        d = self.c.get('/api/search/mangas-origines', params={'q': 'demo'}).json()
        self.assertTrue(d['ok'])
        self.assertEqual(d['count'], 1)
        self.assertEqual(d['name'], 'Mangas Origines')
        self.assertFalse(d['cached'])
        e = self.c.get('/api/search/epsilonsoft', params={'q': 'demo'})
        self.assertEqual(e.status_code, 200)
        self.assertFalse(e.json()['ok'])
        self.assertIn('bloqué', e.json()['error'])

    def test_cache_and_fresh(self):
        for _ in range(2):
            d = self.c.get('/api/search/mangas-origines', params={'q': 'Demo'}).json()
        self.assertTrue(d['cached'])
        self.assertEqual(self.calls['mo'], 1)
        self.c.get('/api/search/mangas-origines', params={'q': 'demo'})  # même requête, casse différente
        self.assertEqual(self.calls['mo'], 1)
        self.c.get('/api/search/mangas-origines', params={'q': 'demo', 'fresh': 'true'})
        self.assertEqual(self.calls['mo'], 2)
        for _ in range(2):
            self.c.get('/api/search/epsilonsoft', params={'q': 'x1'})
        self.assertEqual(self.calls['eps'], 2)  # un échec n'est jamais mis en mémoire

    def test_sources_listing(self):
        d = self.c.get('/api/sources').json()
        self.assertEqual([x['id'] for x in d], ['mangas-origines', 'epsilonsoft', 'mangadex', 'sushiscan'])
        self.assertEqual(
            {x['id']: (x['short'], x['needs_browser'], x['can_preview']) for x in d},
            {
                'mangas-origines': ('MO', False, True),
                'epsilonsoft': ('EPS', True, True),
                'mangadex': ('MD', False, True),
                'sushiscan': ('SS', False, True),
            },
        )

    def test_disabled_sources_persist_and_are_excluded_from_search(self):
        ids = ','.join(x['id'] for x in self.c.get('/api/sources').json())
        try:
            self.assertEqual(self.c.post('/api/state/settings', json={'key': 'disabled_sources', 'value': ids}).status_code, 200)
            self.assertEqual(self.c.get('/api/state').json()['settings']['disabled_sources'], ids)
            with patch.object(lookup_service, 'has_custom_lookup', return_value=False):
                self.assertEqual(self.c.get('/api/search', params={'q': 'demo'}).json()['sources'], [])
        finally:
            self.c.post('/api/state/settings', json={'key': 'disabled_sources', 'value': ''})

    def test_validation(self):
        self.assertEqual(self.c.get('/api/search/inconnue', params={'q': 'demo'}).status_code, 404)
        self.assertEqual(self.c.get('/api/search/epsilonsoft', params={'q': 'a'}).status_code, 400)

    def test_warmup_does_not_block(self):
        done = []
        self.eps_w.warm = lambda: (time.sleep(1), done.append(1))
        try:
            t = time.time()
            self.assertEqual(self.c.post('/api/search/warmup').json(), {'ok': True})
            self.assertLess(time.time() - t, 0.5)
        finally:
            del self.eps_w.warm


class ZGroupsN(unittest.TestCase):
    """Groupes à plus de deux sources : une troisième source fictive s'enregistre sans rien modifier d'autre."""

    TM = 'https://mangas-origines.fr/oeuvre/tri/'
    TE = 'https://epsilonsoft.to/serie/tri'
    TD = 'https://demo.example/s/tri'

    @classmethod
    def setUpClass(cls):
        import re
        from bunko.sources.base import Source

        class Demo(Source):
            id = 'demo'
            name = 'Demo'
            short = 'DM'
            hosts = ('demo.example',)
            url_hint = 'demo.example/s/...'
            slug_prefix = 'demo:'
            order = 50

            def parse_url(self, p):
                m = re.fullmatch(r'/s/(\w+)/?', p.path)
                return (f'https://demo.example/s/{m[1]}', f'demo:{m[1]}') if m else None

            def search(self, q):
                return []

            def discover(self, u, pause=0, progress=None, stop=None):
                return {}

        sources.register(Demo())
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()
        library.save_series(cls.TM, 'tri', 'Tri', {'chapters': ['1', '2']})
        library.save_series(cls.TE, 'epsilonsoft:tri', 'Tri', {'chapters': ['2', '3']})
        library.save_series(cls.TD, 'demo:tri', 'Tri', {'chapters': ['3', '4']})
        library.save_series('https://mangas-origines.fr/oeuvre/tri-bis/', 'tri-bis', 'Tri bis', {'chapters': ['1']})

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)
        sources._registry.pop('demo', None)

    def test_three_sources(self):
        c = self.c
        r = c.post('/api/groups', json={'urls': [self.TM, self.TE]})
        gid = r.json()['id']
        try:
            self.assertEqual(c.post(f'/api/groups/{gid}/members', json={'url': self.TM}).status_code, 409)  # déjà dans un groupe
            self.assertEqual(
                c.post(f'/api/groups/{gid}/members', json={'url': 'https://mangas-origines.fr/oeuvre/tri-bis/'}).status_code, 409
            )  # source déjà présente
            self.assertEqual(
                c.post(f'/api/groups/{gid}/members', json={'url': 'https://demo.example/s/absente'}).status_code, 404
            )
            self.assertEqual(c.post(f'/api/groups/{gid}/members', json={'url': self.TD}).status_code, 200)
            d = c.get('/api/group/detail', params={'id': gid}).json()
            self.assertEqual(sorted(m['source'] for m in d['members']), ['Demo', 'EpsilonSoft', 'Mangas Origines'])
            self.assertEqual(d['chapters'], ['1', '2', '3', '4'])
            self.assertEqual(set(d['by_source']['3']), {'EpsilonSoft', 'Demo'})
            self.assertEqual(c.post(f'/api/groups/{gid}/preferred', json={'url': self.TD}).status_code, 200)
            self.assertEqual(c.delete(f'/api/groups/{gid}/members', params={'url': self.TD}).status_code, 200)
            d = c.get('/api/group/detail', params={'id': gid}).json()
            self.assertEqual(len(d['members']), 2)
            self.assertNotEqual(d['preferred'], self.TD)
            self.assertEqual(
                c.delete(f'/api/groups/{gid}/members', params={'url': self.TE}).status_code, 409
            )  # à deux : on dissocie
            self.assertEqual(c.delete(f'/api/groups/{gid}/members', params={'url': self.TD}).status_code, 400)  # plus membre
        finally:
            c.delete(f'/api/groups/{gid}')

    def test_create_with_three(self):
        c = self.c
        r = c.post('/api/groups', json={'urls': [self.TM, self.TE, self.TD]})
        self.assertEqual(r.status_code, 200)
        gid = r.json()['id']
        try:
            self.assertEqual(len(c.get('/api/group/detail', params={'id': gid}).json()['members']), 3)
        finally:
            c.delete(f'/api/groups/{gid}')
        self.assertEqual(
            c.post('/api/groups', json={'urls': [self.TM, self.TE, 'https://mangas-origines.fr/oeuvre/tri-bis/']}).status_code,
            409,
        )


class ZWorker(unittest.TestCase):
    def setUp(self):
        self.w = BrowserWorker(sources.by_id('epsilonsoft'))
        fake = str(Path(__file__).parent / 'fakes' / 'fake_worker.py')

        def start():
            self.w.p = subprocess.Popen(
                [sys.executable, '-u', fake],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                start_new_session=True,
            )
            self.w.lines = queue.Queue()
            threading.Thread(target=self.w._reader, args=(self.w.p, self.w.lines), daemon=True).start()

        self.w._start = start

    def tearDown(self):
        self.w._kill()

    def test_reuses_one_process(self):
        self.assertEqual(self.w.call('search', 'ok'), [{'title': 'ok'}])
        pid = self.w.p.pid
        self.assertEqual(self.w.call('search', 'deux'), [{'title': 'deux'}])
        self.assertEqual(self.w.p.pid, pid)

    def test_error_keeps_worker(self):
        self.w.call('search', 'ok')
        pid = self.w.p.pid
        with self.assertRaises(RuntimeError):
            self.w.call('search', 'err')
        self.assertEqual(self.w.call('search', 'ok'), [{'title': 'ok'}])
        self.assertEqual(self.w.p.pid, pid)

    def test_stale_reply_ignored(self):
        self.assertEqual(self.w.call('search', 'stale'), [{'title': 'frais'}])

    def test_timeout_kills_and_restarts(self):
        self.w.call('search', 'ok')
        pid = self.w.p.pid
        t = time.time()
        with self.assertRaises(RuntimeError):
            self.w.call('search', 'slow', timeout=1)
        self.assertLess(time.time() - t, 5)
        self.assertIsNone(self.w.p)
        self.assertEqual(self.w.call('search', 'ok'), [{'title': 'ok'}])
        self.assertNotEqual(self.w.p.pid, pid)

    def test_crash_then_recovery(self):
        self.w.call('search', 'ok')
        with self.assertRaises(RuntimeError):
            self.w.call('search', 'die')
        self.assertEqual(self.w.call('search', 'ok'), [{'title': 'ok'}])


GM = 'https://mangas-origines.fr/oeuvre/grp/'
GE = 'https://epsilonsoft.to/serie/grp'


class ZGroups(unittest.TestCase):
    """Groupes : deux fiches (une par source) reliées, sans rien fusionner côté fichiers."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()
        library.save_series(GM, 'grp', 'Groupe test', {'chapters': ['1', '2', '3', '4']})
        library.save_series(
            GE,
            'epsilonsoft:grp',
            'Groupe test',
            {'chapters': ['3', '4', '5', '6'], 'urls': {'3': GE + '/chapter/chapitre-3', '5': GE + '/chapter/chapitre-5'}},
        )
        library.save_series('https://mangas-origines.fr/oeuvre/autre/', 'autre', 'Autre', {'chapters': ['1']})
        library.save_series('https://epsilonsoft.to/serie/autre', 'epsilonsoft:autre', 'Autre', {'chapters': ['1']})
        home = Path(TMP)
        mo = home / 'Mangas/grp/livres'
        mo.mkdir(parents=True, exist_ok=True)
        (mo / 'chapitre-001.cbz').write_bytes(b'x')
        ep = home / 'Mangas/epsilonsoft/grp/livres'
        ep.mkdir(parents=True, exist_ok=True)
        (ep / 'chapitre-003.cbz').write_bytes(b'yy')
        with database.connect() as c:
            database.import_tracking_blob(
                c,
                {
                    'grp': {'completed': {'1': {'formats': ['cbz']}}},
                    'epsilonsoft:grp': {'completed': {'3': {'formats': ['cbz']}}},
                },
            )
        cls.files = (mo / 'chapitre-001.cbz', ep / 'chapitre-003.cbz')

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def test_1_validation(self):
        post = lambda urls, **kw: self.c.post('/api/groups', json={'urls': urls, **kw})
        self.assertEqual(post([GM, GM]).status_code, 400)
        self.assertEqual(post([GM]).status_code, 422)
        self.assertEqual(post([GM, 'https://mangas-origines.fr/oeuvre/inconnue/']).status_code, 404)
        self.assertEqual(post([GM, 'https://mangas-origines.fr/oeuvre/autre/']).status_code, 409)  # même source
        self.assertEqual(post([GM, 'https://exemple.com/x']).status_code, 400)

    def test_2_create_detail_unlink(self):
        r = self.c.post('/api/groups', json={'urls': [GM, GE]})
        self.assertEqual(r.status_code, 200)
        gid = r.json()['id']
        try:
            self.assertEqual(self.c.post('/api/groups', json={'urls': [GM, GE]}).status_code, 409)  # déjà groupées
            rows = {x['url']: x for x in self.c.get('/api/series').json()}
            self.assertEqual(rows[GM]['group_id'], gid)
            self.assertEqual(rows[GE]['group_id'], gid)
            self.assertEqual(rows[GE]['group_title'], 'Groupe test')
            self.assertEqual(rows[GE]['group_preferred'], GM)
            self.assertNotIn('group_title', rows['https://mangas-origines.fr/oeuvre/autre/'])
            d = self.c.get('/api/group/detail', params={'id': gid}).json()
            self.assertEqual(d['chapters'], ['1', '2', '3', '4', '5', '6'])
            self.assertEqual(d['title'], 'Groupe test')
            self.assertEqual(d['preferred'], GM)
            self.assertEqual(d['url'], GM)
            self.assertEqual(d['source'], 'Mangas Origines + EpsilonSoft')
            st = d['states']
            self.assertEqual(st['1']['state'], 'telecharge')
            self.assertEqual(st['1']['owner_url'], GM)
            self.assertEqual(st['3']['state'], 'telecharge')
            self.assertEqual(st['3']['owner_url'], GE)  # téléchargé seulement via EpsilonSoft
            self.assertEqual(st['3']['per_source'], {'Mangas Origines': 'aucun', 'EpsilonSoft': 'telecharge'})
            self.assertEqual(st['2']['state'], 'aucun')
            self.assertEqual(st['5']['state'], 'aucun')
            self.assertEqual(set(d['by_source']['3']), {'Mangas Origines', 'EpsilonSoft'})
            self.assertEqual(set(d['by_source']['5']), {'EpsilonSoft'})
            self.assertEqual(d['by_source']['3']['EpsilonSoft']['chapter_url'], GE + '/chapter/chapitre-3')
            self.assertEqual(sorted((b['source'], b['url']) for b in d['books']), [('EpsilonSoft', GE), ('Mangas Origines', GM)])
            self.assertEqual(d['book_count'], 2)
            self.assertEqual([m['source'] for m in d['members']], ['Mangas Origines', 'EpsilonSoft'])
            # source préférée
            self.assertEqual(self.c.post(f'/api/groups/{gid}/preferred', json={'url': GE}).status_code, 200)
            d = self.c.get('/api/group/detail', params={'id': gid}).json()
            self.assertEqual(d['preferred'], GE)
            self.assertEqual(d['url'], GE)
            self.assertEqual(d['source'], 'EpsilonSoft + Mangas Origines')
            self.assertEqual(
                self.c.post(f'/api/groups/{gid}/preferred', json={'url': 'https://mangas-origines.fr/oeuvre/autre/'}).status_code,
                400,
            )
        finally:
            self.assertEqual(self.c.delete(f'/api/groups/{gid}').status_code, 200)
        # dissocier ne supprime rien
        rows = {x['url']: x for x in self.c.get('/api/series').json()}
        self.assertIsNone(rows[GM]['group_id'])
        self.assertIsNone(rows[GE]['group_id'])
        self.assertTrue(all(f.is_file() for f in self.files))
        self.assertEqual(self.c.delete(f'/api/groups/{gid}').status_code, 404)
        self.assertEqual(self.c.get('/api/group/detail', params={'id': gid}).status_code, 404)
        self.assertEqual(self.c.get('/api/series/detail', params={'url': GM}).json()['states']['1']['state'], 'telecharge')

    def test_3_group_jobs(self):
        """Téléchargement réparti : source préférée, repli, doublons ignorés, « refaire »."""
        os.environ['FAKE_MODE'] = 'ok'
        gid = self.c.post('/api/groups', json={'urls': [GM, GE]}).json()['id']
        opts = dict(format='cbz', lecture='webtoon', grouping='chapitre')

        def run(chapters, **kw):
            r = self.c.post('/api/jobs', json={'group': gid, 'chapters': chapters, **opts, **kw})
            if r.status_code == 200:
                for i in r.json()['ids']:
                    wait(self.c, i, ('terminé',))
            return r

        try:
            # MO préférée : 1 (déjà sur MO) et 3 (déjà sur EPS) ignorés ; 2 → MO ; 5 (EPS seul) → repli EPS
            d = run(['1', '2', '3', '5']).json()
            self.assertEqual(d['plan'], {GM: ['2'], GE: ['5']})
            self.assertEqual(len(d['ids']), 2)
            self.assertEqual(
                sorted((x['chapter'], x['reason']) for x in d['skipped']),
                [('1', 'déjà téléchargé (Mangas Origines)'), ('3', 'déjà téléchargé (EpsilonSoft)')],
            )
            jobs = {j['id']: j for j in self.c.get('/api/jobs').json()}
            self.assertEqual({jobs[i]['url'] for i in d['ids']}, {GM, GE})
            self.assertEqual({jobs[i]['batch'] for i in d['ids']}, {d['batch']})
            self.assertEqual({jobs[i]['url']: jobs[i]['selection'] for i in d['ids']}, {GM: '2', GE: '5'})
            # EpsilonSoft préférée : 4 (sur les deux) → EPS ; 6 → EPS
            self.assertEqual(run(['4', '6'], prefer=GE).json()['plan'], {GE: ['4', '6']})
            self.assertEqual(run(['4', '6'], prefer=GM).json()['plan'], {GM: ['4'], GE: ['6']})
            # « refaire » : 1 n'existe que sur MO (aucune autre source) ; 3 est refait depuis MO
            d = run(['1', '3'], redo=['1', '3'], prefer=GM).json()
            self.assertEqual(d['plan'], {GM: ['3']})
            self.assertEqual([(x['chapter'], x['reason']) for x in d['skipped']], [('1', 'déjà téléchargé, aucune autre source')])
            # validations
            self.assertEqual(run(['99']).status_code, 400)
            self.assertEqual(run(['1']).status_code, 409)  # tout est déjà téléchargé
            self.assertEqual(run(['2'], prefer='https://mangas-origines.fr/oeuvre/autre/').status_code, 400)
            self.assertEqual(run(['2'], format='zip').status_code, 422)
            self.assertEqual(self.c.post('/api/jobs', json={'group': 99999, 'chapters': ['1'], **opts}).status_code, 404)
            self.assertEqual(self.c.post('/api/jobs', json={'chapters': ['1'], **opts}).status_code, 400)
        finally:
            self.c.delete(f'/api/groups/{gid}')


class ZTitles(unittest.TestCase):
    """Titres : repli propre depuis l'adresse, titre de la page, jamais d'écrasement d'un titre choisi."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def title(self, url):
        with database.connect() as c:
            return c.execute('SELECT title FROM series WHERE url=?', (url,)).fetchone()['title']

    def test_slug_title(self):
        self.assertEqual(slug_title('831-the-beginning-after-the-end'), 'The Beginning After The End')
        self.assertEqual(slug_title('epsilonsoft:ma-serie'), 'Ma Serie')
        self.assertEqual(
            slug_title('7-seeds'), '7 Seeds'
        )  # un « 7 » appartient au titre ; seuls les numéros internes (3 chiffres ou plus) sont retirés

    def test_new_series_takes_the_page_title(self):
        u = 'https://mangas-origines.fr/oeuvre/831-title-a/'
        library.save_series(u, '831-title-a', None, {'chapters': ['1'], 'title': 'Title A (vrai titre)'})
        self.assertEqual(self.title(u), 'Title A (vrai titre)')

    def test_new_series_without_page_title_uses_clean_slug(self):
        u = 'https://mangas-origines.fr/oeuvre/832-title-b/'
        library.save_series(u, '832-title-b', None, {'chapters': ['1']})
        self.assertEqual(self.title(u), 'Title B')

    def test_legacy_slug_title_is_replaced_on_refresh(self):
        u = 'https://mangas-origines.fr/oeuvre/833-title-c/'
        with database.connect() as c:
            c.execute(
                'INSERT INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',
                (u, '833-title-c', '833 Title C', '[]', time.time()),
            )
        library.save_series(u, '833-title-c', None, {'chapters': ['1'], 'title': 'Title C'})
        self.assertEqual(self.title(u), 'Title C')

    def test_legacy_slug_title_without_page_title_is_cleaned(self):
        u = 'https://mangas-origines.fr/oeuvre/834-title-d/'
        with database.connect() as c:
            c.execute(
                'INSERT INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',
                (u, '834-title-d', '834 Title D', '[]', time.time()),
            )
        library.save_series(u, '834-title-d', None, {'chapters': ['1']})
        self.assertEqual(self.title(u), 'Title D')

    def test_chosen_title_is_never_overwritten(self):
        u = 'https://mangas-origines.fr/oeuvre/835-title-e/'
        library.save_series(u, '835-title-e', 'Mon titre', {'chapters': ['1'], 'title': 'Titre de la page'})
        self.assertEqual(self.title(u), 'Mon titre')
        library.save_series(u, '835-title-e', None, {'chapters': ['1', '2'], 'title': 'Autre titre'})
        self.assertEqual(self.title(u), 'Mon titre')
        library.save_series(u, '835-title-e', 'Nouveau choix', {'chapters': ['1', '2']})
        self.assertEqual(self.title(u), 'Nouveau choix')

    def test_other_old_titles_are_kept(self):
        u = 'https://mangas-origines.fr/oeuvre/836-title-f/'
        with database.connect() as c:
            c.execute(
                'INSERT INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',
                (u, '836-title-f', 'Un titre saisi', '[]', time.time()),
            )
        library.save_series(u, '836-title-f', None, {'chapters': ['1'], 'title': 'Titre de la page'})
        self.assertEqual(self.title(u), 'Un titre saisi')


if __name__ == '__main__':
    unittest.main(verbosity=2)
