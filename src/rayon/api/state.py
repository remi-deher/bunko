from fastapi import APIRouter

from rayon.models import Prefs, Progress, SeenItems, Setting
from rayon.services import state as service

router = APIRouter(prefix='/api/state')


@router.get('')
def get_state():
    return service.state_view()


@router.post('/progress')
def set_progress(b: Progress):
    return service.save_progress(b)


@router.post('/seen')
def set_seen(b: SeenItems):
    return service.save_seen(b)


@router.post('/prefs')
def set_prefs(b: Prefs):
    return service.save_prefs(b)


@router.post('/settings')
def set_setting(b: Setting):
    return service.save_setting(b)


@router.post('/import')
def import_state(b: dict):
    return service.import_state(b)
