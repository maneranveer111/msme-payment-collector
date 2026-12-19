from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import get_engine
from app.main import app


def test_health_works_without_database(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    get_engine.cache_clear()

    def fail_if_called():
        raise AssertionError("GET /health must never touch the database")

    monkeypatch.setattr("app.db.session.get_engine", fail_if_called)

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_db_returns_503_when_unconfigured(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    get_engine.cache_clear()

    client = TestClient(app)
    response = client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
