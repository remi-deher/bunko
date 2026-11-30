from fastapi import APIRouter

from rayon.services import search as service

router = APIRouter(prefix='/api')


@router.get('/search')
def search(q: str):
    return service.search_all(q)


@router.get('/sources')
def list_sources():
    return service.list_sources()


@router.get('/search/{source}')
def search_one(source: str, q: str, fresh: bool = False):
    return service.search_one(source, q, fresh)


@router.post('/search/warmup')
def search_warmup():
    return service.warmup()
