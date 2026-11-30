from fastapi import APIRouter

from bunko.contracts import FollowSettingsIn, FollowSettingsOut, FollowStatusOut
from bunko.services import follow

router = APIRouter(prefix='/api/follow', tags=['follow'])


@router.get('', response_model=FollowStatusOut)
def status():
    return follow.status()


@router.put('/settings', response_model=FollowSettingsOut)
def settings(body: FollowSettingsIn):
    return follow.update_settings(body)


@router.post('/run', response_model=FollowStatusOut)
def run():
    """Vérifie maintenant toutes les séries suivies (une à la fois, en arrière-plan)."""
    return follow.run_now()
