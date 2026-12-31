"""Receiving parcels: accept, reject or cancel a handoff."""

from fastapi import APIRouter

from ..deps import CurrentUser, Db, require
from ..models import Role
from ..schemas import (
    HandoffAccept,
    HandoffOut,
    ReasonIn,
)
from ..services import handoffs
from ..services.seals import SealInspection

router = APIRouter(prefix="/handoffs", tags=["Передачі"])
CAN_MOVE = [require(Role.dispatcher, Role.operator)]


@router.post(
    "/{handoff_id}/accept",
    response_model=HandoffOut,
    dependencies=CAN_MOVE,
    summary="Прийняти посилку, звіривши пломбу",
)
def accept(handoff_id: int, data: HandoffAccept, user: CurrentUser, db: Db):
    handoff = handoffs.accept(db, user, handoff_id, _inspection(data))
    db.commit()
    return handoff


@router.post(
    "/{handoff_id}/reject",
    response_model=HandoffOut,
    dependencies=CAN_MOVE,
    summary="Відмовитися від приймання",
)
def reject(handoff_id: int, data: ReasonIn, user: CurrentUser, db: Db):
    handoff = handoffs.reject(db, user, handoff_id, data.reason)
    db.commit()
    return handoff


@router.post(
    "/{handoff_id}/cancel", response_model=HandoffOut, summary="Скасувати розпочату передачу"
)
def cancel(handoff_id: int, user: CurrentUser, db: Db):
    handoff = handoffs.cancel(db, user, handoff_id)
    db.commit()
    return handoff


def _inspection(data: HandoffAccept) -> SealInspection:
    return SealInspection(code=data.seal_code_observed, intact=data.seal_intact, note=data.note)
