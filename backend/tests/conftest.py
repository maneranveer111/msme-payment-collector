import os
import secrets
from collections.abc import Generator
from pathlib import Path

os.environ["SCHEDULER_ENABLED"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, normalize_database_url
from app.db.session import get_db
from app.main import app


def _resolve_test_db_url() -> str:
    raw = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw:
        raw = get_settings().DATABASE_URL.strip()
    if not raw:
        pytest.skip("Neither TEST_DATABASE_URL nor DATABASE_URL is set; skipping DB tests")
    return normalize_database_url(raw)


@pytest.fixture(scope="session")
def throwaway_db(worker_id: str) -> Generator[tuple[Engine, str], None, None]:
    db_url = _resolve_test_db_url()
    safe_worker = worker_id.replace("-", "_")
    schema_name = f"test_{safe_worker}_{secrets.token_hex(4)}"

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    admin_engine = create_engine(
        db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10}
    )
    with admin_engine.connect() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        conn.commit()

    # Use a dedicated engine that sets search_path inside every transaction
    # so it works reliably even through Neon's transaction-mode PgBouncer pooler.
    schema_engine = create_engine(
        db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10}
    )

    @event.listens_for(schema_engine, "begin")
    def _set_local_search_path(conn) -> None:
        conn.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))

    with schema_engine.connect() as conn:
        alembic_cfg.attributes["connection"] = conn
        command.upgrade(alembic_cfg, "head")
        conn.commit()

    try:
        yield schema_engine, schema_name
    finally:
        schema_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(text("SET search_path TO public"))
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
            conn.commit()
        admin_engine.dispose()


@pytest.fixture()
def db_session(throwaway_db: tuple[Engine, str]) -> Generator[Session, None, None]:
    engine, _ = throwaway_db
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(throwaway_db: tuple[Engine, str]) -> Generator[TestClient, None, None]:
    engine, _ = throwaway_db
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
