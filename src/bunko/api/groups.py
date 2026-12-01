from fastapi import APIRouter

from bunko.contracts import AckOut, GroupDetailOut, GroupIn, IdOut, MemberIn, PreferredIn, ReadSourceIn
from bunko.services import groups as service

router = APIRouter(prefix='/api', tags=['groups'])


@router.post('/groups', response_model=IdOut)
def create_group(b: GroupIn):
    return service.create_group(b.urls, b.title)


@router.post('/groups/{gid}/members', response_model=AckOut)
def add_member(gid: int, b: MemberIn):
    return service.add_member(gid, b.url)


@router.delete('/groups/{gid}/members', response_model=AckOut)
def remove_member(gid: int, url: str):
    return service.remove_member(gid, url)


@router.delete('/groups/{gid}', response_model=AckOut)
def delete_group(gid: int):
    return service.delete_group(gid)


@router.post('/groups/{gid}/preferred', response_model=AckOut)
def set_preferred(gid: int, b: PreferredIn):
    return service.set_preferred(gid, b.url)


@router.post('/groups/{gid}/read-source', response_model=AckOut)
def set_read_source(gid: int, b: ReadSourceIn):
    return service.set_read_source(gid, b.url)


@router.get('/group/detail', response_model=GroupDetailOut)
def group_detail(id: int):
    return service.group_detail(id)
