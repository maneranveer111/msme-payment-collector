"""Start the FastAPI backend on 127.0.0.1:8001 inside a throwaway e2e schema.

Cleans up the throwaway schema, backend/.local_storage/e2e, and e2e/.tick_secret on exit.
"""

from __future__ import annotations

import os
import secrets
import shutil
import signal
import socket
import sys
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings, normalize_database_url  # noqa: E402
from app.db.session import attach_search_path  # noqa: E402


def _ensure_port_free(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        if sock.connect_ex((host, port)) == 0:
            print(
                f"ERROR: Port {port} on {host} is already in use. Refusing to start.",
                file=sys.stderr,
            )
            sys.exit(1)


def main() -> int:
    _ensure_port_free("127.0.0.1", 8001)

    raw_url = get_settings().DATABASE_URL.strip()
    if not raw_url:
        print("ERROR: DATABASE_URL is not configured.", file=sys.stderr)
        return 1
    db_url = normalize_database_url(raw_url)

    schema_name = f"e2e_{int(time.time())}_{secrets.token_hex(4)}"
    tick_secret = secrets.token_urlsafe(32)
    jwt_secret = secrets.token_urlsafe(48)

    e2e_dir = _REPO_ROOT / "e2e"
    e2e_dir.mkdir(parents=True, exist_ok=True)
    tick_file = e2e_dir / ".tick_secret"
    tick_file.write_text(tick_secret, encoding="utf-8")
    schema_file = e2e_dir / ".schema_name"
    schema_file.write_text(schema_name, encoding="utf-8")

    local_storage_dir = _BACKEND_DIR / ".local_storage" / "e2e"
    local_storage_dir.mkdir(parents=True, exist_ok=True)

    admin_engine = create_engine(
        db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10}
    )
    schema_engine = create_engine(
        db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10}
    )

    def cleanup() -> None:
        try:
            schema_engine.dispose()
        except Exception:
            pass
        try:
            with admin_engine.connect() as conn:
                conn.execute(text("SET search_path TO public"))
                conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
                conn.commit()
        finally:
            admin_engine.dispose()
        shutil.rmtree(local_storage_dir, ignore_errors=True)
        tick_file.unlink(missing_ok=True)
        schema_file.unlink(missing_ok=True)

    def _handle_sig(_signum, _frame) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            conn.commit()

        attach_search_path(schema_engine, schema_name)
        alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        with schema_engine.connect() as conn:
            alembic_cfg.attributes["connection"] = conn
            command.upgrade(alembic_cfg, "head")
            conn.commit()
        schema_engine.dispose()

        os.environ["APP_ENV"] = "e2e"
        os.environ["DB_SCHEMA"] = schema_name
        os.environ["JWT_SECRET"] = jwt_secret
        os.environ["TICK_SECRET"] = tick_secret
        os.environ["EMAIL_PROVIDER"] = "console"
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ["STORAGE_LOCAL_DIR"] = str(local_storage_dir)
        os.environ["SCHEDULER_ENABLED"] = "false"
        os.environ["CORS_ORIGINS"] = "http://127.0.0.1:5173"
        get_settings.cache_clear()

        import uvicorn

        uvicorn.run(
            "app.main:app",
            host="127.0.0.1",
            port=8001,
            log_level="warning",
        )
        return 0
    finally:
        cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
