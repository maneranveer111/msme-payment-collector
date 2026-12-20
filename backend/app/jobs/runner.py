import logging
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.reminder import Job

logger = logging.getLogger("msme.jobs")

JobHandler = Callable[[Session, dict[str, Any]], dict[str, Any] | None]
JOB_HANDLERS: dict[str, JobHandler] = {}


def register_handler(kind: str, fn: JobHandler) -> None:
    JOB_HANDLERS[kind] = fn


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    business_id: uuid.UUID | None = None,
    run_after: datetime | None = None,
    dedupe_key: str | None = None,
    max_attempts: int = 5,
) -> uuid.UUID:
    """Enqueue a background job; existing dedupe_key is a no-op returning existing id."""
    if dedupe_key is not None:
        existing_id = session.execute(
            select(Job.id).where(Job.dedupe_key == dedupe_key)
        ).scalar_one_or_none()
        if existing_id is not None:
            return existing_id

    job = Job(
        kind=kind,
        business_id=business_id,
        payload=payload or {},
        dedupe_key=dedupe_key,
        run_after=run_after or datetime.now(timezone.utc),
        status="queued",
        attempts=0,
        max_attempts=max_attempts,
    )
    session.add(job)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        if dedupe_key is not None:
            existing_id = session.execute(
                select(Job.id).where(Job.dedupe_key == dedupe_key)
            ).scalar_one()
            return existing_id
        raise
    return job.id


def claim_batch(
    session: Session, limit: int = 10, lease_seconds: int = 300
) -> list[Job]:
    """Claim due or lease-expired jobs using SKIP LOCKED."""
    now = datetime.now(timezone.utc)
    lease_until = now + timedelta(seconds=lease_seconds)

    jobs = (
        session.execute(
            select(Job)
            .where(
                or_(
                    (Job.status == "queued") & (Job.run_after <= now),
                    (Job.status == "running") & (Job.locked_until < now),
                )
            )
            .order_by(Job.run_after.asc(), Job.created_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for job in jobs:
        job.status = "running"
        job.attempts += 1
        job.locked_until = lease_until
        job.updated_at = now
    session.flush()
    return list(jobs)


def complete(job: Job) -> None:
    now = datetime.now(timezone.utc)
    job.status = "succeeded"
    job.locked_until = None
    job.last_error = None
    job.updated_at = now


def fail(job: Job, error: str) -> None:
    now = datetime.now(timezone.utc)
    job.locked_until = None
    job.last_error = error[:500]
    job.updated_at = now
    if job.attempts >= job.max_attempts:
        job.status = "dead"
    else:
        delay = min(60 * (2**job.attempts), 3600)
        job.status = "queued"
        job.run_after = now + timedelta(seconds=delay)


def process_due_jobs(
    session_factory: sessionmaker[Session],
    *,
    time_budget_seconds: float = 20.0,
    max_jobs: int = 25,
    batch_size: int = 5,
) -> dict[str, Any]:
    """Process due jobs within time_budget_seconds and max_jobs; each job has its own transaction."""
    start = time.monotonic()
    processed = 0
    succeeded = 0
    failed = 0
    dead = 0
    earliest_retry_at: datetime | None = None

    while processed < max_jobs and (time.monotonic() - start) < time_budget_seconds:
        to_claim = min(batch_size, max_jobs - processed)
        with session_factory() as claim_db:
            claimed = claim_batch(claim_db, limit=to_claim)
            claimed_ids = [(j.id, j.kind) for j in claimed]
            claim_db.commit()

        if not claimed_ids:
            break

        for job_id, job_kind in claimed_ids:
            if (time.monotonic() - start) >= time_budget_seconds or processed >= max_jobs:
                break
            processed += 1
            with session_factory() as job_db:
                job = job_db.execute(select(Job).where(Job.id == job_id)).scalar_one()
                handler = JOB_HANDLERS.get(job_kind)
                if handler is None:
                    job.attempts = job.max_attempts
                    fail(job, f"Unknown job kind: {job_kind}")
                    job_db.commit()
                    dead += 1
                    continue

                try:
                    handler(job_db, job.payload)
                    complete(job)
                    job_db.commit()
                    succeeded += 1
                except Exception as exc:
                    job_db.rollback()
                    job = job_db.execute(select(Job).where(Job.id == job_id)).scalar_one()
                    if hasattr(exc, "run_after"):
                        job.status = "queued"
                        job.locked_until = None
                        job.run_after = exc.run_after
                        job.attempts = max(0, job.attempts - 1)
                        job.last_error = str(exc)[:300]
                        job.updated_at = datetime.now(timezone.utc)
                        job_db.commit()
                        failed += 1
                        if earliest_retry_at is None or job.run_after < earliest_retry_at:
                            earliest_retry_at = job.run_after
                        continue
                    err_msg = f"{type(exc).__name__}: {exc}"
                    logger.warning("Job %s (%s) failed: %s", job_id, job_kind, err_msg)
                    fail(job, err_msg)
                    job_db.commit()
                    if job.status == "dead":
                        dead += 1
                    else:
                        failed += 1
                        if earliest_retry_at is None or job.run_after < earliest_retry_at:
                            earliest_retry_at = job.run_after

    return {
        "processed": processed,
        "succeeded": succeeded,
        "failed": failed,
        "dead": dead,
        "earliest_retry_at": earliest_retry_at,
    }
