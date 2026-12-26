import secrets

import pytest
from sqlalchemy import create_engine, text

from app.core.config import (
    Settings,
    get_settings,
    normalize_database_url,
    validate_db_schema,
    validate_production_settings,
)
from app.db.session import attach_search_path, get_engine


def test_db_schema_validation_rules():
    assert validate_db_schema(Settings(APP_ENV="development", DB_SCHEMA="")) == ""
    assert validate_db_schema(Settings(APP_ENV="e2e", DB_SCHEMA="e2e_12345_abcd1234")) == "e2e_12345_abcd1234"
    assert validate_db_schema(Settings(APP_ENV="test", DB_SCHEMA="test_abc")) == "test_abc"

    # Refused in development and production
    with pytest.raises(RuntimeError, match="APP_ENV"):
        validate_db_schema(Settings(APP_ENV="development", DB_SCHEMA="e2e_12345_abcd1234"))

    with pytest.raises(RuntimeError, match="APP_ENV"):
        validate_db_schema(Settings(APP_ENV="production", DB_SCHEMA="e2e_12345_abcd1234"))

    with pytest.raises(RuntimeError, match="DB_SCHEMA"):
        validate_production_settings(
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql://u:p@db.example.com/app",
                JWT_SECRET="a" * 40,
                TICK_SECRET="b" * 40,
                CORS_ORIGINS="https://app.example.com",
                STORAGE_BACKEND="s3",
                APP_BASE_URL="https://app.example.com",
                DB_SCHEMA="e2e_12345_abcd1234",
            )
        )

    # Invalid schema names refused
    for bad in ("A", "1abc", "bad-name", "bad;DROP", "ab"):
        with pytest.raises(RuntimeError, match="Invalid DB_SCHEMA"):
            validate_db_schema(Settings(APP_ENV="e2e", DB_SCHEMA=bad))


def test_db_schema_two_schemas_isolated(monkeypatch):
    raw_url = get_settings().DATABASE_URL.strip()
    if not raw_url:
        pytest.skip("DATABASE_URL not set")
    db_url = normalize_database_url(raw_url)
    s1 = f"test_iso1_{secrets.token_hex(4)}"
    s2 = f"test_iso2_{secrets.token_hex(4)}"
    admin = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    with admin.connect() as conn:
        conn.execute(text(f'CREATE SCHEMA "{s1}"'))
        conn.execute(text(f'CREATE SCHEMA "{s2}"'))
        conn.execute(text(f'CREATE TABLE "{s1}".probe (val text)'))
        conn.execute(text(f'CREATE TABLE "{s2}".probe (val text)'))
        conn.commit()

    e1 = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    e2 = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    attach_search_path(e1, s1)
    attach_search_path(e2, s2)
    try:
        with e1.connect() as c1:
            c1.execute(text("INSERT INTO probe (val) VALUES ('from_s1')"))
            c1.commit()
        with e2.connect() as c2:
            rows = c2.execute(text("SELECT val FROM probe")).all()
            assert rows == []

        # Verify get_engine() honours DB_SCHEMA when APP_ENV=e2e
        monkeypatch.setenv("APP_ENV", "e2e")
        monkeypatch.setenv("DB_SCHEMA", s1)
        get_settings.cache_clear()
        get_engine.cache_clear()
        eng = get_engine()
        with eng.connect() as c:
            vals = [r[0] for r in c.execute(text("SELECT val FROM probe")).all()]
            assert vals == ["from_s1"]
    finally:
        e1.dispose()
        e2.dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
        with admin.connect() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{s1}" CASCADE'))
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{s2}" CASCADE'))
            conn.commit()
        admin.dispose()
