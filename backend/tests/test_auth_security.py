import logging
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.security import (
    LoginRateLimiter,
    PerEmailRateLimiter,
    PublicIpRateLimiter,
    global_login_limiter,
    login_rate_limiter,
    per_email_login_limiter,
    public_rate_limiter,
)
from app.models.refresh_token import RefreshToken


def _clear_limiters() -> None:
    login_rate_limiter.clear()
    per_email_login_limiter.clear()
    global_login_limiter.clear()
    public_rate_limiter.clear()


def _patch_settings(monkeypatch, **overrides) -> Settings:
    base = get_settings()
    patched = Settings(**{**base.model_dump(), **overrides})
    monkeypatch.setattr("app.core.config.get_settings", lambda: patched)
    monkeypatch.setattr("app.api.routes.auth.get_settings", lambda: patched)
    monkeypatch.setattr("app.main.get_settings", lambda: patched)
    return patched


def test_spoofed_xff_does_not_bypass_per_email_limit(
    client: TestClient, monkeypatch
) -> None:
    _clear_limiters()
    email = f"bf-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "BF User"},
    )
    assert r.status_code == 201

    # 1. Spoofing X-Forwarded-For from the same client host does NOT bypass the 5-per-IP limit
    for i in range(5):
        resp = client.post(
            "/auth/login",
            headers={"X-Forwarded-For": f"10.0.0.{i + 1}"},
            json={"email": email, "password": "WrongPassword999"},
        )
        assert resp.status_code == 401
    blocked_same_host = client.post(
        "/auth/login",
        headers={"X-Forwarded-For": "10.0.0.99"},
        json={"email": email, "password": "WrongPassword999"},
    )
    assert blocked_same_host.status_code == 429
    assert "retry-after" in blocked_same_host.headers

    # 2. Even across distinct real client hosts, 10 failures for the same email (case-insensitive)
    #    blocks the 11th attempt.
    _clear_limiters()
    monkeypatch.setattr(
        "app.api.routes.auth.client_ip",
        lambda req: req.headers.get("X-Real-Test-IP", "198.51.100.1"),
    )
    for i in range(10):
        resp = client.post(
            "/auth/login",
            headers={
                "X-Forwarded-For": f"10.0.0.{i + 1}",
                "X-Real-Test-IP": f"203.0.113.{i + 1}",
            },
            json={"email": email.upper() if i % 2 else email, "password": "WrongPassword999"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/auth/login",
        headers={
            "X-Forwarded-For": "198.51.100.77",
            "X-Real-Test-IP": "203.0.113.250",
        },
        json={"email": email.upper(), "password": "WrongPassword999"},
    )
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers

    # Clear and verify successful login clears per-email counter
    _clear_limiters()
    for i in range(4):
        client.post(
            "/auth/login",
            headers={"X-Forwarded-For": f"10.1.0.{i}"},
            json={"email": email, "password": "WrongPassword999"},
        )
    ok = client.post(
        "/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert ok.status_code == 200
    assert not per_email_login_limiter.is_blocked(email)
    _clear_limiters()


def test_global_login_failure_cap_300_per_minute(client: TestClient) -> None:
    _clear_limiters()
    for i in range(300):
        global_login_limiter.record_failure()
    resp = client.post(
        "/auth/login",
        json={"email": f"cap-{uuid.uuid4().hex[:6]}@example.com", "password": "Wrong"},
    )
    assert resp.status_code == 429
    assert "retry-after" in resp.headers
    _clear_limiters()


def test_rate_limiters_bound_memory_to_10000_keys() -> None:
    l1 = LoginRateLimiter(max_attempts=5, window_seconds=900, max_keys=10_000)
    l2 = PerEmailRateLimiter(max_attempts=10, window_seconds=900, max_keys=10_000)
    l3 = PublicIpRateLimiter(max_requests=20, window_seconds=900, max_keys=10_000)

    for i in range(20_000):
        l1.record_failure(f"u{i}@example.com", f"1.2.{i // 256}.{i % 256}")
        l2.record_failure(f"u{i}@example.com")
        l3.allow(f"10.{i // 65536}.{(i // 256) % 256}.{i % 256}")

    assert l1.size <= 10_000
    assert l2.size <= 10_000
    assert l3.size <= 10_000


def test_public_limiter_still_limits_20_per_client_host(client: TestClient) -> None:
    _clear_limiters()
    for i in range(20):
        r = client.get(
            "/public/acceptance/nonexistent-tok",
            headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},
        )
        assert r.status_code == 404
    blocked = client.get(
        "/public/acceptance/nonexistent-tok",
        headers={"X-Forwarded-For": "203.0.113.250"},
    )
    assert blocked.status_code == 429
    _clear_limiters()


def test_refresh_grace_period_within_15s_allows_both_tabs(client: TestClient) -> None:
    _clear_limiters()
    email = f"grace-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Grace User"},
    )
    t0 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()["refresh_token"]

    # Tab 1 rotates t0 -> t1
    r1 = client.post("/auth/refresh", json={"refresh_token": t0})
    assert r1.status_code == 200
    t1 = r1.json()["refresh_token"]

    # Tab 2 presents t0 within 15s grace -> succeeds with t2
    r2 = client.post("/auth/refresh", json={"refresh_token": t0})
    assert r2.status_code == 200
    t2 = r2.json()["refresh_token"]
    assert t2 != t1

    # Both t1 and t2 work
    assert client.post("/auth/refresh", json={"refresh_token": t1}).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": t2}).status_code == 200


