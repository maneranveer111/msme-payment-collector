"""Operator CLI to reset a user's password and revoke all active refresh tokens."""

from __future__ import annotations

import argparse
import getpass
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, update

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings, validate_db_schema  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402
from app.models.refresh_token import RefreshToken  # noqa: E402
from app.models.user import User  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reset password for an existing user.")
    parser.add_argument("--email", required=True, help="User email address")
    args = parser.parse_args(argv)

    email = args.email.strip().lower()
    if not email:
        print("Error: email is required", file=sys.stderr)
        return 1

    validate_db_schema(get_settings())
    session_factory = get_session_factory()

    with session_factory() as db:
        user = db.execute(
            select(User).where(func.lower(User.email) == email)
        ).scalar_one_or_none()
        if user is None:
            print(f"Error: no user found with email {email}", file=sys.stderr)
            return 1

        pw1 = getpass.getpass("New password (min 10 chars): ")
        pw2 = getpass.getpass("Confirm new password: ")
        if pw1 != pw2:
            print("Error: passwords do not match", file=sys.stderr)
            return 1
        if len(pw1) < 10:
            print("Error: password must be at least 10 characters", file=sys.stderr)
            return 1

        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(pw1)
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()

    print("password reset")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
