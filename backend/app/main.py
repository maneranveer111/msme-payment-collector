from fastapi import FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import get_session_factory

app = FastAPI(title="MSME Payment Collector", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check that never touches the database."""
    return {"status": "ok"}


@app.get("/health/db")
def health_db() -> dict[str, str]:
    """Readiness check that verifies database connectivity."""
    try:
        session_factory = get_session_factory()
        with session_factory() as db:
            db.execute(text("SELECT 1"))
    except (SQLAlchemyError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc
    return {"status": "ok", "database": "ok"}
