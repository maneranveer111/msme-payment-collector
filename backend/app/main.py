import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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
from app.api.routes.invoice_import import router as invoice_import_router
from app.api.routes.invoices import router as invoices_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.payments import ConflictDetailError, router as payments_router
from app.api.routes.promises import router as promises_router
from app.api.routes.rates import router as rates_router
from app.api.routes.reminders import router as reminders_router
from app.api.routes.statements import router as statements_router
from app.api.routes.unsubscribe import router as unsubscribe_router
from app.core.config import get_settings, validate_db_schema, validate_production_settings
from app.core.email import validate_email_config
from app.core.storage import validate_storage_config
from app.db.session import get_session_factory
from app.jobs.handlers import register_all_handlers
from app.jobs.scheduler import in_process_scheduler

logger = logging.getLogger("msme.app")

_MAX_GLOBAL_BODY_BYTES = 6 * 1024 * 1024
_NO_STORE_PREFIXES = (
    "/auth/",
    "/businesses/",
    "/me",
    "/notifications",
    "/public/",
)


async def _scheduler_loop() -> None:
    await in_process_scheduler.run_loop(get_session_factory())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_db_schema()
    validate_production_settings()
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


def create_app(*, app_env: str | None = None) -> FastAPI:
    cfg = get_settings()
    effective_env = (app_env if app_env is not None else cfg.APP_ENV).strip().lower()
    is_prod = effective_env == "production"

    application = FastAPI(
        title="MSME Payment Collector",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    @application.middleware("http")
    async def security_and_size_middleware(request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > _MAX_GLOBAL_BODY_BYTES:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={"detail": "Request body too large"},
                    )
            except ValueError:
                pass

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        if is_prod:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"

        path = request.url.path
        if any(path == p or path.startswith(p) for p in _NO_STORE_PREFIXES):
            response.headers["Cache-Control"] = "no-store"

        return response

    @application.exception_handler(ConflictDetailError)
    async def conflict_detail_exception_handler(
        _request: Request, exc: ConflictDetailError
    ):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": exc.detail,
                "code": exc.code,
                "max_allowed": str(exc.max_allowed),
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.error(
            "Unhandled exception on %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )

    application.include_router(auth_router)
    application.include_router(businesses_router)
    application.include_router(buyers_router)
    application.include_router(rates_router)
    application.include_router(invoice_import_router)
    application.include_router(invoices_router)
    application.include_router(acceptance_router)
    application.include_router(documents_router)
    application.include_router(disputes_router)
    application.include_router(payments_router)
    application.include_router(statements_router)
    application.include_router(reminders_router)
    application.include_router(promises_router)
    application.include_router(notifications_router)
    application.include_router(acknowledgements_router)
    application.include_router(claims_router)
    application.include_router(dashboard_router)
    application.include_router(internal_router)
    application.include_router(unsubscribe_router)

    @application.get("/health")
    def health() -> dict[str, str]:
        """Liveness check that never touches the database."""
        return {"status": "ok"}

    @application.get("/health/db")
    def health_db(
        x_tick_secret: str | None = Header(default=None, alias="X-Tick-Secret"),
    ) -> dict[str, str]:
        """Readiness check that verifies database connectivity."""
        settings = get_settings()
        if settings.APP_ENV.lower() == "production":
            if (
                not settings.TICK_SECRET
                or not x_tick_secret
                or not hmac.compare_digest(x_tick_secret, settings.TICK_SECRET)
            ):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Not found",
                )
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

    return application


app = create_app()