def test_refresh_after_15s_and_logout_revoke_all_tokens(
    client: TestClient, db_session: Session
) -> None:
    _clear_limiters()
    email = f"nograce-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "NoGrace"},
    )
    t0 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()["refresh_token"]
    t1 = client.post("/auth/refresh", json={"refresh_token": t0}).json()["refresh_token"]

    # Freeze t0.revoked_at 20s in the past via SQL
    from app.core.security import hash_refresh_token

    db_session.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(t0))
        .values(revoked_at=datetime.now(timezone.utc) - timedelta(seconds=20))
    )
    db_session.commit()

    # Presenting t0 after 15s -> 401 and revokes t1
    reuse = client.post("/auth/refresh", json={"refresh_token": t0})
    assert reuse.status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": t1}).status_code == 401

    # Logout-revoked token never gets grace
    t_log = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()["refresh_token"]
    assert client.post("/auth/logout", json={"refresh_token": t_log}).status_code == 204
    assert client.post("/auth/refresh", json={"refresh_token": t_log}).status_code == 401


def test_change_password_success_validation_and_session_revocation(
    client: TestClient,
) -> None:
    _clear_limiters()
    email = f"chpw-{uuid.uuid4().hex[:8]}@example.com"
    local_part = email.split("@")[0]
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "PW User"},
    )
    s1 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()
    s2 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()
    h = {"Authorization": f"Bearer {s1['access_token']}"}

    # Wrong current password -> 401
    bad = client.post(
        "/auth/change-password",
        headers=h,
        json={"current_password": "WrongPass123!", "new_password": "NewStrongPass999!"},
    )
    assert bad.status_code == 401

    # Same password -> 422
    same = client.post(
        "/auth/change-password",
        headers=h,
        json={"current_password": "StrongPass123!", "new_password": "StrongPass123!"},
    )
    assert same.status_code == 422

    # Weak / contains email local part -> 422
    weak = client.post(
        "/auth/change-password",
        headers=h,
        json={"current_password": "StrongPass123!", "new_password": "short"},
    )
    assert weak.status_code == 422
    has_email = client.post(
        "/auth/change-password",
        headers=h,
        json={"current_password": "StrongPass123!", "new_password": f"My{local_part}999!"},
    )
    assert has_email.status_code == 422

    # Success -> returns fresh pair, revokes s1 & s2 refresh tokens
    ok = client.post(
        "/auth/change-password",
        headers=h,
        json={"current_password": "StrongPass123!", "new_password": "BrandNewPass456!"},
    )
    assert ok.status_code == 200
    new_toks = ok.json()
    assert "access_token" in new_toks and "refresh_token" in new_toks

    # Fresh token works BEFORE reuse detection is triggered by revoked s1/s2
    assert (
        client.post(
            "/auth/refresh", json={"refresh_token": new_toks["refresh_token"]}
        ).status_code
        == 200
    )
    assert (
        client.post("/auth/refresh", json={"refresh_token": s1["refresh_token"]}).status_code
        == 401
    )
    assert (
        client.post("/auth/refresh", json={"refresh_token": s2["refresh_token"]}).status_code
        == 401
    )


