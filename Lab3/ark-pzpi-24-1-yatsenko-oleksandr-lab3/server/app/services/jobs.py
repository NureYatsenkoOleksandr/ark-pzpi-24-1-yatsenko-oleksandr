"""Batch jobs. An advisory lock guarantees that only one server process runs them."""

import logging
import threading

from sqlalchemy import func, select

from ..db import SessionLocal, engine
from . import analytics, archive

log = logging.getLogger("parcelpass.jobs")
INTERVAL_S = 900
JOBS_LOCK_KEY = 0x504153


def run_all() -> dict | None:
    """Run all jobs. Return None if another process is already running them."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as guard:
        if not guard.scalar(select(func.pg_try_advisory_lock(JOBS_LOCK_KEY))):
            return None
        try:
            with SessionLocal() as db:
                rows = analytics.refresh_daily(db)
                db.commit()
                return {"aggregate_rows": rows, "archived": archive.archive_old(db)}
        finally:
            guard.scalar(select(func.pg_advisory_unlock(JOBS_LOCK_KEY)))


class Scheduler:
    """Runs the jobs periodically in a background thread."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="jobs", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stop.wait(INTERVAL_S):
            try:
                log.info("jobs: %s", run_all())
            except Exception:  # one failed run must not stop the next ones
                log.exception("jobs failed")
