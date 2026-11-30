"""Authentification : connexion, déconnexion, état de session, et garde appliquée à toutes les autres routes."""

from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from bunko.auth import COOKIE_NAME, AuthConfig
from bunko.contracts import AckOut, AuthSessionOut, LoginIn

router = APIRouter(prefix='/api/auth', tags=['auth'])

# Accessible sans session : la page de connexion et ses ressources, la sonde de santé.
# Les fichiers construits par Vite (/assets/, noms à empreinte) ne contiennent que du code public, sans aucune donnée.
PUBLIC_PATHS = frozenset({'/healthz', '/login.html', '/favicon.svg', '/api/auth/login', '/api/auth/session'})
PUBLIC_PREFIXES = ('/assets/',)


def _config(request: Request) -> AuthConfig:
    return request.app.state.auth


def _client_key(request: Request) -> str:
    return request.client.host if request.client else 'inconnu'


@router.get('/session', response_model=AuthSessionOut)
def session(request: Request):
    auth = _config(request)
    return {'auth': auth.enabled, 'authenticated': auth.valid_token(request.cookies.get(COOKIE_NAME))}


@router.post('/login', response_model=AckOut)
def login(body: LoginIn, request: Request, response: Response):
    auth = _config(request)
    key = _client_key(request)
    wait = auth.throttle.retry_after(key)
    if wait:
        return JSONResponse(
            {'detail': f'Trop d’essais. Réessayez dans {wait} s.'}, status_code=429, headers={'Retry-After': str(wait)}
        )
    if auth.enabled and not auth.check_password(body.password):
        auth.throttle.fail(key)
        return JSONResponse({'detail': 'Mot de passe incorrect.'}, status_code=401)
    auth.throttle.reset(key)
    response.set_cookie(
        COOKIE_NAME,
        auth.issue_token(),
        max_age=auth.session_days * 86400,
        httponly=True,
        samesite='lax',
        secure=auth.secure_cookie(request.url.scheme, request.headers.get('x-forwarded-proto')),
        path='/',
    )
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
            response: JSONResponse | _Redirect = JSONResponse({'detail': 'Connexion requise.'}, status_code=401)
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
