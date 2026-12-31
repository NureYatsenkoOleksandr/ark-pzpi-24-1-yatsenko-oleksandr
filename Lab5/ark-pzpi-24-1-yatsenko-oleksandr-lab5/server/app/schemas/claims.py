"""Violations, claims and acts."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    Field,
    StringConstraints,
)

from ..models import (
    ActStatus,
    ClaimStatus,
    Severity,
    ViolationKind,
    ViolationStatus,
)
from .base import In, Money, Out, Text500


class ViolationOut(Out):
    id: int
    shipment_id: int
    kind: ViolationKind
    severity: Severity
    status: ViolationStatus
    started_at: datetime
    ended_at: datetime
    peak_value: float | None
    limit_value: float | None
    event_count: int
    responsible_carrier_id: int | None
    review_note: str | None


class ReviewIn(In):
    confirm: bool
    note: Text500 | None = None


class ClaimIn(In):
    shipment_id: int
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=4000)]
    amount_claimed: Money = Field(gt=0)


class ClaimLinkIn(In):
    violation_ids: list[int] = Field(min_length=1, max_length=100)


class ClaimDecisionIn(In):
    approve: bool
    amount_approved: Money | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class ClaimOut(Out):
    id: int
    shipment_id: int
    author_id: int
    status: ClaimStatus
    reason: str
    amount_claimed: Decimal
    amount_approved: Decimal | None
    assignee_id: int | None
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class ClaimDetail(ClaimOut):
    violations: list[ViolationOut]
    recommended_amount: Decimal


class ActOut(Out):
    id: int
    claim_id: int
    status: ActStatus
    source: str
    model: str | None
    fallback_reason: str | None
    facts: dict
    body: str
    created_at: datetime
    reviewed_by_id: int | None
    reviewed_at: datetime | None


class ActReviewIn(In):
    approve: bool
    body: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=20000)]
        | None
    ) = None
