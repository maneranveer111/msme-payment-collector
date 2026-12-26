"""Drop stale e2e_* or test_* schemas older than 3 hours. Never touches public or other schemas."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings, normalize_database_url  # noqa: E402

_STALE_SCHEMA_RE = re.compile(r"^(e2e|test)_([0-9]+)_[0-9a-f]{8}$")
_MAX_AGE_SECONDS = 3 * 3600


def cleanup_stale_schemas(*, max_age_seconds: int = _MAX_AGE_SECONDS) -> list[str]:
    raw_url = get_settings().DATABASE_URL.strip()
    if not raw_url:
        return []
    db_url = normalize_database_url(raw_url)
    now_ts = int(time.time())
    dropped: list[str] = []

    engine = create_engine(db_url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as conn:
            names = [
                r[0]
                for r in conn.execute(
                    text("SELECT schema_name FROM information_schema.schemata")
                ).all()
            ]
            for name in names:
                m = _STALE_SCHEMA_RE.match(name)
                if not m:
                    continue
                created_ts = int(m.group(2))
                if now_ts - created_ts > max_age_seconds:
                    conn.execute(text(f'DROP SCHEMA IF EXISTS "{name}" CASCADE'))
                    dropped.append(name)
            conn.commit()
    finally:
        engine.dispose()
    return dropped


if __name__ == "__main__":
    removed = cleanup_stale_schemas()
    print(f"e2e_cleanup: dropped {len(removed)} stale schema(s): {removed}")
