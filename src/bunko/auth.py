"""Authentification : un mot de passe unique, une session par cookie signé.

Réglages (variables d'environnement) :
- `BUNKO_AUTH=off` désactive tout contrôle (usage local uniquement) ;
- `BUNKO_PASSWORD` ou `BUNKO_PASSWORD_FILE` fixent le mot de passe ; sans l'un ni l'autre, un mot de passe
  aléatoire est généré une fois, conservé dans `<données>/.password` et affiché dans les journaux ;
- `BUNKO_SECRET` fixe la clé de signature des sessions (sinon générée dans `<données>/.session-secret`) ;
- `BUNKO_SESSION_DAYS` (30 par défaut) : durée d'une session ;
- `BUNKO_COOKIE_SECURE=1|0|auto` : cookie réservé à HTTPS (`auto` : selon le schéma vu, `X-Forwarded-Proto` compris).
"""

import hashlib
import hmac
import os
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from bunko import config

COOKIE_NAME = 'bunko_session'
MIN_PASSWORD_LENGTH = 8
MAX_FAILURES = 5
FAILURE_WINDOW = 300.0


def _write_private(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(value)


def _read_or_create(path: Path, make) -> tuple[str, bool]:
    """(valeur, créée à l'instant) : lit le fichier ou le crée avec des droits 0600."""
    try:
        value = path.read_text(encoding='utf-8').strip()
        if value:
            return value, False
    except FileNotFoundError:
        pass
    value = make()
    _write_private(path, value)
    return value, True


class LoginThrottle:
    """Limite les essais de connexion répétés depuis une même adresse."""

    def __init__(self, max_failures: int = MAX_FAILURES, window: float = FAILURE_WINDOW):
        self.max_failures, self.window = max_failures, window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [t for t in self._failures.get(key, []) if now - t < self.window]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def retry_after(self, key: str) -> int:
        """Secondes à attendre avant un nouvel essai (0 si autorisé)."""
        now = time.monotonic()
        with self._lock:
            recent = self._recent(key, now)
            if len(recent) < self.max_failures:
                return 0
            return max(1, int(self.window - (now - recent[0])))

    def fail(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._recent(key, now)
            self._failures.setdefault(key, []).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


@dataclass
class AuthConfig:
    enabled: bool = True
    password: str = ''
    secret: bytes = b''
    session_days: int = 30
    cookie_secure: str = 'auto'
    throttle: LoginThrottle = field(default_factory=LoginThrottle)

    @classmethod
    def disabled(cls) -> 'AuthConfig':
        return cls(enabled=False)

    @classmethod
    def from_env(cls, env=None, data_dir: Path | None = None, log=None) -> 'AuthConfig':
        env = os.environ if env is None else env
        log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        if env.get('BUNKO_AUTH', 'on').strip().lower() in ('off', '0', 'false', 'no'):
            return cls.disabled()
        data_dir = data_dir or config.DATA
        password = env.get('BUNKO_PASSWORD', '')
        password_file = env.get('BUNKO_PASSWORD_FILE')
        if not password and password_file:
            try:
                password = Path(password_file).read_text(encoding='utf-8').strip()
            except OSError as exc:
                raise RuntimeError(f'BUNKO_PASSWORD_FILE illisible : {exc}') from exc
        if password:
            if len(password) < MIN_PASSWORD_LENGTH:
                raise RuntimeError(f'Le mot de passe Bunko doit contenir au moins {MIN_PASSWORD_LENGTH} caractères.')
        else:
            password, created = _read_or_create(data_dir / '.password', lambda: secrets.token_urlsafe(12))
            if created:
                log(
                    'Bunko : aucun mot de passe configuré, en voici un généré (conservé dans '
                    f'{data_dir / ".password"}) : {password}\n'
                    'Définissez BUNKO_PASSWORD pour choisir le vôtre.'
                )
        secret = env.get('BUNKO_SECRET', '')
        if secret:
            key = secret.encode()
        else:
            key = _read_or_create(data_dir / '.session-secret', lambda: secrets.token_hex(32))[0].encode()
        try:
            days = max(1, int(env.get('BUNKO_SESSION_DAYS', '30')))
        except ValueError:
            days = 30
        return cls(
            enabled=True,
            password=password,
            secret=key,
            session_days=days,
            cookie_secure=env.get('BUNKO_COOKIE_SECURE', 'auto').strip().lower(),
        )

    # --- Mot de passe et jeton de session ---
    def check_password(self, candidate: str) -> bool:
        return hmac.compare_digest(candidate.encode(), self.password.encode())

    def _signature(self, expires: int) -> str:
        # Le condensé du mot de passe entre dans la signature : le changer ferme toutes les sessions.
        seal = hashlib.sha256(self.password.encode()).hexdigest()
        return hmac.new(self.secret, f'{expires}|{seal}'.encode(), hashlib.sha256).hexdigest()

    def issue_token(self, now: float | None = None) -> str:
        expires = int((time.time() if now is None else now) + self.session_days * 86400)
        return f'{expires}.{self._signature(expires)}'

    def valid_token(self, token: str | None, now: float | None = None) -> bool:
        if not self.enabled:
            return True
        if not token or '.' not in token:
            return False
        raw, _, signature = token.partition('.')
        try:
            expires = int(raw)
        except ValueError:
            return False
        if expires < (time.time() if now is None else now):
            return False
        return hmac.compare_digest(signature, self._signature(expires))

    def secure_cookie(self, scheme: str, forwarded_proto: str | None) -> bool:
        if self.cookie_secure in ('1', 'true', 'yes', 'on'):
            return True
        if self.cookie_secure in ('0', 'false', 'no', 'off'):
            return False
        proto = (forwarded_proto or scheme or '').split(',')[0].strip().lower()
        return proto == 'https'
