"""Customer claims."""

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import (
    Claim,
    ClaimStatus,
    Role,
)
from ..schemas import (
    ActOut,
    ClaimDecisionIn,
    ClaimDetail,
    ClaimIn,
    ClaimLinkIn,
    ClaimOut,
    Page,
    ViolationOut,
)
from ..services import acts, claims, settings
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/claims", tags=["Претензії"])
CLAIMS_AGENT_ONLY = [require(Role.claims_agent)]


@router.get("", response_model=Page[ClaimOut], summary="Претензії")
def list_claims(
    user: CurrentUser,
    db: Db,
    status: ClaimStatus | None = None,
    shipment_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(Claim)
    if user.role in (Role.customer, Role.operator):
        query = query.where(Claim.author_id == user.id)
    if status:
        query = query.where(Claim.status == status)
    if shipment_id:
        query = query.where(Claim.shipment_id == shipment_id)
    return paginate(db, query, Claim.id.desc(), limit, offset)


@router.post(
    "",
    response_model=ClaimOut,
    status_code=201,
    summary="Подати претензію",
    dependencies=[require(Role.customer, Role.dispatcher)],
)
def create_claim(data: ClaimIn, user: CurrentUser, db: Db):
    claim = claims.create(db, user, data.shipment_id, data.reason, data.amount_claimed)
    db.commit()
    return claim


@router.get(
    "/{claim_id}",
    response_model=ClaimDetail,
    summary="Претензія з доказами та рекомендованою сумою",
)
def get_claim(claim_id: int, user: CurrentUser, db: Db):
    claim = claims.ensure_claim_visible(db, user, claim_id)
    amount = claims.recommended_amount(claim, settings.get_all(db))
    return ClaimDetail(
        **ClaimOut.model_validate(claim).model_dump(),
        recommended_amount=amount,
        violations=[ViolationOut.model_validate(v) for v in claim.violations],
    )


@router.post(
    "/{claim_id}/take",
    response_model=ClaimOut,
    dependencies=CLAIMS_AGENT_ONLY,
    summary="Взяти в роботу",
)
def take_claim(claim_id: int, user: CurrentUser, db: Db):
    claim = claims.take(db, user, claim_id)
    db.commit()
    return claim


@router.put(
    "/{claim_id}/violations",
    response_model=ClaimOut,
    dependencies=CLAIMS_AGENT_ONLY,
    summary="Визначити докази",
)
def link_violations(claim_id: int, data: ClaimLinkIn, user: CurrentUser, db: Db):
    claim = claims.link_violations(db, user, claim_id, data.violation_ids)
    db.commit()
    return claim


@router.post(
    "/{claim_id}/decision",
    response_model=ClaimOut,
    dependencies=CLAIMS_AGENT_ONLY,
    summary="Ухвалити рішення",
)
def decide_claim(claim_id: int, data: ClaimDecisionIn, user: CurrentUser, db: Db):
    if data.approve:
        claim = claims.approve(db, user, claim_id, data.amount_approved, data.note)
    else:
        claim = claims.reject(db, user, claim_id, data.note)
    db.commit()
    return claim


@router.post("/{claim_id}/withdraw", response_model=ClaimOut, summary="Відкликати власну претензію")
def withdraw_claim(claim_id: int, user: CurrentUser, db: Db):
    claim = claims.withdraw(db, user, claim_id)
    db.commit()
    return claim


@router.post(
    "/{claim_id}/acts",
    response_model=ActOut,
    status_code=201,
    dependencies=CLAIMS_AGENT_ONLY,
    tags=["Акти"],
    summary="Скласти чернетку акта (LLM або шаблон)",
)
def draft_act(claim_id: int, user: CurrentUser, db: Db):
    act = acts.draft(db, user, claim_id)
    db.commit()
    return act
