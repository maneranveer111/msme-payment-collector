import asyncio
import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.invoice_helpers import IST
from app.jobs.runner import enqueue, process_due_jobs
from app.models.business import Business
from app.models.membership import Membership
from app.models.reminder import SchedulerState
from app.models.user import User

logger = logging.getLogger("msme.scheduler")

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
        enqueue(
            session,
            "limitation_watch",
            {"business_id": bid_str, "day": day_str},
            business_id=bid,
            dedupe_key=f"limitation_watch:{bid_str}:{day_str}",
        )
        scheduled += 3

    enqueue(
        session,
        "housekeeping",
        {"day": day_str},
        dedupe_key=f"housekeeping:{day_str}",
    )
    scheduled += 1

    digest_targets = session.execute(
        select(Membership.business_id, Membership.user_id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.role.in_(("owner", "accountant")),
            User.digest_enabled.is_(True),
        )
    ).all()
    for bid, uid in digest_targets:
        bid_str = str(bid)
        uid_str = str(uid)
        enqueue(
            session,
            "send_daily_digest",
            {"business_id": bid_str, "user_id": uid_str, "day": day_str},
            business_id=bid,
            dedupe_key=f"digest:{bid_str}:{uid_str}:{day_str}",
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


def compute_next_daily_run(
    now_utc: datetime,
    last_daily_ist_date: date | None,
    daily_hour_ist: int = 9,
) -> datetime:
    """Compute the next UTC timestamp for the daily IST run (with immediate catch-up if missed)."""
    now_ist = now_utc.astimezone(IST)
    target_today = now_ist.replace(
        hour=daily_hour_ist, minute=0, second=0, microsecond=0
    )
    if last_daily_ist_date == now_ist.date():
        tomorrow_target = target_today + timedelta(days=1)
        return tomorrow_target.astimezone(timezone.utc)
    if now_ist >= target_today:
        return now_utc
    return target_today.astimezone(timezone.utc)


class InProcessScheduler:
    """Event-driven in-process scheduler that lets Neon scale to zero.

    Touches the database ONLY when:
    1. Once per IST day at or after DAILY_RUN_HOUR_IST (with catch-up if missed).
    2. A job was enqueued by an API call in this process (after a 2s delay).
    3. A failed job's known retry run_after timestamp arrives.
    """

    def __init__(self) -> None:
        self._last_daily_ist_date: date | None = None
        self._next_daily_run: datetime | None = None
        self._next_immediate_at: datetime | None = None
        self._next_retry_at: datetime | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake_event: asyncio.Event | None = None

    def reset(self, now_utc: datetime | None = None) -> None:
        current = now_utc or datetime.now(timezone.utc)
        daily_hour = get_settings().DAILY_RUN_HOUR_IST
        self._last_daily_ist_date = None
        self._next_daily_run = compute_next_daily_run(
            current, self._last_daily_ist_date, daily_hour
        )
        self._next_immediate_at = None
        self._next_retry_at = None

    def notify_job_enqueued(
        self, delay_seconds: float = 2.0, now_utc: datetime | None = None
    ) -> None:
        """Schedule an immediate background pass after a short delay (no polling)."""
        current = now_utc or datetime.now(timezone.utc)
        target = current + timedelta(seconds=delay_seconds)
        if self._next_immediate_at is None or target < self._next_immediate_at:
            self._next_immediate_at = target
        if self._loop is not None and self._wake_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._wake_event.set)
            except RuntimeError:
                pass

    def next_wakeup_delay(self, now_utc: datetime | None = None) -> float:
        current = now_utc or datetime.now(timezone.utc)
        if self._next_daily_run is None:
            self._next_daily_run = compute_next_daily_run(
                current,
                self._last_daily_ist_date,
                get_settings().DAILY_RUN_HOUR_IST,
            )
        candidates = [self._next_daily_run]
        if self._next_immediate_at is not None:
            candidates.append(self._next_immediate_at)
        if self._next_retry_at is not None:
            candidates.append(self._next_retry_at)
        earliest = min(candidates)
        return max(0.0, (earliest - current).total_seconds())

    def run_once_if_due(
        self,
        session_factory: sessionmaker[Session],
        now_utc: datetime | None = None,
    ) -> bool:
        """Run due work if any trigger is due; returns False with zero DB calls otherwise."""
        current = now_utc or datetime.now(timezone.utc)
        daily_hour = get_settings().DAILY_RUN_HOUR_IST
        if self._next_daily_run is None:
            self._next_daily_run = compute_next_daily_run(
                current, self._last_daily_ist_date, daily_hour
            )

        daily_due = current >= self._next_daily_run
        immediate_due = (
            self._next_immediate_at is not None and current >= self._next_immediate_at
        )
        retry_due = self._next_retry_at is not None and current >= self._next_retry_at

        if not (daily_due or immediate_due or retry_due):
            return False

        if daily_due:
            with session_factory() as db:
                schedule_due_work(db, now=current)
                db.commit()
            self._last_daily_ist_date = current.astimezone(IST).date()
            self._next_daily_run = compute_next_daily_run(
                current, self._last_daily_ist_date, daily_hour
            )

        if immediate_due:
            self._next_immediate_at = None
        if retry_due:
            self._next_retry_at = None

        job_res = process_due_jobs(
            session_factory, time_budget_seconds=20.0, max_jobs=25
        )
        earliest_retry = job_res.get("earliest_retry_at")
        if earliest_retry is not None:
            if self._next_retry_at is None or earliest_retry < self._next_retry_at:
                self._next_retry_at = earliest_retry

        return True

    async def run_loop(
        self,
        session_factory: sessionmaker[Session],
        stop_event: asyncio.Event | None = None,
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake_event = asyncio.Event()
        if self._next_daily_run is None:
            self.reset()

        while stop_event is None or not stop_event.is_set():
            try:
                await asyncio.to_thread(self.run_once_if_due, session_factory)
            except Exception:
                logger.exception("In-process scheduler pass failed")

            delay = self.next_wakeup_delay()
            self._wake_event.clear()
            try:
                await asyncio.wait_for(self._wake_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass


in_process_scheduler = InProcessScheduler()
