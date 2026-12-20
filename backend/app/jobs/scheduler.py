from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.invoice_helpers import IST
from app.jobs.runner import enqueue
from app.models.business import Business
from app.models.reminder import SchedulerState

_ADVISORY_LOCK_KEY = 739104281


def schedule_due_work(
    session: Session, now: datetime | None = None
) -> dict[str, int]:
    """Schedule daily per-business reminder generation, promise watch, and housekeeping.

    Uses pg_try_advisory_xact_lock (transaction-scoped, safe on Neon's transaction pooler).
    """
    locked = session.execute(
        text("SELECT pg_try_advisory_xact_lock(:key)"),
        {"key": _ADVISORY_LOCK_KEY},
    ).scalar_one()
    if not locked:
        return {"scheduled": 0}

    current = now or datetime.now(timezone.utc)
    ist_day = current.astimezone(IST).date()
    day_str = ist_day.isoformat()

    businesses = session.execute(select(Business.id)).all()
    scheduled = 0
    for (bid,) in businesses:
        bid_str = str(bid)
        enqueue(
            session,
            "generate_reminders",
            {"business_id": bid_str, "day": day_str},
            business_id=bid,
            dedupe_key=f"generate_reminders:{bid_str}:{day_str}",
        )
        enqueue(
            session,
            "promise_watch",
            {"business_id": bid_str, "day": day_str},
            business_id=bid,
            dedupe_key=f"promise_watch:{bid_str}:{day_str}",
        )
        scheduled += 2

    enqueue(
        session,
        "housekeeping",
        {"day": day_str},
        dedupe_key=f"housekeeping:{day_str}",
    )
    scheduled += 1

    state = session.execute(
        select(SchedulerState).where(SchedulerState.name == "daily_tick")
    ).scalar_one_or_none()
    if state is None:
        state = SchedulerState(
            name="daily_tick",
            last_run_at=current,
            last_status="ok",
            detail={"day": day_str, "scheduled": scheduled},
        )
        session.add(state)
    else:
        state.last_run_at = current
        state.last_status = "ok"
        state.detail = {"day": day_str, "scheduled": scheduled}

    session.flush()
    return {"scheduled": scheduled}
