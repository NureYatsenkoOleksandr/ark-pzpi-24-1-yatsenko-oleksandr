from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

# Sessions use UTC, so API responses do not depend on the time zone of the database server.
engine = create_engine(
    get_settings().database_url, pool_pre_ping=True, connect_args={"options": "-c timezone=UTC"}
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Provide one session per HTTP request.

    Services call flush; the route commits once when the whole operation has succeeded.
    """
    with SessionLocal() as session:
        yield session
