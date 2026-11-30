from fastapi import APIRouter

from rayon.models import GroupIn, Member, Preferred
from rayon.services import groups as service

router = APIRouter(prefix='/api')


@router.post('/groups')
def create_group(b: GroupIn):
    return service.create_group(b.urls, b.title)


@router.post('/groups/{gid}/members')
def add_member(gid: int, b: Member):
    return service.add_member(gid, b.url)


@router.delete('/groups/{gid}/members')
def remove_member(gid: int, url: str):
    return service.remove_member(gid, url)


@router.delete('/groups/{gid}')
def delete_group(gid: int):
    return service.delete_group(gid)


@router.post('/groups/{gid}/preferred')
def set_preferred(gid: int, b: Preferred):
    return service.set_preferred(gid, b.url)


@router.get('/group/detail')
def group_detail(id: int):
    return service.group_detail(id)
