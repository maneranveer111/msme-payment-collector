import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes.acceptance import router as acceptance_router
from app.api.routes.acknowledgements import router as acknowledgements_router
from app.api.routes.auth import router as auth_router
from app.api.routes.businesses import router as businesses_router
from app.api.routes.buyers import router as buyers_router
from app.api.routes.claims import router as claims_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.disputes import router as disputes_router
from app.api.routes.documents import router as documents_router
from app.api.routes.internal import router as internal_router
from app.api.routes.internal import run_tick_with_session
from app.api.routes.invoice_import import router as invoice_import_router
from app.api.routes.invoices import router as invoices_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.payments import router as payments_router
from app.api.routes.promises import router as promises_router
from app.api.routes.rates import router as rates_router
from app.api.routes.reminders import router as reminders_router
from app.api.routes.statements import router as statements_router
from app.api.routes.unsubscribe import router as unsubscribe_router
from app.core.config import get_settings
from app.core.email import validate_email_config
from app.core.storage import validate_storage_config
from app.db.session import get_session_factory
from app.jobs.handlers import register_all_handlers
from app.jobs.scheduler import in_process_scheduler

logger = logging.getLogger("msme.scheduler")

settings = get_settings()


async def _scheduler_loop() -> None:
    await in_process_scheduler.run_loop(get_session_factory())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_storage_config()
    validate_email_config()
    register_all_handlers()
    task: asyncio.Task | None = None
    if get_settings().is_scheduler_enabled:
        task = asyncio.create_task(_scheduler_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="MSME Payment Collector", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(businesses_router)
app.include_router(buyers_router)
app.include_router(rates_router)
app.include_router(invoice_import_router)
app.include_router(invoices_router)
app.include_router(acceptance_router)
app.include_router(documents_router)
app.include_router(disputes_router)
app.include_router(payments_router)
app.include_router(statements_router)
app.include_router(reminders_router)
app.include_router(promises_router)
app.include_router(notifications_router)
app.include_router(acknowledgements_router)
app.include_router(claims_router)
app.include_router(dashboard_router)
app.include_router(internal_router)
app.include_router(unsubscribe_router)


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
