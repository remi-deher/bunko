"""Application FastAPI : assemble les routeurs, le démarrage et l'interface statique."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from rayon import db
from rayon.api import groups, jobs, reader, search, series, state
from rayon.config import WEB
from rayon.errors import AppError
from rayon.services import jobs as jobs_service
from rayon.services import search as search_service


@asynccontextmanager
async def lifespan(app):
    db.init()
    jobs_service.start_worker()
    yield
    search_service.kill_workers()


def create_app():
    app = FastAPI(lifespan=lifespan)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse({'detail': exc.detail}, status_code=exc.status_code)

    for module in (search, series, jobs, reader, groups, state):
        app.include_router(module.router)
    app.mount('/', StaticFiles(directory=WEB, html=True), name='static')
    return app


app = create_app()
