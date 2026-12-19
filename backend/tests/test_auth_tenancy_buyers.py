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


def test_register_duplicate_case_insensitive_and_short_password(
    client: TestClient,
) -> None:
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

    dup = client.post(
        "/auth/register",
        json={
            "email": email.lower(),
            "password": "ValidPassword123",
            "full_name": "Ramesh 2",
        },
    )
    assert dup.status_code == 409

    short = client.post(
        "/auth/register",
        json={"email": _unique_email(), "password": "short", "full_name": "Short"},
    )
    assert short.status_code == 422


def test_login_generic_error_and_rate_limit(client: TestClient) -> None:
    login_rate_limiter.clear()
    email = _unique_email("ratelimit")
    client.post(
        "/auth/register",
        json={"email": email, "password": "CorrectPassword123", "full_name": "RL User"},
    )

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

    # 4 more wrong attempts on same email (1st already done above => total 5)
    for _ in range(4):
        r = client.post(
            "/auth/login", json={"email": email, "password": "WrongPassword123"}
        )
        assert r.status_code == 401

    blocked = client.post(
        "/auth/login", json={"email": email, "password": "CorrectPassword123"}
    )
    assert blocked.status_code == 429
    login_rate_limiter.clear()


def test_refresh_rotation_reuse_detection_and_logout(client: TestClient) -> None:
    email, tokens1 = _register_and_login(client)
    _assert_no_secrets_in_text(str(tokens1))

    # Second concurrent session for same user
    login2 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert login2.status_code == 200
    other_refresh = login2.json()["refresh_token"]

    # Rotate tokens1
    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": tokens1["refresh_token"]}
    )
    assert refreshed.status_code == 200
    tokens_new = refreshed.json()
    assert tokens_new["refresh_token"] != tokens1["refresh_token"]

    # Reuse old token -> 401 AND revokes all active refresh tokens for user
    reused = client.post(
        "/auth/refresh", json={"refresh_token": tokens1["refresh_token"]}
    )
    assert reused.status_code == 401

    other_after_reuse = client.post(
        "/auth/refresh", json={"refresh_token": other_refresh}
    )
    assert other_after_reuse.status_code == 401

    # Fresh login + logout revokes
    login3 = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert login3.status_code == 200
    r3 = login3.json()["refresh_token"]

    out = client.post("/auth/logout", json={"refresh_token": r3})
    assert out.status_code == 204

    after_logout = client.post("/auth/refresh", json={"refresh_token": r3})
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


