"""Drop stale e2e_* or test_* schemas older than 3 hours. Never touches public or other schemas."""

from __future__ import annotations

import argparse
import re
import shutil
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
_ANY_THROWAWAY_RE = re.compile(r"^(e2e|test)_[a-z0-9_]+$")
_MAX_AGE_SECONDS = 3 * 3600


def cleanup_stale_schemas(
    *, max_age_seconds: int = _MAX_AGE_SECONDS, all_throwaway: bool = False
) -> list[str]:
    raw_url = get_settings().DATABASE_URL.strip()
    if not raw_url:
        return []
    db_url = normalize_database_url(raw_url)
    now_ts = int(time.time())
    dropped: list[str] = []

    e2e_dir = _REPO_ROOT / "e2e"
    schema_file = e2e_dir / ".schema_name"
    recorded_schema = ""
    if schema_file.exists():
        recorded_schema = schema_file.read_text(encoding="utf-8").strip()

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
                if name in ("public", "information_schema") or name.startswith("pg_"):
                    continue
                should_drop = False
                if recorded_schema and name == recorded_schema:
                    should_drop = True
                elif all_throwaway and _ANY_THROWAWAY_RE.match(name):
                    should_drop = True
                else:
                    m = _STALE_SCHEMA_RE.match(name)
                    if m and now_ts - int(m.group(2)) > max_age_seconds:
                        should_drop = True
                if should_drop:
                    conn.execute(text(f'DROP SCHEMA IF EXISTS "{name}" CASCADE'))
                    dropped.append(name)
            conn.commit()
    finally:
        engine.dispose()

    shutil.rmtree(_BACKEND_DIR / ".local_storage" / "e2e", ignore_errors=True)
    (e2e_dir / ".tick_secret").unlink(missing_ok=True)
    schema_file.unlink(missing_ok=True)
    return dropped


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--all-throwaway",
        action="store_true",
        help="Drop all e2e_* and test_* throwaway schemas regardless of age.",
    )
    args = parser.parse_args()
    removed = cleanup_stale_schemas(all_throwaway=args.all_throwaway)
    print(f"e2e_cleanup: dropped {len(removed)} stale schema(s): {removed}")
