from fastapi import APIRouter

from rayon.models import Series
from rayon.services import library, refresh
from rayon.services import lookup as lookup_service
from rayon.download import engine as core
from rayon.errors import AppError

router = APIRouter(prefix='/api/series')


@router.get('')
def series():
    return library.list_series()


@router.get('/detail')
def series_detail(url: str):
    return library.series_detail(url)


@router.post('')
def add(body: Series):
    """Actualisation synchrone (conservée) ; l'interface utilise /api/series/refresh."""
    try:
        url, slug = core.series_url_and_slug(body.url)
    except ValueError as e:
        raise AppError(400, str(e))
    data = lookup_service.lookup('chapters', url)
    try:
        library.save_series(url, slug, body.title, data)
    except ValueError as e:
        raise AppError(409, str(e))
    return library.series_detail(url)


@router.post('/refresh')
def refresh_start(body: Series):
    return refresh.start_refresh(body.url, body.title)


@router.get('/refresh/{rid}')
def refresh_state(rid: int):
    return refresh.refresh_state(rid)


@router.post('/refresh/{rid}/cancel')
def refresh_cancel(rid: int):
    return refresh.cancel_refresh(rid)
