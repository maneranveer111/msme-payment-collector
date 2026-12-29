import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import login_rate_limiter


def _unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _register_and_login(
    client: TestClient,
    email: str | None = None,
    password: str = "StrongPass123!",
    full_name: str = "Test User",
) -> tuple[str, dict]:
    email = email or _unique_email()
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return email, login.json()


def _auth_headers(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _assert_no_secrets_in_text(body_text: str) -> None:
    for forbidden in ("password_hash", "token_hash", "$argon2"):
        assert forbidden not in body_text


def _create_business(client: TestClient, tokens: dict, name: str = "Ramesh Engineering") -> dict:
    res = client.post(
        "/businesses",
        headers=_auth_headers(tokens),
        json={
            "name": name,
            "udyam_number": "UDYAM-GJ-01-0012345",
            "udyam_date": "2024-05-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_register_success_and_no_secrets_returned(client: TestClient) -> None:
    email = f"MixedCase-{uuid.uuid4().hex[:6]}@Example.COM"
    res = client.post(
        "/auth/register",
        json={"email": email, "password": "ValidPassword123", "full_name": "Ramesh"},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == email.lower()
    assert data["full_name"] == "Ramesh"
    assert "id" in data
    _assert_no_secrets_in_text(res.text)


def test_register_duplicate_case_insensitive_rejected(client: TestClient) -> None:
    email = f"DupCase-{uuid.uuid4().hex[:6]}@Example.COM"
    first = client.post(
        "/auth/register",
        json={"email": email, "password": "ValidPassword123", "full_name": "First"},
    )
    assert first.status_code == 201

    dup = client.post(
        "/auth/register",
        json={"email": email.lower(), "password": "ValidPassword123", "full_name": "Second"},
    )
    assert dup.status_code == 409


def test_register_short_password_rejected(client: TestClient) -> None:
    short = client.post(
        "/auth/register",
        json={"email": _unique_email(), "password": "short", "full_name": "Short"},
    )
    assert short.status_code == 422


def test_login_success_and_generic_error_text(client: TestClient) -> None:
    login_rate_limiter.clear()
    email = _unique_email("login")
    client.post(
        "/auth/register",
        json={"email": email, "password": "CorrectPassword123", "full_name": "Login User"},
    )

    ok = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectPassword123"},
    )
    assert ok.status_code == 200
    assert "access_token" in ok.json()
    assert "refresh_token" in ok.json()
    _assert_no_secrets_in_text(ok.text)

    unknown = client.post(
        "/auth/login",
        json={"email": _unique_email("unknown"), "password": "WrongPassword123"},
    )
    wrong_pw = client.post(
        "/auth/login",
        json={"email": email, "password": "WrongPassword123"},
    )
    assert unknown.status_code == 401
    assert wrong_pw.status_code == 401
    assert unknown.json()["detail"] == wrong_pw.json()["detail"]
    login_rate_limiter.clear()


def test_login_rate_limit_after_5_failures(client: TestClient) -> None:
    login_rate_limiter.clear()
    email = _unique_email("ratelimit")
    client.post(
        "/auth/register",
        json={"email": email, "password": "CorrectPassword123", "full_name": "RL User"},
    )

    for _ in range(5):
        r = client.post(
            "/auth/login", json={"email": email, "password": "WrongPassword123"}
        )
        assert r.status_code == 401

    blocked = client.post(
        "/auth/login", json={"email": email, "password": "CorrectPassword123"}
    )
    assert blocked.status_code == 429
    login_rate_limiter.clear()


def test_refresh_rotation_and_reuse_detection(client: TestClient, monkeypatch) -> None:
    email, tokens1 = _register_and_login(client)
    login2 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert login2.status_code == 200
    other_refresh = login2.json()["refresh_token"]

    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": tokens1["refresh_token"]}
    )
    assert refreshed.status_code == 200
    tokens_new = refreshed.json()
    assert tokens_new["refresh_token"] != tokens1["refresh_token"]
    _assert_no_secrets_in_text(refreshed.text)

    # Past the 15s grace window, reuse triggers full revocation
    from app.core.config import get_settings

    monkeypatch.setattr(
        "app.api.routes.auth.get_settings",
        lambda: get_settings().model_copy(update={"REFRESH_REUSE_GRACE_SECONDS": 0}),
    )

    reused = client.post(
        "/auth/refresh", json={"refresh_token": tokens1["refresh_token"]}
    )
    assert reused.status_code == 401

    other_after_reuse = client.post(
        "/auth/refresh", json={"refresh_token": other_refresh}
    )
    assert other_after_reuse.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    _, tokens = _register_and_login(client)
    out = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert out.status_code == 204

    after_logout = client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert after_logout.status_code == 401


def test_access_token_expiry_enforced(client: TestClient) -> None:
    _, tokens = _register_and_login(client)
    me = client.get("/me", headers=_auth_headers(tokens))
    assert me.status_code == 200
    user_id = me.json()["id"]
    _assert_no_secrets_in_text(me.text)

    settings = get_settings()
    expired_payload = {
        "sub": user_id,
        "iat": datetime.now(timezone.utc) - timedelta(minutes=10),
        "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        "jti": str(uuid.uuid4()),
    }
    expired_token = jwt.encode(
        expired_payload, settings.JWT_SECRET, algorithm="HS256"
    )
    res = client.get("/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401


def test_business_creation_creates_owner_membership_and_audit_row(
    client: TestClient, db_session: Session
) -> None:
    _, owner_tokens = _register_and_login(client, full_name="Owner A")
    biz_a = _create_business(client, owner_tokens, "Ramesh Engineering")
    biz_a_id = biz_a["id"]
    assert biz_a["role"] == "owner"

    me_res = client.get("/me", headers=_auth_headers(owner_tokens))
    assert me_res.status_code == 200
    assert any(
        m["business_id"] == biz_a_id and m["role"] == "owner"
        for m in me_res.json()["memberships"]
    )

    actions = [
        row[0]
        for row in db_session.execute(
            text("SELECT action FROM audit_log WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_a_id)},
        ).all()
    ]
    assert "business.created" in actions


def test_tenant_isolation_between_businesses(client: TestClient) -> None:
    _, owner_a_tokens = _register_and_login(client, full_name="Owner A")
    _, owner_b_tokens = _register_and_login(client, full_name="Owner B")
    biz_a_id = _create_business(client, owner_a_tokens, "Alpha Works")["id"]
    biz_b_id = _create_business(client, owner_b_tokens, "Beta Works")["id"]

    buyer_a = client.post(
        f"/businesses/{biz_a_id}/buyers",
        headers=_auth_headers(owner_a_tokens),
        json={"name": "Alpha Buyer"},
    )
    assert buyer_a.status_code == 201
    buyer_a_id = buyer_a.json()["id"]

    assert (
        client.get(
            f"/businesses/{biz_a_id}", headers=_auth_headers(owner_b_tokens)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/businesses/{biz_a_id}/buyers", headers=_auth_headers(owner_b_tokens)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/businesses/{biz_a_id}/buyers/{buyer_a_id}",
            headers=_auth_headers(owner_b_tokens),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/businesses/{biz_a_id}/buyers",
            headers=_auth_headers(owner_b_tokens),
            json={"name": "Intruder Buyer"},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/businesses/{biz_b_id}/buyers/{buyer_a_id}",
            headers=_auth_headers(owner_b_tokens),
        ).status_code
        == 404
    )


def test_role_permissions_for_members_business_and_buyers(client: TestClient) -> None:
    _, owner_tokens = _register_and_login(client, full_name="Owner")
    staff_email, staff_tokens = _register_and_login(client, full_name="Staff")
    acct_email, acct_tokens = _register_and_login(client, full_name="Accountant")
    extra_email, _ = _register_and_login(client, full_name="Extra")

    biz_id = _create_business(client, owner_tokens)["id"]
    owner_id = client.get("/me", headers=_auth_headers(owner_tokens)).json()["id"]

    # Unregistered email -> 404
    assert (
        client.post(
            f"/businesses/{biz_id}/members",
            headers=_auth_headers(owner_tokens),
            json={"email": "nobody@example.com", "role": "staff"},
        ).status_code
        == 404
    )

    add_staff = client.post(
        f"/businesses/{biz_id}/members",
        headers=_auth_headers(owner_tokens),
        json={"email": staff_email, "role": "staff"},
    )
    assert add_staff.status_code == 201
    staff_id = add_staff.json()["user_id"]

    add_acct = client.post(
        f"/businesses/{biz_id}/members",
        headers=_auth_headers(owner_tokens),
        json={"email": acct_email, "role": "accountant"},
    )
    assert add_acct.status_code == 201

    # Staff cannot PATCH business or add/remove members
    assert (
        client.patch(
            f"/businesses/{biz_id}",
            headers=_auth_headers(staff_tokens),
            json={"name": "Hijacked"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/businesses/{biz_id}/members",
            headers=_auth_headers(staff_tokens),
            json={"email": extra_email, "role": "staff"},
        ).status_code
        == 403
    )

    # Accountant cannot add/remove members, can create/update buyers, cannot archive buyer
    assert (
        client.post(
            f"/businesses/{biz_id}/members",
            headers=_auth_headers(acct_tokens),
            json={"email": extra_email, "role": "staff"},
        ).status_code
        == 403
    )
    buyer_res = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_auth_headers(acct_tokens),
        json={"name": "ABC Industries"},
    )
    assert buyer_res.status_code == 201
    buyer_id = buyer_res.json()["id"]

    assert (
        client.patch(
            f"/businesses/{biz_id}/buyers/{buyer_id}",
            headers=_auth_headers(acct_tokens),
            json={"notes": "Updated by accountant"},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/businesses/{biz_id}/buyers/{buyer_id}",
            headers=_auth_headers(acct_tokens),
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/businesses/{biz_id}/buyers/{buyer_id}",
            headers=_auth_headers(staff_tokens),
        ).status_code
        == 403
    )

    # Owner can PATCH business, remove staff, and cannot remove last owner
    assert (
        client.patch(
            f"/businesses/{biz_id}",
            headers=_auth_headers(owner_tokens),
            json={"name": "Ramesh Engineering Pvt Ltd"},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/businesses/{biz_id}/members/{owner_id}",
            headers=_auth_headers(owner_tokens),
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/businesses/{biz_id}/members/{staff_id}",
            headers=_auth_headers(owner_tokens),
        ).status_code
        == 204
    )


def test_gstin_validation_and_per_business_uniqueness(client: TestClient) -> None:
    _, owner_a_tokens = _register_and_login(client, full_name="Owner A")
    _, owner_b_tokens = _register_and_login(client, full_name="Owner B")
    biz_a_id = _create_business(client, owner_a_tokens, "Biz A")["id"]
    biz_b_id = _create_business(client, owner_b_tokens, "Biz B")["id"]

    gstin = "24ABCDE1234F1Z5"
    created = client.post(
        f"/businesses/{biz_a_id}/buyers",
        headers=_auth_headers(owner_a_tokens),
        json={"name": "ABC Industries", "gstin": gstin.lower()},
    )
    assert created.status_code == 201
    assert created.json()["gstin"] == gstin

    dup = client.post(
        f"/businesses/{biz_a_id}/buyers",
        headers=_auth_headers(owner_a_tokens),
        json={"name": "ABC Dup", "gstin": gstin},
    )
    assert dup.status_code == 409

    bad = client.post(
        f"/businesses/{biz_a_id}/buyers",
        headers=_auth_headers(owner_a_tokens),
        json={"name": "Bad GSTIN", "gstin": "INVALID123"},
    )
    assert bad.status_code == 422

    same_in_other_biz = client.post(
        f"/businesses/{biz_b_id}/buyers",
        headers=_auth_headers(owner_b_tokens),
        json={"name": "ABC in B", "gstin": gstin},
    )
    assert same_in_other_biz.status_code == 201


def test_archived_buyer_hidden_unless_include_archived(client: TestClient) -> None:
    _, owner_tokens = _register_and_login(client, full_name="Owner")
    biz_id = _create_business(client, owner_tokens)["id"]
    buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_auth_headers(owner_tokens),
        json={"name": "Archive Me"},
    ).json()["id"]

    arch = client.delete(
        f"/businesses/{biz_id}/buyers/{buyer_id}",
        headers=_auth_headers(owner_tokens),
    )
    assert arch.status_code == 204

    active_list = client.get(
        f"/businesses/{biz_id}/buyers", headers=_auth_headers(owner_tokens)
    )
    assert active_list.status_code == 200
    assert all(b["id"] != buyer_id for b in active_list.json()["items"])

    with_arch = client.get(
        f"/businesses/{biz_id}/buyers?include_archived=true",
        headers=_auth_headers(owner_tokens),
    )
    assert with_arch.status_code == 200
    assert any(
        b["id"] == buyer_id and b["archived_at"] is not None
        for b in with_arch.json()["items"]
    )


def test_audit_rows_recorded_and_immutable_for_all_actions(
    client: TestClient, db_session: Session
) -> None:
    _, owner_tokens = _register_and_login(client, full_name="Owner")
    staff_email, _ = _register_and_login(client, full_name="Staff")

    biz_id = _create_business(client, owner_tokens)["id"]
    client.patch(
        f"/businesses/{biz_id}",
        headers=_auth_headers(owner_tokens),
        json={"name": "Updated Biz"},
    )
    staff_id = client.post(
        f"/businesses/{biz_id}/members",
        headers=_auth_headers(owner_tokens),
        json={"email": staff_email, "role": "staff"},
    ).json()["user_id"]
    client.delete(
        f"/businesses/{biz_id}/members/{staff_id}",
        headers=_auth_headers(owner_tokens),
    )
    buyer_id = client.post(
        f"/businesses/{biz_id}/buyers",
        headers=_auth_headers(owner_tokens),
        json={"name": "Buyer One"},
    ).json()["id"]
    client.patch(
        f"/businesses/{biz_id}/buyers/{buyer_id}",
        headers=_auth_headers(owner_tokens),
        json={"notes": "Note"},
    )
    client.delete(
        f"/businesses/{biz_id}/buyers/{buyer_id}",
        headers=_auth_headers(owner_tokens),
    )

    actions = {
        row[0]
        for row in db_session.execute(
            text("SELECT action FROM audit_log WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_id)},
        ).all()
    }
    assert {
        "business.created",
        "business.updated",
        "member.added",
        "member.removed",
        "buyer.created",
        "buyer.updated",
        "buyer.archived",
    }.issubset(actions)

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("UPDATE audit_log SET action = 'hacked' WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_id)},
        )
    db_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(
            text("DELETE FROM audit_log WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_id)},
        )
    db_session.rollback()
