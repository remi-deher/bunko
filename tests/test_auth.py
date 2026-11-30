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
from bunko.auth import COOKIE_NAME, AuthConfig, LoginThrottle


def setUpModule():
    db.init()


PASSWORD = 'un-bon-mot-de-passe'

# Interface construite factice : les tests ne dépendent pas d'un `npm run build`.
WEB = Path(tempfile.mkdtemp())
(WEB / 'assets').mkdir()
(WEB / 'index.html').write_text('<!doctype html><title>Bunko</title>')
(WEB / 'login.html').write_text('<!doctype html><title>Connexion</title>')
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

    def test_generated_password_is_persisted_and_logged_once(self):
        with tempfile.TemporaryDirectory() as d:
            logs = []
            first = AuthConfig.from_env({}, Path(d), log=logs.append)
            second = AuthConfig.from_env({}, Path(d), log=logs.append)
            self.assertEqual(len(logs), 1)
            self.assertIn(first.password, logs[0])
            self.assertEqual(first.password, second.password)
            self.assertEqual(first.secret, second.secret)
            self.assertEqual((Path(d) / '.password').stat().st_mode & 0o777, 0o600)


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
        self.assertEqual(self.client.get('/api/auth/session').json(), {'auth': True, 'authenticated': False})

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
        self.assertIn('retry-after', r.headers)

    def test_secure_flag_follows_forwarded_proto(self):
        r = self.client.post('/api/auth/login', json={'password': PASSWORD}, headers={'x-forwarded-proto': 'https'})
        self.assertIn('secure', r.headers['set-cookie'].lower())


class Disabled(unittest.TestCase):
    def test_everything_open_when_off(self):
        client = TestClient(create_app(AuthConfig.disabled()))
        self.assertEqual(client.get('/api/state').status_code, 200)
        self.assertEqual(client.get('/api/auth/session').json(), {'auth': False, 'authenticated': True})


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
