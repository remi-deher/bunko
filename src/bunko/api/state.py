from typing import Any

from fastapi import APIRouter

from bunko.contracts import AckOut, PrefsIn, ProgressIn, ReaderPrefsIn, SeenItemsIn, SettingIn, StateImportOut, StateOut
from bunko.services import state as service

router = APIRouter(prefix='/api/state', tags=['state'])


@router.get('', response_model=StateOut)
def get_state():
    return service.state_view()


@router.post('/progress', response_model=AckOut)
def set_progress(b: ProgressIn):
    return service.save_progress(b)


@router.post('/seen', response_model=AckOut)
def set_seen(b: SeenItemsIn):
    return service.save_seen(b)


@router.post('/prefs', response_model=AckOut)
def set_prefs(b: PrefsIn):
    return service.save_prefs(b)


@router.post('/reader', response_model=AckOut)
def set_reader_prefs(b: ReaderPrefsIn):
    return service.save_reader_prefs(b)


@router.post('/settings', response_model=AckOut)
def set_setting(b: SettingIn):
    return service.save_setting(b)


@router.post('/import', response_model=StateImportOut)
def import_state(b: dict[str, Any]):
    return service.import_state(b)
