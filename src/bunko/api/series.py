from fastapi import APIRouter

from bunko.contracts import (
    AckOut,
    FollowIn,
    FollowSeriesOut,
    RefreshOut,
    SeriesDetailOut,
    SeriesIn,
    SeriesLibraryIn,
    SeriesSummaryOut,
)
from bunko.services import follow, libraries, library, refresh

router = APIRouter(prefix='/api/series', tags=['series'])


@router.get('', response_model=list[SeriesSummaryOut])
def series():
    return library.list_series()


@router.get('/detail', response_model=SeriesDetailOut)
def series_detail(url: str):
    return library.series_detail(url)


@router.post('', response_model=SeriesDetailOut)
def add(body: SeriesIn):
    """Actualisation synchrone (conservée) ; l'interface utilise /api/series/refresh."""
    return library.add_series(body.url, body.title, body.library_id)


@router.post('/refresh', response_model=RefreshOut)
def refresh_start(body: SeriesIn):
    return refresh.start_refresh(body.url, body.title, body.library_id)


@router.get('/refresh/{rid}', response_model=RefreshOut)
def refresh_state(rid: int):
    return refresh.refresh_state(rid)


@router.post('/refresh/{rid}/cancel', response_model=RefreshOut)
def refresh_cancel(rid: int):
    return refresh.cancel_refresh(rid)


@router.put('/library', response_model=AckOut)
def set_library(body: SeriesLibraryIn):
    libraries.assign_series(body.url, body.library_id)
    return {'ok': True}


@router.put('/follow', response_model=FollowSeriesOut)
def set_follow(body: FollowIn):
    return follow.set_follow(body)


@router.delete('', response_model=AckOut)
def remove_series(url: str, delete_files: bool = False):
    return library.delete_series(url, delete_files=delete_files)
