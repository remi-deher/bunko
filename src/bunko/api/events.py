"""Flux Server-Sent Events (`/api/events`) : progression des téléchargements, actualisations et bibliothèque."""

import asyncio

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse

from bunko.contracts import EventType
from bunko.events import EventBus, bus

router = APIRouter(prefix='/api', tags=['events'])

HEARTBEAT_SECONDS = 15.0
SSE_HEADERS = {
    'Cache-Control': 'no-cache',
    'X-Accel-Buffering': 'no',
}


def _parse_last_id(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


@router.get('/events', response_class=StreamingResponse)
async def stream_events(
    request: Request,
    last_event_id: str | None = Header(default=None, alias='Last-Event-ID'),
    max_events: int | None = Query(default=None, ge=1, le=100, include_in_schema=False),
):
    event_bus: EventBus = getattr(request.app.state, 'events', bus)
    since = _parse_last_id(last_event_id)

    async def generate():
        remaining = max_events
        async with event_bus.subscribe() as queue:
            yield f'event: {EventType.CONNECTED}\ndata: {{"ok": true}}\n\n'
            if since is not None:
                for missed in event_bus.replay_since(since):
                    yield missed.encode()
                    if remaining is not None:
                        remaining -= 1
                        if remaining <= 0:
                            return
            while True:
                if await request.is_disconnected():
                    return
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ': ping\n\n'
                    continue
                if ev is None:
                    return
                yield ev.encode()
                if remaining is not None:
                    remaining -= 1
                    if remaining <= 0:
                        return

    return StreamingResponse(generate(), media_type='text/event-stream', headers=SSE_HEADERS)
