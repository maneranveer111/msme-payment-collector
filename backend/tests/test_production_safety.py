import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, validate_production_settings
from app.db.session import get_db
from app.main import create_app


def _valid_prod_settings(**overrides) -> Settings:
    data = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql://user:pass@db.example.com/app",
        "JWT_SECRET": "a" * 40,
        "TICK_SECRET": "b" * 40,
        "CORS_ORIGINS": "https://app.example.com",
        "STORAGE_BACKEND": "s3",
        "APP_BASE_URL": "https://app.example.com",
        "EMAIL_PROVIDER": "console",
        "REGISTRATION_MODE": "invite",
        "REGISTRATION_INVITE_CODE": "prod-invite-code-123456",
    }
    data.update(overrides)
    return Settings(**data)


def test_validate_production_settings_valid():
    validate_production_settings(_valid_prod_settings())


@pytest.mark.parametrize(
    "overrides,expected_substr",
    [
        ({"JWT_SECRET": "short-secret-value"}, "JWT_SECRET"),
        ({"TICK_SECRET": ""}, "TICK_SECRET"),
        ({"CORS_ORIGINS": ""}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": "*"}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": "http://localhost:5173"}, "CORS_ORIGINS"),
        ({"STORAGE_BACKEND": "local"}, "STORAGE_BACKEND"),
        ({"DATABASE_URL": ""}, "DATABASE_URL"),
        ({"APP_BASE_URL": "http://127.0.0.1:5173"}, "APP_BASE_URL"),
    ],
)
def test_validate_production_settings_rejections_and_no_secret_leak(
    overrides, expected_substr
):
    cfg = _valid_prod_settings(**overrides)
    with pytest.raises(RuntimeError) as exc_info:
        validate_production_settings(cfg)
    msg = str(exc_info.value)
    assert expected_substr in msg
    assert "a" * 40 not in msg
    assert "b" * 40 not in msg
    assert "short-secret-value" not in msg


def test_docs_disabled_in_production_and_enabled_in_dev():
    prod_app = create_app(app_env="production")
    prod_client = TestClient(prod_app)
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404

    dev_app = create_app(app_env="development")
    dev_client = TestClient(dev_app)
    assert dev_client.get("/docs").status_code == 200
    assert dev_client.get("/openapi.json").status_code == 200


def test_security_headers_on_normal_error_and_public_responses(db_session):
    prod_app = create_app(app_env="production")
    prod_app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(prod_app, raise_server_exceptions=False)

    # Normal response
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.headers["x-content-type-options"] == "nosniff"
    assert r_health.headers["referrer-policy"] == "no-referrer"
    assert r_health.headers["x-frame-options"] == "DENY"
    assert "camera=()" in r_health.headers["permissions-policy"]
    assert r_health.headers["strict-transport-security"] == "max-age=31536000"

    # Error response (401/403/404) on /me and unknown route
    r_me = client.get("/me")
    assert r_me.status_code in (401, 403)
    assert r_me.headers["x-content-type-options"] == "nosniff"
    assert r_me.headers["cache-control"] == "no-store"

    # Public response (/public/unsubscribe/...)
    r_pub = client.get("/public/unsubscribe/nonexistent-token")
    assert r_pub.headers["x-content-type-options"] == "nosniff"
    assert r_pub.headers["cache-control"] == "no-store"


def test_global_request_size_guard_413():
    app = create_app(app_env="development")
    client = TestClient(app)
    res = client.post(
        "/auth/login",
        headers={"Content-Length": str(7 * 1024 * 1024)},
        content=b"{}",
    )
    assert res.status_code == 413


def test_unhandled_exception_returns_generic_500_without_stacktrace():
    app = create_app(app_env="development")

    @app.get("/_test_boom")
    def _boom():
        raise RuntimeError("secret_db_token_123")

    client = TestClient(app, raise_server_exceptions=False)
    res = client.get("/_test_boom")
    assert res.status_code == 500
    assert res.json() == {"detail": "Internal server error"}
    assert "secret_db_token_123" not in res.text
    assert "Traceback" not in res.text
