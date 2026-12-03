from fastapi import APIRouter

from bunko.contracts import AckOut, BrowseOut, LibraryIn, LibraryOut, LibraryPatchIn, MkdirIn
from bunko.services import libraries as service

router = APIRouter(prefix='/api/libraries', tags=['libraries'])


@router.get('', response_model=list[LibraryOut])
def libraries():
    return service.list_libraries()


@router.post('', response_model=LibraryOut)
def create(body: LibraryIn):
    return service.create_library(body.name, body.path, body.layout)


@router.get('/browse', response_model=BrowseOut)
def browse(path: str | None = None):
    return service.browse(path)


@router.post('/browse/mkdir', response_model=BrowseOut)
def mkdir(body: MkdirIn):
    return service.make_folder(body.parent, body.name)


@router.patch('/{lid}', response_model=LibraryOut)
def update(lid: int, body: LibraryPatchIn):
    return service.update_library(lid, body.name, body.path, body.layout)


@router.delete('/{lid}', response_model=AckOut)
def delete(lid: int):
    return service.delete_library(lid)
