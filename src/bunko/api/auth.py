"""Authentification : connexion, déconnexion, état de session, et garde appliquée à toutes les autres routes."""

from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from bunko.auth import COOKIE_NAME, MIN_PASSWORD_LENGTH, AuthConfig
from bunko.contracts import AckOut, AuthSessionOut, LoginIn, PasswordChangeIn, SetupIn
from bunko.errors import ConflictError, InvalidInputError

router = APIRouter(prefix='/api/auth', tags=['auth'])

# Accessible sans session : la page de connexion et ses ressources, la sonde de santé.
# Les fichiers construits par Vite (/assets/, noms à empreinte) ne contiennent que du code public, sans aucune donnée.
PUBLIC_PATHS = frozenset(
    {'/healthz', '/login.html', '/setup.html', '/favicon.svg', '/api/auth/login', '/api/auth/session', '/api/auth/setup'}
)
PUBLIC_PREFIXES = ('/assets/',)


def _config(request: Request) -> AuthConfig:
    return request.app.state.auth


def _client_key(request: Request) -> str:
    return request.client.host if request.client else 'inconnu'


def _open_session(auth: AuthConfig, request: Request, response: Response) -> None:
    response.set_cookie(
        COOKIE_NAME,
        auth.issue_token(),
        max_age=auth.session_days * 86400,
        httponly=True,
        samesite='lax',
        secure=auth.secure_cookie(request.url.scheme, request.headers.get('x-forwarded-proto')),
        path='/',
    )


@router.get('/session', response_model=AuthSessionOut)
def session(request: Request):
    auth = _config(request)
    return {
        'auth': auth.enabled,
        'authenticated': auth.valid_token(request.cookies.get(COOKIE_NAME)),
        'setup_required': auth.setup_required,
        'password_source': auth.source if auth.enabled else None,
        'min_length': MIN_PASSWORD_LENGTH,
    }


@router.post('/setup', response_model=AckOut)
def setup(body: SetupIn, request: Request, response: Response):
    """Premier lancement : choisit le mot de passe (refusé dès qu'il en existe un) et ouvre une session."""
    auth = _config(request)
    auth.setup(body.password)
    _open_session(auth, request, response)
    return {'ok': True}


@router.post('/password', response_model=AckOut)
def change_password(body: PasswordChangeIn, request: Request, response: Response):
    """Change le mot de passe : toutes les autres sessions sont fermées, celle-ci est renouvelée."""
    auth = _config(request)
    key = _client_key(request)
    wait = auth.throttle.retry_after(key)
    if wait:
        return JSONResponse(
            {'detail': f'Trop d’essais. Réessayez dans {wait} s.'}, status_code=429, headers={'Retry-After': str(wait)}
        )
    if auth.enabled and auth.source == 'file' and not auth.check_password(body.current):
        auth.throttle.fail(key)
        raise InvalidInputError('Mot de passe actuel incorrect.')
    auth.change_password(body.current, body.new)
    auth.throttle.reset(key)
    _open_session(auth, request, response)
    return {'ok': True}


@router.post('/login', response_model=AckOut)
def login(body: LoginIn, request: Request, response: Response):
    auth = _config(request)
    key = _client_key(request)
    wait = auth.throttle.retry_after(key)
    if wait:
        return JSONResponse(
            {'detail': f'Trop d’essais. Réessayez dans {wait} s.'}, status_code=429, headers={'Retry-After': str(wait)}
        )
    if auth.setup_required:
        raise ConflictError('Aucun mot de passe n’est encore défini : terminez la configuration initiale.')
    if auth.enabled and not auth.check_password(body.password):
        auth.throttle.fail(key)
        return JSONResponse({'detail': 'Mot de passe incorrect.'}, status_code=401)
    auth.throttle.reset(key)
    _open_session(auth, request, response)
    return {'ok': True}


@router.post('/logout', response_model=AckOut)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path='/')
    return {'ok': True}


class AuthMiddleware:
    """Refuse (401 pour l'API, redirection pour les pages) toute requête sans session valide."""

    def __init__(self, app: ASGIApp, auth: AuthConfig):
        self.app, self.auth = app, auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http' or not self.auth.enabled:
            await self.app(scope, receive, send)
            return
        path = scope['path']
        if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES) or path == '/api/auth/logout':
            await self.app(scope, receive, send)
            return
        cookies = _parse_cookies(scope)
        if self.auth.valid_token(cookies.get(COOKIE_NAME)):
            await self.app(scope, receive, send)
            return
        if path.startswith('/api/'):
            detail = 'Configuration initiale requise.' if self.auth.setup_required else 'Connexion requise.'
            response: JSONResponse | _Redirect = JSONResponse({'detail': detail}, status_code=401)
        elif self.auth.setup_required:
            response = _Redirect('/setup.html')
        else:
            target = path + (('?' + scope['query_string'].decode()) if scope.get('query_string') else '')
            response = _Redirect('/login.html?next=' + quote(target, safe='/'))
        await response(scope, receive, send)


class _Redirect:
    def __init__(self, location: str):
        self.location = location

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await send(
            {
                'type': 'http.response.start',
                'status': 303,
                'headers': [(b'location', self.location.encode()), (b'content-length', b'0'), (b'cache-control', b'no-store')],
            }
        )
        await send({'type': 'http.response.body', 'body': b''})


def _parse_cookies(scope: Scope) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for name, value in scope.get('headers', []):
        if name == b'cookie':
            for part in value.decode('latin-1').split(';'):
                key, sep, val = part.strip().partition('=')
                if sep:
                    cookies[key] = val
    return cookies
