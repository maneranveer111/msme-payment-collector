import os
import secrets
from collections.abc import Generator
from pathlib import Path

os.environ["SCHEDULER_ENABLED"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, normalize_database_url
from app.db.session import attach_search_path, get_db
from app.main import app

_GUARDED_PUBLIC_TABLES = (
    "interest_rates",
    "interest_rate_changes",
    "users",
    "businesses",
    "audit_log",
    "jobs",
    "notifications",
    "scheduler_state",
)
_PUBLIC_COUNT_SNAPSHOT: dict[str, int | None] | None = None


def _resolve_test_db_url() -> str:
    raw = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw:
        raw = get_settings().DATABASE_URL.strip()
    if not raw:
        pytest.skip("Neither TEST_DATABASE_URL nor DATABASE_URL is set; skipping DB tests")
    return normalize_database_url(raw)


def _read_public_counts(db_url: str) -> dict[str, int | None]:
    counts: dict[str, int | None] = {}
    eng = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    try:
        with eng.connect() as conn:
            for tbl in _GUARDED_PUBLIC_TABLES:
                exists = conn.execute(
                    text(
                        "SELECT to_regclass(:qual) IS NOT NULL"
                    ),
                    {"qual": f"public.{tbl}"},
                ).scalar_one()
                if not exists:
                    counts[tbl] = None
                else:
                    counts[tbl] = int(
                        conn.execute(text(f'SELECT count(*) FROM public."{tbl}"')).scalar_one()
                    )
    finally:
        eng.dispose()
    return counts


def pytest_sessionstart(session: pytest.Session) -> None:
    global _PUBLIC_COUNT_SNAPSHOT
    # With xdist, run the public-schema pollution guard only on the controller process.
    if hasattr(session.config, "workerinput"):
        return
    raw = os.environ.get("TEST_DATABASE_URL", "").strip() or get_settings().DATABASE_URL.strip()
    if not raw:
        return
    _PUBLIC_COUNT_SNAPSHOT = _read_public_counts(normalize_database_url(raw))


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if hasattr(session.config, "workerinput") or _PUBLIC_COUNT_SNAPSHOT is None:
        return
    raw = os.environ.get("TEST_DATABASE_URL", "").strip() or get_settings().DATABASE_URL.strip()
    if not raw:
        return
    after = _read_public_counts(normalize_database_url(raw))
    diffs = {
        tbl: (_PUBLIC_COUNT_SNAPSHOT.get(tbl), after.get(tbl))
        for tbl in _GUARDED_PUBLIC_TABLES
        if _PUBLIC_COUNT_SNAPSHOT.get(tbl) != after.get(tbl)
    }
    if diffs:
        session.exitstatus = 1
        tw = session.config.get_terminal_writer()
        tw.line(
            f"\nPUBLIC SCHEMA POLLUTION DETECTED: row counts changed during test run: {diffs}",
            red=True,
        )


@pytest.fixture(scope="session", autouse=True)
def public_schema_guard_marker(request: pytest.FixtureRequest) -> None:
    """Session-scoped autouse marker documenting the controller-level public-schema guard."""
    return None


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
    attach_search_path(schema_engine, schema_name)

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
