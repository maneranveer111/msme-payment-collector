import os
import secrets
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings, normalize_database_url


def _get_test_db_url() -> str:
    raw = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw:
        raw = get_settings().DATABASE_URL.strip()
    if not raw:
        pytest.skip("Neither TEST_DATABASE_URL nor DATABASE_URL is set; skipping DB trigger test")
    return normalize_database_url(raw)


def test_audit_log_blocks_update_and_delete() -> None:
    db_url = _get_test_db_url()
    schema_name = f"test_{secrets.token_hex(4)}"

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    engine = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    business_id = uuid.uuid4()

    try:
        with engine.connect() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            conn.commit()

            try:
                conn.execute(text(f'SET search_path TO "{schema_name}"'))
                conn.commit()

                alembic_cfg.attributes["connection"] = conn
                command.upgrade(alembic_cfg, "head")

                # Ensure search_path remains scoped to the throwaway schema after Alembic's transaction
                conn.execute(text(f'SET search_path TO "{schema_name}"'))
                conn.commit()

                conn.execute(
                    text("INSERT INTO businesses (id, name) VALUES (:id, :name)"),
                    {"id": business_id, "name": "Test Engineering Works"},
                )
                row = conn.execute(
                    text(
                        """
                        INSERT INTO audit_log (business_id, action, entity_type, entity_id, payload)
                        VALUES (:business_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb))
                        RETURNING id
                        """
                    ),
                    {
                        "business_id": business_id,
                        "action": "invoice.created",
                        "entity_type": "invoice",
                        "entity_id": "INV-001",
                        "payload": '{"amount": "100000.00"}',
                    },
                ).one()
                conn.commit()
                audit_id = row.id

                with pytest.raises(DBAPIError, match="append-only"):
                    conn.execute(
                        text("UPDATE audit_log SET action = 'tampered' WHERE id = :id"),
                        {"id": audit_id},
                    )
                conn.rollback()

                with pytest.raises(DBAPIError, match="append-only"):
                    conn.execute(
                        text("DELETE FROM audit_log WHERE id = :id"),
                        {"id": audit_id},
                    )
                conn.rollback()
            finally:
                conn.rollback()
                conn.execute(text("SET search_path TO public"))
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
                conn.commit()
    finally:
        engine.dispose()
