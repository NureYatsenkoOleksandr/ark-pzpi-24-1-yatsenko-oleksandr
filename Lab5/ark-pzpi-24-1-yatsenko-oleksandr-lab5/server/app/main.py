"""Application assembly: routes, error handling and background jobs."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import (
    acts,
    admin,
    analytics,
    auth,
    claims,
    devices,
    handoffs,
    reference,
    shipments,
    streams,
    telemetry,
    violations,
)
from .config import get_settings
from .deps import Db
from .errors import DomainError
from .services.jobs import Scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI):
    scheduler = Scheduler() if get_settings().jobs_enabled else None
    if scheduler:
        scheduler.start()
    yield
    if scheduler:
        scheduler.stop()


app = FastAPI(
    title="ParcelPass API",
    version="1.0.0",
    lifespan=lifespan,
    description="Цифровий паспорт посилки: пломби, журнал передач, телеметрія та претензії.",
)
if get_settings().cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.exception_handler(DomainError)
def domain_error(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)


ROUTERS = (
    auth.router,
    reference.router,
    shipments.router,
    streams.router,
    handoffs.router,
    devices.router,
    telemetry.router,
    violations.router,
    claims.router,
    acts.router,
    analytics.router,
    admin.router,
)
for router in ROUTERS:
    app.include_router(router, prefix=API_PREFIX)


@app.get("/health", tags=["Службові"], summary="Перевірка сервера та бази даних")
def health(db: Db) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