def test_business_creation_tenancy_roles_and_audit(
    client: TestClient, db_session: Session
) -> None:
    _, owner_tokens = _register_and_login(client, full_name="Owner A")
    _, user_b_tokens = _register_and_login(client, full_name="User B")
    staff_email, staff_tokens = _register_and_login(client, full_name="Staff S")
    acct_email, acct_tokens = _register_and_login(client, full_name="Acct A")

    # Create business A
    biz_res = client.post(
        "/businesses",
        headers=_auth_headers(owner_tokens),
        json={
            "name": "Ramesh Engineering",
            "udyam_number": "UDYAM-GJ-01-0012345",
            "udyam_date": "2024-05-01",
            "enterprise_class": "micro",
            "activity": "manufacturing",
        },
    )
    assert biz_res.status_code == 201, biz_res.text
    biz_a = biz_res.json()
    biz_a_id = biz_a["id"]
    assert biz_a["role"] == "owner"

    # /me shows membership
    me_res = client.get("/me", headers=_auth_headers(owner_tokens))
    assert me_res.status_code == 200
    assert any(m["business_id"] == biz_a_id and m["role"] == "owner" for m in me_res.json()["memberships"])

    # Create business B by user B
    biz_b_res = client.post(
        "/businesses",
        headers=_auth_headers(user_b_tokens),
        json={
            "name": "Beta Traders",
            "udyam_number": "",
            "udyam_date": None,
            "enterprise_class": "small",
            "activity": "services",
        },
    )
    assert biz_b_res.status_code == 201
    biz_b_id = biz_b_res.json()["id"]

    # Tenant isolation: user B gets 404 for business A & its buyers
    assert client.get(f"/businesses/{biz_a_id}", headers=_auth_headers(user_b_tokens)).status_code == 404
    assert client.get(f"/businesses/{biz_a_id}/buyers", headers=_auth_headers(user_b_tokens)).status_code == 404
    assert (
        client.post(
            f"/businesses/{biz_a_id}/buyers",
            headers=_auth_headers(user_b_tokens),
            json={"name": "Intruder Buyer"},
        ).status_code
        == 404
    )

    # Owner adds staff and accountant; unregistered email returns 404
    assert (
        client.post(
            f"/businesses/{biz_a_id}/members",
            headers=_auth_headers(owner_tokens),
            json={"email": "nobody@example.com", "role": "staff"},
        ).status_code
        == 404
    )
    add_staff = client.post(
        f"/businesses/{biz_a_id}/members",
        headers=_auth_headers(owner_tokens),
        json={"email": staff_email, "role": "staff"},
    )
    assert add_staff.status_code == 201
    staff_user_id = add_staff.json()["user_id"]

    add_acct = client.post(
        f"/businesses/{biz_a_id}/members",
        headers=_auth_headers(owner_tokens),
        json={"email": acct_email, "role": "accountant"},
    )
    assert add_acct.status_code == 201

    # Role checks: staff cannot PATCH business; accountant cannot add members
    assert (
        client.patch(
            f"/businesses/{biz_a_id}",
            headers=_auth_headers(staff_tokens),
            json={"name": "Hijacked"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/businesses/{biz_a_id}/members",
            headers=_auth_headers(acct_tokens),
            json={"email": _unique_email(), "role": "staff"},
        ).status_code
        == 403
    )

    # Owner can PATCH business
    patch_biz = client.patch(
        f"/businesses/{biz_a_id}",
        headers=_auth_headers(owner_tokens),
        json={"name": "Ramesh Engineering Pvt Ltd"},
    )
    assert patch_biz.status_code == 200
    assert patch_biz.json()["name"] == "Ramesh Engineering Pvt Ltd"

    # Last owner cannot be removed
    owner_id = me_res.json()["id"]
    assert (
        client.delete(
            f"/businesses/{biz_a_id}/members/{owner_id}",
            headers=_auth_headers(owner_tokens),
        ).status_code
        == 400
    )

    # Owner can remove staff
    assert (
        client.delete(
            f"/businesses/{biz_a_id}/members/{staff_user_id}",
            headers=_auth_headers(owner_tokens),
        ).status_code
        == 204
    )

    # Accountant can create & update buyers
    gstin = "24ABCDE1234F1Z5"
    buyer_res = client.post(
        f"/businesses/{biz_a_id}/buyers",
        headers=_auth_headers(acct_tokens),
        json={
            "name": "ABC Industries",
            "gstin": gstin.lower(),
            "ap_email": "ap@abc.example.com",
            "ap_phone": "+919876543210",
            "relationship_sensitive": True,
        },
    )
    assert buyer_res.status_code == 201, buyer_res.text
    buyer_a_id = buyer_res.json()["id"]
    assert buyer_res.json()["gstin"] == gstin

    # Duplicate GSTIN in same business -> 409; invalid GSTIN -> 422
    assert (
        client.post(
            f"/businesses/{biz_a_id}/buyers",
            headers=_auth_headers(acct_tokens),
            json={"name": "ABC Duplicate", "gstin": gstin},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/businesses/{biz_a_id}/buyers",
            headers=_auth_headers(acct_tokens),
            json={"name": "Bad GSTIN", "gstin": "INVALID123"},
        ).status_code
        == 422
    )

    # Same GSTIN allowed in business B
    assert (
        client.post(
            f"/businesses/{biz_b_id}/buyers",
            headers=_auth_headers(user_b_tokens),
            json={"name": "ABC in B", "gstin": gstin},
        ).status_code
        == 201
    )

    # Cross-tenant buyer id via business B's URL -> 404
    assert (
        client.get(
            f"/businesses/{biz_b_id}/buyers/{buyer_a_id}",
            headers=_auth_headers(user_b_tokens),
        ).status_code
        == 404
    )

    # Update buyer
    upd = client.patch(
        f"/businesses/{biz_a_id}/buyers/{buyer_a_id}",
        headers=_auth_headers(acct_tokens),
        json={"notes": "Prefers WhatsApp reminders"},
    )
    assert upd.status_code == 200
    assert upd.json()["notes"] == "Prefers WhatsApp reminders"

    # Accountant cannot archive buyer (owner only)
    assert (
        client.delete(
            f"/businesses/{biz_a_id}/buyers/{buyer_a_id}",
            headers=_auth_headers(acct_tokens),
        ).status_code
        == 403
    )

    # Owner archives buyer -> hidden from default list, visible with include_archived=true
    arch = client.delete(
        f"/businesses/{biz_a_id}/buyers/{buyer_a_id}",
        headers=_auth_headers(owner_tokens),
    )
    assert arch.status_code == 204

    active_list = client.get(
        f"/businesses/{biz_a_id}/buyers", headers=_auth_headers(owner_tokens)
    )
    assert active_list.status_code == 200
    assert all(b["id"] != buyer_a_id for b in active_list.json()["items"])

    with_arch = client.get(
        f"/businesses/{biz_a_id}/buyers?include_archived=true",
        headers=_auth_headers(owner_tokens),
    )
    assert with_arch.status_code == 200
    assert any(b["id"] == buyer_a_id and b["archived_at"] is not None for b in with_arch.json()["items"])

    # Verify audit_log rows exist for every audited action and remain immutable
    actions = {
        row[0]
        for row in db_session.execute(
            text("SELECT action FROM audit_log WHERE business_id = :bid"),
            {"bid": uuid.UUID(biz_a_id)},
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
            {"bid": uuid.UUID(biz_a_id)},
        )
    db_session.rollback()
