"""Authentification : un mot de passe unique, une session par cookie signé.

Réglages (variables d'environnement) :
- `BUNKO_AUTH=off` désactive tout contrôle (usage local uniquement) ;
- `BUNKO_PASSWORD` ou `BUNKO_PASSWORD_FILE` fixent le mot de passe (il ne se change alors pas depuis l'interface) ;
  sans l'un ni l'autre, le mot de passe est choisi dans l'interface : assistant au premier lancement, puis
  Paramètres › Sécurité. Seule son empreinte scrypt est conservée, dans `<données>/.password-hash` ;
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
from typing import Literal

from bunko import config
from bunko.contracts.limits import PASSWORD_LENGTH
from bunko.errors import ConflictError, InvalidInputError

COOKIE_NAME = 'bunko_session'
MIN_PASSWORD_LENGTH = PASSWORD_LENGTH.min
MAX_PASSWORD_LENGTH = PASSWORD_LENGTH.max
HASH_FILE = '.password-hash'
LEGACY_PASSWORD_FILE = '.password'  # ancien mot de passe généré, conservé en clair (abandonné)
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1

PasswordSource = Literal['env', 'file', 'none']
MAX_FAILURES = 5
FAILURE_WINDOW = 300.0


def _write_private(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(value)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Empreinte scrypt au format `scrypt$n$r$p$sel$empreinte` (hexadécimal)."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=64 * 1024 * 1024)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}'


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split('$')
        if kind != 'scrypt':
            return False
        candidate = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=64 * 1024 * 1024
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate.hex(), digest)


def validate_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidInputError(f'Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères.')
    if len(password) > MAX_PASSWORD_LENGTH:
        raise InvalidInputError(f'Le mot de passe ne doit pas dépasser {MAX_PASSWORD_LENGTH} caractères.')
    if not password.strip():
        raise InvalidInputError('Le mot de passe ne peut pas être fait que d’espaces.')


def _write_atomic(path: Path, value: str) -> None:
    """Écrit puis renomme : un arrêt brutal ne laisse jamais un fichier à moitié écrit."""
    tmp = path.with_name(path.name + '.tmp')
    _write_private(tmp, value)
    os.replace(tmp, path)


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
    """Limite les essais de connexion répétés depuis une même adresse (mémoire bornée)."""

    def __init__(self, max_failures: int = MAX_FAILURES, window: float = FAILURE_WINDOW, max_keys: int = 1024):
        self.max_failures, self.window, self.max_keys = max_failures, window, max_keys
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [t for t in self._failures.get(key, []) if now - t < self.window]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def _prune(self, now: float) -> None:
        for k in [k for k, ts in self._failures.items() if not ts or now - ts[-1] >= self.window]:
            self._failures.pop(k, None)
        while len(self._failures) >= self.max_keys:
            self._failures.pop(next(iter(self._failures)))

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
            if key not in self._failures and len(self._failures) >= self.max_keys:
                self._prune(now)
            self._recent(key, now)
            self._failures.setdefault(key, []).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


@dataclass
class AuthConfig:
    enabled: bool = True
    password: str = ''  # mot de passe imposé par l'environnement (BUNKO_PASSWORD)
    secret: bytes = b''
    session_days: int = 30
    cookie_secure: str = 'auto'
    throttle: LoginThrottle = field(default_factory=LoginThrottle)
    password_hash: str = ''  # empreinte du mot de passe choisi dans l'interface
    hash_path: Path | None = None  # fichier où l'enregistrer
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _env_seal: str = field(default='', repr=False)

    @classmethod
    def disabled(cls) -> 'AuthConfig':
        return cls(enabled=False)

    @classmethod
    def from_env(cls, env=None, data_dir: Path | None = None, log=None) -> 'AuthConfig':
        env = os.environ if env is None else env

        def get(name: str) -> str | None:  # valeur par défaut : celle déclarée dans config.ENVIRONMENT
            return env.get(name, config.ENVIRONMENT[name].default)

        log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        if (get('BUNKO_AUTH') or '').strip().lower() in ('off', '0', 'false', 'no'):
            return cls.disabled()
        data_dir = data_dir or config.DATA
        password = get('BUNKO_PASSWORD') or ''
        password_file = get('BUNKO_PASSWORD_FILE')
        if not password and password_file:
            try:
                password = Path(password_file).read_text(encoding='utf-8').strip()
            except OSError as exc:
                raise RuntimeError(f'BUNKO_PASSWORD_FILE illisible : {exc}') from exc
        if password and len(password) < MIN_PASSWORD_LENGTH:
            raise RuntimeError(f'Le mot de passe Bunko doit contenir au moins {MIN_PASSWORD_LENGTH} caractères.')
        hash_path = data_dir / HASH_FILE
        stored = ''
        if not password:
            try:
                stored = hash_path.read_text(encoding='utf-8').strip()
            except FileNotFoundError:
                pass
        # L'ancien mot de passe généré (en clair) n'est plus utilisé : l'assistant en fait choisir un.
        legacy = data_dir / LEGACY_PASSWORD_FILE
        if legacy.exists():
            legacy.unlink()
            if not password and not stored:
                log(f'Bunko : l’ancien mot de passe généré ({legacy}) est abandonné ; choisissez-en un dans l’assistant.')
        if not password and not stored:
            log('Bunko : aucun mot de passe défini. Ouvrez l’interface pour le choisir (assistant de premier lancement).')
        secret = get('BUNKO_SECRET') or ''
        if secret:
            key = secret.encode()
        else:
            key = _read_or_create(data_dir / '.session-secret', lambda: secrets.token_hex(32))[0].encode()
        try:
            days = max(1, int(get('BUNKO_SESSION_DAYS')))
        except ValueError:
            days = 30
        return cls(
            enabled=True,
            password=password,
            secret=key,
            session_days=days,
            cookie_secure=(get('BUNKO_COOKIE_SECURE') or 'auto').strip().lower(),
            password_hash=stored,
            hash_path=hash_path,
        )

    # --- Origine du mot de passe et configuration initiale ---
    @property
    def source(self) -> PasswordSource:
        return 'env' if self.password else 'file' if self.password_hash else 'none'

    @property
    def setup_required(self) -> bool:
        """Aucun mot de passe : l'assistant de premier lancement doit en faire choisir un."""
        return self.enabled and self.source == 'none'

    def setup(self, new: str) -> None:
        """Premier mot de passe. Refusé dès qu'il en existe un (le premier visiteur l'emporte)."""
        with self._lock:
            if not self.setup_required:
                raise ConflictError('Le mot de passe est déjà défini.')
            self._store(new)

    def change_password(self, current: str, new: str, *, _verified: bool = False) -> None:
        if not self.enabled:
            raise ConflictError('L’authentification est désactivée (BUNKO_AUTH=off).')
        if self.source == 'env':
            raise ConflictError('Le mot de passe est imposé par BUNKO_PASSWORD : modifiez cette variable puis redémarrez.')
        with self._lock:
            if not _verified and not self.check_password(current):
                raise InvalidInputError('Mot de passe actuel incorrect.')
            if new == current:
                raise InvalidInputError('Le nouveau mot de passe doit être différent de l’actuel.')
            self._store(new)

    def _store(self, new: str) -> None:
        validate_new_password(new)
        digest = hash_password(new)
        if self.hash_path is not None:
            _write_atomic(self.hash_path, digest)
        self.password_hash = digest

    # --- Mot de passe et jeton de session ---
    def check_password(self, candidate: str) -> bool:
        if self.source == 'env':
            return hmac.compare_digest(candidate.encode(), self.password.encode())
        if self.source == 'file':
            return verify_password(candidate, self.password_hash)
        return False

    def _seal(self) -> str:
        """Empreinte scrypt du mot de passe, intégrée à la signature des sessions : le changer les ferme toutes.

        Mot de passe imposé par l'environnement : son empreinte est calculée une seule fois, avec un sel tiré
        de la clé de session, pour rester identique d'un redémarrage à l'autre (les sessions survivent).
        """
        if self.source == 'env':
            if not self._env_seal:
                salt = hmac.new(self.secret, b'bunko-session-seal', hashlib.sha256).digest()[:16]
                self._env_seal = hash_password(self.password, salt=salt)
            return self._env_seal
        return self.password_hash

    def _signature(self, expires: int) -> str:
        return hmac.new(self.secret, f'{expires}|{self._seal()}'.encode(), hashlib.sha256).hexdigest()

    def issue_token(self, now: float | None = None) -> str:
        expires = int((time.time() if now is None else now) + self.session_days * 86400)
        return f'{expires}.{self._signature(expires)}'

    def valid_token(self, token: str | None, now: float | None = None) -> bool:
        if not self.enabled:
            return True
        if self.setup_required or not token or '.' not in token:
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
