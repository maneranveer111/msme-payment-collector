from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, validate_db_schema


def attach_search_path(engine: Engine, schema_name: str) -> None:
    """Bind SET LOCAL search_path TO <schema_name> at the start of every transaction."""

    @event.listens_for(engine, "begin")
    def _set_local_search_path(conn) -> None:
        conn.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))


@lru_cache
def get_engine() -> Engine:
    """Create and cache the SQLAlchemy engine with Neon-friendly defaults."""
    settings = get_settings()
    schema = validate_db_schema(settings)
    db_url = settings.sqlalchemy_database_url
    if not db_url:
        raise RuntimeError("DATABASE_URL is not configured")

    engine = create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": settings.DB_CONNECT_TIMEOUT},
    )
    if schema:
        attach_search_path(engine, schema)
    return engine


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and close it after the request."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