def test_reset_password_cli_script(
    client: TestClient, db_session: Session, monkeypatch, capsys
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from contextlib import nullcontext
    from scripts import reset_password

    monkeypatch.setattr(
        reset_password, "get_session_factory", lambda: (lambda: nullcontext(db_session))
    )

    email = f"cli-{uuid.uuid4().hex[:8]}@example.com"
    client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "CLI User"},
    )
    rt = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    ).json()["refresh_token"]

    # Unknown email refused
    rc_unk = reset_password.main(["--email", "nobody@example.com"])
    assert rc_unk != 0

    # Valid reset via monkeypatched getpass
    pw_iter = iter(["ResetStrongPass789!", "ResetStrongPass789!"])
    monkeypatch.setattr(reset_password.getpass, "getpass", lambda _prompt="": next(pw_iter))
    rc_ok = reset_password.main(["--email", email])
    assert rc_ok == 0
    out = capsys.readouterr().out
    assert "password reset" in out.lower()
    assert "ResetStrongPass789!" not in out

    # Old refresh token revoked, new password works
    assert client.post("/auth/refresh", json={"refresh_token": rt}).status_code == 401
    assert (
        client.post(
            "/auth/login", json={"email": email, "password": "ResetStrongPass789!"}
        ).status_code
        == 200
    )


def test_registration_invite_mode_and_open_mode(
    client: TestClient, monkeypatch, caplog
) -> None:
    _clear_limiters()
    # Default in test/e2e/development is open
    assert Settings(APP_ENV="development").effective_registration_mode == "open"
    assert Settings(APP_ENV="test").effective_registration_mode == "open"
    assert Settings(APP_ENV="e2e").effective_registration_mode == "open"
    assert Settings(APP_ENV="production").effective_registration_mode == "invite"

    # Production validation: invite requires >=12 char code
    with pytest.raises(RuntimeError, match="REGISTRATION_INVITE_CODE"):
        validate_production_settings(
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql+psycopg://u:p@h/db",
                JWT_SECRET="a" * 40,
                TICK_SECRET="b" * 40,
                CORS_ORIGINS="https://web.example.com",
                APP_BASE_URL="https://web.example.com",
                STORAGE_BACKEND="s3",
                REGISTRATION_MODE="invite",
                REGISTRATION_INVITE_CODE="short",
            )
        )

    # Open mode in production logs loud warning
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        validate_production_settings(
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql+psycopg://u:p@h/db",
                JWT_SECRET="a" * 40,
                TICK_SECRET="b" * 40,
                CORS_ORIGINS="https://web.example.com",
                APP_BASE_URL="https://web.example.com",
                STORAGE_BACKEND="s3",
                REGISTRATION_MODE="open",
            )
        )

    # Invite mode endpoints
    _patch_settings(
        monkeypatch,
        REGISTRATION_MODE="invite",
        REGISTRATION_INVITE_CODE="ValidInviteCode1234",
    )
    info = client.get("/auth/registration-info")
    assert info.status_code == 200
    assert info.json() == {"invite_required": True}

    miss = client.post(
        "/auth/register",
        json={"email": f"inv1-{uuid.uuid4().hex[:6]}@example.com", "password": "StrongPass123!"},
    )
    assert miss.status_code == 403
    assert miss.json()["detail"] == "Registration is by invitation only"

    wrong = client.post(
        "/auth/register",
        json={
            "email": f"inv2-{uuid.uuid4().hex[:6]}@example.com",
            "password": "StrongPass123!",
            "invite_code": "WrongCode",
        },
    )
    assert wrong.status_code == 403
    assert wrong.json()["detail"] == "Registration is by invitation only"

    ok = client.post(
        "/auth/register",
        json={
            "email": f"inv3-{uuid.uuid4().hex[:6]}@example.com",
            "password": "StrongPass123!",
            "invite_code": "ValidInviteCode1234",
        },
    )
    assert ok.status_code == 201

    # Open mode ignores invite_code
    _patch_settings(monkeypatch, REGISTRATION_MODE="open", REGISTRATION_INVITE_CODE="")
    info_open = client.get("/auth/registration-info")
    assert info_open.status_code == 200
    assert info_open.json() == {"invite_required": False}
    ok_open = client.post(
        "/auth/register",
        json={
            "email": f"open-{uuid.uuid4().hex[:6]}@example.com",
            "password": "StrongPass123!",
            "invite_code": "AnythingIgnored",
        },
    )
    assert ok_open.status_code == 201


def test_health_db_requires_tick_secret_in_production(
    client: TestClient, monkeypatch
) -> None:
    _patch_settings(
        monkeypatch,
        APP_ENV="production",
        TICK_SECRET="t" * 40,
    )
    assert client.get("/health/db").status_code == 404
    assert (
        client.get("/health/db", headers={"X-Tick-Secret": "wrong"}).status_code == 404
    )
    assert (
        client.get("/health/db", headers={"X-Tick-Secret": "t" * 40}).status_code == 200
    )

    _patch_settings(monkeypatch, APP_ENV="test")
    assert client.get("/health/db").status_code == 200
