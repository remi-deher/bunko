from fastapi import APIRouter

from bunko.contracts import AckOut, SearchAllOut, SourceInfoOut, SourceSearchOut
from bunko.services import search as service

router = APIRouter(prefix='/api', tags=['search'])


@router.get('/search', response_model=SearchAllOut)
def search(q: str):
    return service.search_all(q)


@router.get('/sources', response_model=list[SourceInfoOut])
def list_sources():
    return service.list_sources()


@router.get('/search/{source}', response_model=SourceSearchOut)
def search_one(source: str, q: str, fresh: bool = False):
    return service.search_one(source, q, fresh)


@router.post('/search/warmup', response_model=AckOut)
def search_warmup():
    return service.warmup()
