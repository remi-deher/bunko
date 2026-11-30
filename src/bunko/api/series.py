from fastapi import APIRouter

from bunko.contracts import FollowIn, FollowSeriesOut, RefreshOut, SeriesDetailOut, SeriesIn, SeriesSummaryOut
from bunko.services import follow, library, refresh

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
    return library.add_series(body.url, body.title)


@router.post('/refresh', response_model=RefreshOut)
def refresh_start(body: SeriesIn):
    return refresh.start_refresh(body.url, body.title)


@router.get('/refresh/{rid}', response_model=RefreshOut)
def refresh_state(rid: int):
    return refresh.refresh_state(rid)


@router.post('/refresh/{rid}/cancel', response_model=RefreshOut)
def refresh_cancel(rid: int):
    return refresh.cancel_refresh(rid)


@router.put('/follow', response_model=FollowSeriesOut)
def set_follow(body: FollowIn):
    return follow.set_follow(body)
