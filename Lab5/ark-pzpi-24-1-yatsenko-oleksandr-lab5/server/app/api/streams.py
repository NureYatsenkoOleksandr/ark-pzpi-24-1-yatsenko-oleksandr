"""Live stream of sensor events (Server-Sent Events)."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from ..db import SessionLocal
from ..deps import bearer_scheme, current_user
from ..schemas import EventOut
from ..services import shipments, telemetry

router = APIRouter(prefix="/shipments", tags=["Відправлення"])
POLL_INTERVAL_S = 1
# An idle connection gets a comment line, so that proxies do not close it.
IDLE_POLLS_BEFORE_PING = 15


def check_access(
    shipment_id: int,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    """Check permissions in a separate session.

    An ordinary Db dependency would hold a database connection while the stream is open.
    """
    with SessionLocal() as db:
        shipments.ensure_visible(db, current_user(db, credentials), shipment_id)


@router.get(
    "/{shipment_id}/stream",
    response_class=StreamingResponse,
    summary="Потік подій (Server-Sent Events)",
    description="Клієнт отримує нові події датчика без повторних запитів.",
    dependencies=[Depends(check_access)],
)
async def stream_events(shipment_id: int, request: Request, after_id: int = 0) -> StreamingResponse:
    return StreamingResponse(
        _event_messages(request, shipment_id, after_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def _event_messages(request: Request, shipment_id: int, after_id: int) -> AsyncIterator[str]:
    last_id, idle_polls = after_id, 0
    while not await request.is_disconnected():
        events = await run_in_threadpool(_load_events, shipment_id, last_id)
        for event in events:
            last_id = event.id
            yield _format_message(event)
        idle_polls = 0 if events else idle_polls + 1
        if idle_polls and idle_polls % IDLE_POLLS_BEFORE_PING == 0:
            yield ": ping\n\n"
        await asyncio.sleep(POLL_INTERVAL_S)


def _load_events(shipment_id: int, after_id: int) -> list[EventOut]:
    with SessionLocal() as db:
        events = telemetry.shipment_events(db, shipment_id, after_id)
        return [EventOut.model_validate(event) for event in events]


def _format_message(event: EventOut) -> str:
    data = json.dumps(event.model_dump(mode="json"))
    return f"id: {event.id}\nevent: sensor\ndata: {data}\n\n"
