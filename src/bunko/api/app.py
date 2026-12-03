"""Application FastAPI : assemble les routeurs, la traduction des erreurs métier, le démarrage et l'interface statique."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from bunko import __version__, db
from bunko.api import auth as auth_api
from bunko.api import events, follow, groups, jobs, libraries, metadata, reader, search, series, state
from bunko.auth import AuthConfig
from bunko.browser import pool as browser_pool
from bunko.config import WEB
from bunko.contracts import ErrorOut
from bunko.errors import (
    AppError,
    ConflictError,
    CooldownError,
    CorruptedDataError,
    InvalidInputError,
    NotFoundError,
    ResourceTooLargeError,
    SourceTimeoutError,
    SourceUnavailableError,
    UnsupportedCapabilityError,
)
from bunko.events import bus as event_bus
from bunko.services import follow as follow_service
from bunko.services import jobs as jobs_service
from bunko.services import reader as reader_service
from bunko.services import refresh as refresh_service

# Ordre du plus spécifique au plus général (`SourceTimeoutError` hérite de `SourceUnavailableError`).
ERROR_STATUS: tuple[tuple[type[AppError], int], ...] = (
    (InvalidInputError, 400),
    (NotFoundError, 404),
    (ConflictError, 409),
    (ResourceTooLargeError, 413),
    (CooldownError, 429),
    (CorruptedDataError, 500),
    (UnsupportedCapabilityError, 501),
    (SourceTimeoutError, 504),
    (SourceUnavailableError, 502),
)


def status_for_error(exc: AppError) -> int:
    for cls, code in ERROR_STATUS:
        if isinstance(exc, cls):
            return code
    return 400


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    app.state.events.open()
    jobs_service.start_worker()
    follow_service.scheduler.start()
    yield
    follow_service.scheduler.stop()
    app.state.events.close()
    browser_pool.stop_all()
    refresh_service.stop_all()
    jobs_service.stop_all()
    reader_service.close_zip_pool()


log = logging.getLogger(__name__)

UI_MISSING = (
    '<!doctype html><html lang="fr"><meta charset="utf-8"><title>Bunko</title>'
    '<p>L’interface n’est pas construite. Lancez <code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>, '
    'puis rechargez la page. L’API reste disponible sous <code>/api</code>.</p></html>'
)


def mount_interface(app: FastAPI, web: Path) -> None:
    """Sert l'interface construite ; à défaut, une page explique comment la construire (l'API reste utilisable)."""
    if (web / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=web, html=True), name='static')
        return
    log.warning('Interface absente (%s) : lancez « npm run build » dans frontend/.', web)

    @app.get('/{path:path}', include_in_schema=False)
    def interface_missing(path: str):
        if path.startswith('api/'):
            return JSONResponse({'detail': 'Not Found'}, status_code=404)
        return HTMLResponse(UI_MISSING, status_code=503)


def configure_logging() -> None:
    """Journal de l'application (`bunko.*`) sur la sortie d'erreur, à partir du niveau INFO : durées des aperçus,
    avertissements du navigateur. Uvicorn ne configure que ses propres journaux."""
    logger = logging.getLogger('bunko')
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(levelname)s:     %(name)s - %(message)s'))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def create_app(auth: AuthConfig | None = None, web_dir: Path | None = None) -> FastAPI:
    configure_logging()
    app = FastAPI(
        title='Bunko',
        version=__version__,
        lifespan=lifespan,
        responses={400: {'model': ErrorOut}, 404: {'model': ErrorOut}, 409: {'model': ErrorOut}},
    )
    app.state.events = event_bus
    app.state.auth = auth if auth is not None else AuthConfig.from_env()
    app.add_middleware(auth_api.AuthMiddleware, auth=app.state.auth)

    @app.get('/healthz', include_in_schema=False)
    def healthz():
        return {'status': 'ok'}

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        retry_after = getattr(exc, 'retry_after', None)
        headers = {'Retry-After': str(retry_after)} if retry_after else None
        return JSONResponse({'detail': exc.detail}, status_code=status_for_error(exc), headers=headers)

    app.include_router(auth_api.router)
    for module in (events, search, series, follow, jobs, reader, groups, libraries, metadata, state):
        app.include_router(module.router)
    mount_interface(app, web_dir or WEB)
    return app


app = create_app()
