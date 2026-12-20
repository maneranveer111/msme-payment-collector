import hmac
import time

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.session import get_db
from app.jobs.runner import process_due_jobs
from app.jobs.scheduler import schedule_due_work
from app.models.reminder import Job

router = APIRouter(tags=["internal"])


def run_tick_with_session(db: Session) -> dict[str, int]:
    """Run schedule_due_work + process_due_jobs using the provided session's bind."""
    start = time.monotonic()
    sched_res = schedule_due_work(db)
    db.commit()

    bind = db.get_bind()
    factory = sessionmaker(bind=bind, autoflush=False, autocommit=False)
    job_res = process_due_jobs(factory, time_budget_seconds=20.0, max_jobs=25)

    remaining_queued = int(
        db.execute(
            select(func.count(Job.id)).where(Job.status == "queued")
        ).scalar_one()
    )
    elapsed_ms = int((time.monotonic() - start) * 1000)
    return {
        "scheduled": sched_res["scheduled"],
        "processed": job_res["processed"],
        "succeeded": job_res["succeeded"],
        "failed": job_res["failed"],
        "dead": job_res["dead"],
        "remaining_queued": remaining_queued,
        "elapsed_ms": elapsed_ms,
    }


@router.post("/internal/tick")
def internal_tick(
    x_tick_secret: str | None = Header(default=None, alias="X-Tick-Secret"),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Run one daily scheduler + job batch tick.

    Intended for one daily external call (e.g. 09:00 IST) with X-Tick-Secret;
    do not poll every few minutes because that keeps Neon awake.
    """
    settings = get_settings()
    if (
        not settings.TICK_SECRET
        or not x_tick_secret
        or not hmac.compare_digest(x_tick_secret, settings.TICK_SECRET)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

    return run_tick_with_session(db)
