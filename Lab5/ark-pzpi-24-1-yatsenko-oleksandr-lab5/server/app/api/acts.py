"""Draft violation acts."""

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import (
    ActDraft,
    Role,
)
from ..schemas import (
    ActOut,
    ActReviewIn,
    Page,
)
from ..services import acts
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/acts", tags=["Акти"], dependencies=[require(Role.claims_agent)])


@router.get("", response_model=Page[ActOut], summary="Акти")
def list_acts(db: Db, claim_id: int | None = None, limit: Limit = 50, offset: Offset = 0):
    query = select(ActDraft)
    if claim_id:
        query = query.where(ActDraft.claim_id == claim_id)
    return paginate(db, query, ActDraft.id.desc(), limit, offset)


@router.post(
    "/{act_id}/review", response_model=ActOut, summary="Затвердити, виправити або відхилити акт"
)
def review_act(act_id: int, data: ActReviewIn, user: CurrentUser, db: Db):
    act = acts.review(db, user, act_id, data.approve, data.body)
    db.commit()
    return act
