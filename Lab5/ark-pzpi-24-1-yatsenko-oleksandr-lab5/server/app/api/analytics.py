"""Violation statistics."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ..deps import Db, require
from ..errors import invalid
from ..models import Role, utcnow
from ..schemas import CarrierStats, DailyStats
from ..services import analytics

router = APIRouter(
    prefix="/analytics",
    tags=["Аналітика"],
    dependencies=[require(Role.dispatcher, Role.claims_agent)],
)


def period(
    start: Annotated[date | None, Query()] = None, end: Annotated[date | None, Query()] = None
):
    end = end or utcnow().date()
    start = start or end - timedelta(days=30)
    if start > end:
        raise invalid("bad_period", "Початок періоду пізніший за кінець")
    return start, end


@router.get("/carriers", response_model=list[CarrierStats], summary="Порушення за перевізниками")
def carriers(db: Db, span: Annotated[tuple, Depends(period)]):
    return analytics.by_carrier(db, *span)


@router.get("/daily", response_model=list[DailyStats], summary="Порушення за днями та видами")
def daily(db: Db, span: Annotated[tuple, Depends(period)]):
    return analytics.daily(db, *span)
