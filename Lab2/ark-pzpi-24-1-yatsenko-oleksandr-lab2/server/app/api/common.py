"""Helpers shared by the routes."""

from typing import Annotated

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def paginate(db: Session, query: Select, order, limit: int, offset: int) -> dict:
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    return {
        "items": list(db.scalars(query.order_by(order).limit(limit).offset(offset))),
        "total": total,
    }
