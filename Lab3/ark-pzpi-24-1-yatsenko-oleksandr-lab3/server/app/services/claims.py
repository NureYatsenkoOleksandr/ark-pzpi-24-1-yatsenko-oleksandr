"""Customer claims: submission, evidence, decision."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import conflict, forbidden, invalid, not_found
from ..models import (
    Claim,
    ClaimStatus,
    Shipment,
    ShipmentStatus,
    User,
    Violation,
    ViolationStatus,
    utcnow,
)
from . import settings
from .audit import audit
from .shipments import STAFF, ensure_visible, lock_shipment

CENT = Decimal("0.01")
OPEN_STATUSES = (ClaimStatus.submitted, ClaimStatus.under_review)


def create(db: Session, user: User, shipment_id: int, reason: str, amount: Decimal) -> Claim:
    ensure_visible(db, user, shipment_id)
    shipment = lock_shipment(db, shipment_id)
    _ensure_claimable(db, shipment, amount)
    _ensure_no_open_claim(db, user, shipment_id)

    claim = Claim(shipment_id=shipment_id, author_id=user.id, reason=reason, amount_claimed=amount)
    db.add(claim)
    db.flush()
    audit(db, user, "claim.create", "claim", claim.id, amount=str(amount))
    return claim


def ensure_claim_visible(db: Session, user: User, claim_id: int) -> Claim:
    claim = db.get(Claim, claim_id)
    if not claim or (user.role not in STAFF and claim.author_id != user.id):
        raise not_found("Претензія")
    return claim


def take(db: Session, user: User, claim_id: int) -> Claim:
    claim = _lock_claim(db, claim_id)
    if claim.status is not ClaimStatus.submitted:
        raise conflict("bad_status", "Взяти в роботу можна лише нову претензію")
    claim.status = ClaimStatus.under_review
    claim.assignee_id = user.id
    audit(db, user, "claim.take", "claim", claim_id)
    return claim


def link_violations(db: Session, user: User, claim_id: int, ids: list[int]) -> Claim:
    claim = _lock_claim(db, claim_id)
    if claim.status is not ClaimStatus.under_review:
        raise conflict("bad_status", "Порушення додають під час розгляду претензії")
    found = db.scalars(
        select(Violation)
        .where(
            Violation.id.in_(ids),
            Violation.shipment_id == claim.shipment_id,
            Violation.status == ViolationStatus.confirmed,
        )
        .order_by(Violation.started_at)
    ).all()
    if len(found) != len(set(ids)):
        raise invalid("bad_violations", "Можна додати лише підтверджені порушення цієї посилки")
    claim.violations = list(found)
    audit(db, user, "claim.link", "claim", claim_id, violations=sorted(set(ids)))
    db.flush()
    return claim


def recommended_amount(claim: Claim, config: dict[str, float]) -> Decimal:
    """Return a share of the declared value for the worst confirmed violation.

    The amount never exceeds the amount claimed.
    """
    confirmed = _confirmed_violations(claim)
    if not confirmed:
        return Decimal("0.00")
    worst = max((violation.severity for violation in confirmed), key=lambda s: s.rank)
    share = Decimal(str(config[f"comp_{worst.value}"]))
    amount = min(claim.shipment.declared_value * share, claim.amount_claimed)
    return amount.quantize(CENT, ROUND_HALF_UP)


def approve(db: Session, user: User, claim_id: int, amount: Decimal | None, note: str) -> Claim:
    claim = _lock_for_decision(db, user, claim_id)
    if not _confirmed_violations(claim):
        raise conflict("no_evidence", "Для задоволення потрібне хоча б одне підтверджене порушення")
    if amount is None or not 0 < amount <= claim.amount_claimed:
        raise invalid("bad_amount", "Сума має бути додатною та не більшою за заявлену")
    claim.amount_approved = amount
    _close(claim, ClaimStatus.approved, note)
    audit(db, user, "claim.approve", "claim", claim_id, amount=str(amount))
    return claim


def reject(db: Session, user: User, claim_id: int, note: str) -> Claim:
    claim = _lock_for_decision(db, user, claim_id)
    _close(claim, ClaimStatus.rejected, note)
    audit(db, user, "claim.reject", "claim", claim_id, amount=None)
    return claim


def withdraw(db: Session, user: User, claim_id: int) -> Claim:
    ensure_claim_visible(db, user, claim_id)
    claim = _lock_claim(db, claim_id)
    if claim.author_id != user.id:
        raise forbidden("Відкликати претензію може лише її автор")
    if claim.status not in OPEN_STATUSES:
        raise conflict("bad_status", "Щодо претензії вже ухвалено рішення")
    claim.status = ClaimStatus.withdrawn
    claim.decided_at = utcnow()
    audit(db, user, "claim.withdraw", "claim", claim_id)
    return claim


def _lock_claim(db: Session, claim_id: int) -> Claim:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise not_found("Претензія")
    # The shipment is locked first, in the same order as in violations.rebuild.
    lock_shipment(db, claim.shipment_id)
    db.refresh(claim)
    return claim


def _lock_for_decision(db: Session, user: User, claim_id: int) -> Claim:
    claim = _lock_claim(db, claim_id)
    if claim.status is not ClaimStatus.under_review:
        raise conflict("bad_status", "Рішення ухвалюють лише щодо претензії в роботі")
    if claim.author_id == user.id:
        raise forbidden("Автор претензії не може ухвалювати щодо неї рішення")
    return claim


def _confirmed_violations(claim: Claim) -> list[Violation]:
    return [v for v in claim.violations if v.status is ViolationStatus.confirmed]


def _close(claim: Claim, status: ClaimStatus, note: str) -> None:
    claim.status = status
    claim.decision_note = note
    claim.decided_at = utcnow()


def _ensure_claimable(db: Session, shipment: Shipment, amount: Decimal) -> None:
    if shipment.status is not ShipmentStatus.delivered:
        raise conflict("not_delivered", "Претензію подають після вручення")
    window = timedelta(days=settings.get_all(db)["claim_window_days"])
    if utcnow() > shipment.delivered_at + window:
        raise conflict("window_closed", f"Строк подання претензії ({window.days} діб) минув")
    if amount > shipment.declared_value:
        raise invalid("amount_too_big", "Сума не може перевищувати оголошену вартість")


def _ensure_no_open_claim(db: Session, user: User, shipment_id: int) -> None:
    open_claim = db.scalar(
        select(Claim.id).where(
            Claim.shipment_id == shipment_id,
            Claim.author_id == user.id,
            Claim.status.in_(OPEN_STATUSES),
        )
    )
    if open_claim:
        raise conflict("claim_exists", "Ви вже маєте відкриту претензію щодо цієї посилки")
