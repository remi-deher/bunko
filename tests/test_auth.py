"""Tests de l'authentification : mot de passe, cookie de session, garde des routes, limitation des essais."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('BUNKO_AUTH', 'off')
os.environ.setdefault('MANGA_DATA', tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from fastapi.testclient import TestClient

from bunko import db
from bunko.api.app import create_app
from bunko.auth import COOKIE_NAME, AuthConfig, LoginThrottle, hash_password, verify_password
from bunko.errors import ConflictError, InvalidInputError


def setUpModule():
    db.init()


PASSWORD = 'un-bon-mot-de-passe'

# Interface construite factice : les tests ne dépendent pas d'un `npm run build`.
WEB = Path(tempfile.mkdtemp())
(WEB / 'assets').mkdir()
(WEB / 'index.html').write_text('<!doctype html><title>Bunko</title>')
(WEB / 'login.html').write_text('<!doctype html><title>Connexion</title>')
(WEB / 'setup.html').write_text('<!doctype html><title>Configuration</title>')
(WEB / 'assets' / 'login-abc123.js').write_text('// connexion')


def make_auth(**overrides) -> AuthConfig:
    return AuthConfig(enabled=True, password=PASSWORD, secret=b'cle-de-test', **overrides)


class AuthConfigFromEnv(unittest.TestCase):
    def test_off_disables_everything(self):
        self.assertFalse(AuthConfig.from_env({'BUNKO_AUTH': 'off'}).enabled)

    def test_password_from_env_and_too_short_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = AuthConfig.from_env({'BUNKO_PASSWORD': PASSWORD, 'BUNKO_SECRET': 's'}, Path(d))
            self.assertTrue(cfg.enabled and cfg.check_password(PASSWORD))
            with self.assertRaises(RuntimeError):
                AuthConfig.from_env({'BUNKO_PASSWORD': 'court'}, Path(d))

    def test_password_file(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'secret').write_text(PASSWORD + '\n')
            cfg = AuthConfig.from_env({'BUNKO_PASSWORD_FILE': str(Path(d) / 'secret')}, Path(d))
            self.assertTrue(cfg.check_password(PASSWORD))

    def test_without_password_setup_is_required_then_hash_is_persisted(self):
        with tempfile.TemporaryDirectory() as d:
            logs = []
            first = AuthConfig.from_env({}, Path(d), log=logs.append)
            self.assertTrue(first.setup_required)
            self.assertEqual(first.source, 'none')
            self.assertFalse(first.check_password(''))
            self.assertIn('assistant', logs[0])
            first.setup(PASSWORD)
            stored = Path(d) / '.password-hash'
            self.assertEqual(stored.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(PASSWORD, stored.read_text())
            second = AuthConfig.from_env({}, Path(d), log=logs.append)
            self.assertEqual(second.source, 'file')
            self.assertFalse(second.setup_required)
            self.assertTrue(second.check_password(PASSWORD))
            self.assertEqual(first.secret, second.secret)

    def test_legacy_generated_password_is_abandoned(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / '.password').write_text('ancien-mot-de-passe')
            logs = []
            cfg = AuthConfig.from_env({}, Path(d), log=logs.append)
            self.assertTrue(cfg.setup_required)
            self.assertFalse((Path(d) / '.password').exists())
            self.assertTrue(any('abandonné' in line for line in logs))

    def test_env_password_wins_and_cannot_be_changed(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = AuthConfig.from_env({'BUNKO_PASSWORD': PASSWORD}, Path(d))
            self.assertEqual(cfg.source, 'env')
            with self.assertRaises(ConflictError):
                cfg.change_password(PASSWORD, 'un-autre-mot-de-passe')


class Tokens(unittest.TestCase):
    def test_roundtrip_expiry_and_tampering(self):
        auth = make_auth()
        token = auth.issue_token()
        self.assertTrue(auth.valid_token(token))
        self.assertFalse(auth.valid_token(token, now=time.time() + 31 * 86400))
        self.assertFalse(auth.valid_token(token[:-1] + ('0' if token[-1] != '0' else '1')))
        self.assertFalse(auth.valid_token('abc'))
        self.assertFalse(auth.valid_token(None))

    def test_changing_password_invalidates_sessions(self):
        token = make_auth().issue_token()
        other = AuthConfig(enabled=True, password='un-autre-mot-de-passe', secret=b'cle-de-test')
        self.assertFalse(other.valid_token(token))

    def test_secure_cookie_modes(self):
        self.assertTrue(make_auth(cookie_secure='1').secure_cookie('http', None))
        self.assertFalse(make_auth(cookie_secure='0').secure_cookie('https', None))
        auto = make_auth(cookie_secure='auto')
        self.assertTrue(auto.secure_cookie('http', 'https'))
        self.assertFalse(auto.secure_cookie('http', None))


class Throttle(unittest.TestCase):
    def test_blocks_after_max_failures_then_resets(self):
        t = LoginThrottle(max_failures=2, window=60)
        self.assertEqual(t.retry_after('a'), 0)
        t.fail('a')
        t.fail('a')
        self.assertGreater(t.retry_after('a'), 0)
        self.assertEqual(t.retry_after('b'), 0)
        t.reset('a')
        self.assertEqual(t.retry_after('a'), 0)


class Guard(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(make_auth(), web_dir=WEB), follow_redirects=False)

    def login(self, password=PASSWORD):
        return self.client.post('/api/auth/login', json={'password': password})

    def test_api_requires_session(self):
        self.assertEqual(self.client.get('/api/state').status_code, 401)
        self.assertEqual(self.client.get('/api/events').status_code, 401)

    def test_pages_redirect_to_login(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers['location'].startswith('/login.html?next='))
        self.assertEqual(self.client.get('/index.html').status_code, 303)

    def test_public_routes(self):
        self.assertEqual(self.client.get('/healthz').json(), {'status': 'ok'})
        self.assertEqual(self.client.get('/login.html').status_code, 200)
        self.assertEqual(self.client.get('/assets/login-abc123.js').status_code, 200)
        session = self.client.get('/api/auth/session').json()
        self.assertEqual((session['auth'], session['authenticated'], session['setup_required']), (True, False, False))
        self.assertEqual(session['password_source'], 'env')

    def test_wrong_password(self):
        r = self.login('mauvais-mot-de-passe')
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('set-cookie', r.headers)

    def test_login_opens_api_then_logout_closes_it(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        cookie = r.headers['set-cookie'].lower()
        self.assertIn(COOKIE_NAME, cookie)
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=lax', cookie)
        self.assertEqual(self.client.get('/api/state').status_code, 200)
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertTrue(self.client.get('/api/auth/session').json()['authenticated'])
        self.client.post('/api/auth/logout')
        self.assertEqual(self.client.get('/api/state').status_code, 401)

    def test_forged_cookie_is_refused(self):
        self.client.cookies.set(COOKIE_NAME, '9999999999.deadbeef')
        self.assertEqual(self.client.get('/api/state').status_code, 401)

    def test_throttle_returns_429(self):
        for _ in range(5):
            self.assertEqual(self.login('mauvais-mot-de-passe').status_code, 401)
        r = self.login()
        self.assertEqual(r.status_code, 429)
        self.assertGreater(int(r.headers['retry-after']), 0)
        self.assertIn('Trop d’essais', r.json()['detail'])

    def test_secure_flag_follows_forwarded_proto(self):
        r = self.client.post('/api/auth/login', json={'password': PASSWORD}, headers={'x-forwarded-proto': 'https'})
        self.assertIn('secure', r.headers['set-cookie'].lower())


class Disabled(unittest.TestCase):
    def test_everything_open_when_off(self):
        client = TestClient(create_app(AuthConfig.disabled()))
        self.assertEqual(client.get('/api/state').status_code, 200)
        session = client.get('/api/auth/session').json()
        self.assertEqual((session['auth'], session['authenticated'], session['password_source']), (False, True, None))
        self.assertEqual(client.post('/api/auth/password', json={'current': 'x', 'new': 'y' * 8}).status_code, 409)


class EnvSessions(unittest.TestCase):
    def test_session_survives_restart_but_not_a_new_password(self):
        token = make_auth().issue_token()
        self.assertTrue(make_auth().valid_token(token))  # même mot de passe et même clé : nouveau processus
        other = AuthConfig(enabled=True, password='un-autre-mot-de-passe', secret=b'cle-de-test')
        self.assertFalse(other.valid_token(token))


class Hashing(unittest.TestCase):
    def test_hash_roundtrip_and_salt(self):
        a, b = hash_password(PASSWORD), hash_password(PASSWORD)
        self.assertNotEqual(a, b)
        self.assertTrue(verify_password(PASSWORD, a) and verify_password(PASSWORD, b))
        self.assertFalse(verify_password('autre-chose', a))
        self.assertFalse(verify_password(PASSWORD, 'n-importe-quoi'))


def file_auth(d: str) -> AuthConfig:
    return AuthConfig(enabled=True, secret=b'cle-de-test', hash_path=Path(d) / '.password-hash')


class FirstLaunch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.auth = file_auth(self.dir.name)
        self.client = TestClient(create_app(self.auth, web_dir=WEB), follow_redirects=False)

    def tearDown(self):
        self.dir.cleanup()

    def test_everything_leads_to_setup_until_a_password_is_chosen(self):
        self.assertTrue(self.client.get('/api/auth/session').json()['setup_required'])
        r = self.client.get('/')
        self.assertEqual((r.status_code, r.headers['location']), (303, '/setup.html'))
        self.assertEqual(self.client.get('/setup.html').status_code, 200)
        self.assertEqual(self.client.get('/api/state').json()['detail'], 'Configuration initiale requise.')
        self.assertEqual(self.client.post('/api/auth/login', json={'password': 'quelconque'}).status_code, 409)

    def test_first_visitor_sets_password_and_is_signed_in(self):
        self.assertEqual(self.client.post('/api/auth/setup', json={'password': 'court'}).status_code, 400)
        r = self.client.post('/api/auth/setup', json={'password': PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertIn(COOKIE_NAME, r.headers['set-cookie'])
        self.assertEqual(self.client.get('/api/state').status_code, 200)
        self.assertEqual(self.client.get('/').status_code, 200)
        # Le second essai est refusé, même sans session : on ne peut pas reprendre l'instance.
        other = TestClient(create_app(self.auth, web_dir=WEB))
        self.assertEqual(other.post('/api/auth/setup', json={'password': 'un-autre-mot-de-passe'}).status_code, 409)
        self.assertTrue(self.auth.check_password(PASSWORD))


class ChangePassword(unittest.TestCase):
    NEW = 'nouveau-mot-de-passe'

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.auth = file_auth(self.dir.name)
        self.auth.setup(PASSWORD)
        self.client = TestClient(create_app(self.auth, web_dir=WEB))
        self.client.post('/api/auth/login', json={'password': PASSWORD})

    def tearDown(self):
        self.dir.cleanup()

    def change(self, current, new, client=None):
        return (client or self.client).post('/api/auth/password', json={'current': current, 'new': new})

    def test_requires_session(self):
        self.assertEqual(self.change(PASSWORD, self.NEW, TestClient(create_app(self.auth, web_dir=WEB))).status_code, 401)

    def test_rejects_wrong_current_short_or_same_password(self):
        self.assertEqual(self.change('mauvais-mot-de-passe', self.NEW).json()['detail'], 'Mot de passe actuel incorrect.')
        self.assertEqual(self.change(PASSWORD, 'court').status_code, 400)
        self.assertEqual(self.change(PASSWORD, PASSWORD).status_code, 400)
        self.assertTrue(self.auth.check_password(PASSWORD))

    def test_change_keeps_this_session_and_closes_the_others(self):
        other = TestClient(create_app(self.auth, web_dir=WEB))
        other.post('/api/auth/login', json={'password': PASSWORD})
        self.assertEqual(other.get('/api/state').status_code, 200)
        self.assertEqual(self.change(PASSWORD, self.NEW).status_code, 200)
        self.assertEqual(self.client.get('/api/state').status_code, 200)
        self.assertEqual(other.get('/api/state').status_code, 401)
        self.assertTrue(self.auth.check_password(self.NEW) and not self.auth.check_password(PASSWORD))
        self.assertTrue(AuthConfig.from_env({}, Path(self.dir.name)).check_password(self.NEW))

    def test_wrong_current_password_is_throttled(self):
        for _ in range(5):
            self.change('mauvais-mot-de-passe', self.NEW)
        r = self.change(PASSWORD, self.NEW)
        self.assertEqual(r.status_code, 429)
        self.assertGreater(int(r.headers['retry-after']), 0)
        self.assertIn('Trop d’essais', r.json()['detail'])

    def test_unit_errors(self):
        with self.assertRaises(InvalidInputError):
            self.auth.change_password('mauvais', self.NEW)


class MissingInterface(unittest.TestCase):
    def test_explains_how_to_build_and_keeps_api(self):
        client = TestClient(create_app(AuthConfig.disabled(), web_dir=Path(tempfile.mkdtemp())))
        r = client.get('/')
        self.assertEqual(r.status_code, 503)
        self.assertIn('npm run build', r.text)
        self.assertEqual(client.get('/api/inconnu').status_code, 404)
        self.assertEqual(client.get('/healthz').json(), {'status': 'ok'})


if __name__ == '__main__':
    unittest.main()
