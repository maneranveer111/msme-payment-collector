import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.jobs import runner
from app.jobs.handlers import register_all_handlers
from app.jobs.scheduler import schedule_due_work
from app.models.reminder import Job, SchedulerState


def test_enqueue_dedupe_claim_lease_backoff_dead_and_budget(
    db_session: Session, throwaway_db
) -> None:
    engine, _ = throwaway_db
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    register_all_handlers()

    # Enqueue dedupe returns same id
    k = f"dedupe-{uuid.uuid4().hex[:6]}"
    id1 = runner.enqueue(db_session, "housekeeping", {"day": "2026-12-20"}, dedupe_key=k)
    id2 = runner.enqueue(db_session, "housekeeping", {"day": "2026-12-20"}, dedupe_key=k)
    db_session.commit()
    assert id1 == id2

    # Claim batch across two sessions never returns the same job
    k_a = f"claim-a-{uuid.uuid4().hex[:6]}"
    k_b = f"claim-b-{uuid.uuid4().hex[:6]}"
    runner.enqueue(db_session, "housekeeping", {"day": "2026-12-20"}, dedupe_key=k_a)
    runner.enqueue(db_session, "housekeeping", {"day": "2026-12-20"}, dedupe_key=k_b)
    db_session.commit()

    with factory() as s1, factory() as s2:
        c1 = runner.claim_batch(s1, limit=1)
        c2 = runner.claim_batch(s2, limit=1)
        assert len(c1) == 1
        assert len(c2) == 1
        assert c1[0].id != c2[0].id
        s1.rollback()
        s2.rollback()

    # Lease-expired running job is reclaimed
    exp_job = Job(
        kind="housekeeping",
        payload={"day": "2026-12-20"},
        status="running",
        attempts=1,
        max_attempts=5,
        locked_until=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(exp_job)
    db_session.commit()
    reclaimed = runner.claim_batch(db_session, limit=10)
    assert any(j.id == exp_job.id for j in reclaimed)
    db_session.rollback()

    # Backoff schedule: attempts=1 -> 120s, attempts=2 -> 240s, dead after max_attempts
    j = Job(kind="test", payload={}, status="running", attempts=1, max_attempts=3)
    runner.fail(j, "err1")
    assert j.status == "queued"
    assert 110 <= (j.run_after - datetime.now(timezone.utc)).total_seconds() <= 130
    j.attempts = 2
    runner.fail(j, "err2")
    assert j.status == "queued"
    assert 230 <= (j.run_after - datetime.now(timezone.utc)).total_seconds() <= 250
    j.attempts = 3
    runner.fail(j, "err3")
    assert j.status == "dead"

    # Unknown kind marks job dead without stopping other valid jobs
    bad_id = runner.enqueue(
        db_session, "unknown_kind_xyz", {}, dedupe_key=f"bad-{uuid.uuid4().hex[:6]}"
    )
    good_id = runner.enqueue(
        db_session, "housekeeping", {"day": "2026-12-20"}, dedupe_key=f"good-{uuid.uuid4().hex[:6]}"
    )
    db_session.commit()

    res = runner.process_due_jobs(factory, time_budget_seconds=15.0, max_jobs=25)
    assert res["dead"] >= 1
    assert res["succeeded"] >= 1
    assert db_session.execute(select(Job.status).where(Job.id == bad_id)).scalar_one() == "dead"
    assert db_session.execute(select(Job.status).where(Job.id == good_id)).scalar_one() == "succeeded"

    # max_jobs limit respected
    for i in range(4):
        runner.enqueue(
            db_session,
            "housekeeping",
            {"day": "2026-12-20"},
            dedupe_key=f"cap-{i}-{uuid.uuid4().hex[:6]}",
        )
    db_session.commit()
    res_cap = runner.process_due_jobs(factory, time_budget_seconds=15.0, max_jobs=2)
    assert res_cap["processed"] == 2


def test_internal_tick_secret_idempotency_catchup_and_health(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TICK_SECRET", "super-secret-tick-test")
    get_settings.cache_clear()
    try:
        # 401 without or with wrong secret, no detail leak
        no_hdr = client.post("/internal/tick")
        assert no_hdr.status_code == 401
        wrong_hdr = client.post(
            "/internal/tick", headers={"X-Tick-Secret": "wrong-secret"}
        )
        assert wrong_hdr.status_code == 401

        # Simulate stale scheduler_state from 2 days ago (sleep catch-up)
        db_session.execute(
            text(
                """
                INSERT INTO scheduler_state (name, last_run_at, last_status, detail)
                VALUES ('daily_tick', :old, 'ok', '{}'::jsonb)
                ON CONFLICT (name) DO UPDATE SET last_run_at = :old
                """
            ),
            {"old": datetime.now(timezone.utc) - timedelta(days=2)},
        )
        db_session.commit()

        t1 = client.post(
            "/internal/tick", headers={"X-Tick-Secret": "super-secret-tick-test"}
        )
        assert t1.status_code == 200
        body = t1.json()
        assert set(body.keys()) == {
            "scheduled",
            "processed",
            "succeeded",
            "failed",
            "dead",
            "remaining_queued",
            "elapsed_ms",
        }

        # Drain any remaining queued jobs from t1 if > max_jobs (25) were queued
        while body["remaining_queued"] > 0:
            drain = client.post(
                "/internal/tick", headers={"X-Tick-Secret": "super-secret-tick-test"}
            )
            assert drain.status_code == 200
            body = drain.json()

        job_count_before = db_session.execute(text("SELECT count(*) FROM jobs")).scalar_one()

        # Second tick same IST day creates no duplicate jobs
        t2 = client.post(
            "/internal/tick", headers={"X-Tick-Secret": "super-secret-tick-test"}
        )
        assert t2.status_code == 200
        assert t2.json()["processed"] == 0
        job_count_after = db_session.execute(text("SELECT count(*) FROM jobs")).scalar_one()
        assert job_count_after == job_count_before

        # /health still works without DB
        assert client.get("/health").status_code == 200
    finally:
        monkeypatch.delenv("TICK_SECRET", raising=False)
        get_settings.cache_clear()


def test_in_process_scheduler_zero_db_calls_when_nothing_due() -> None:
    from app.jobs.scheduler import InProcessScheduler

    # 2026-12-20 08:00 IST == 02:30 UTC (before 09:00 IST daily run)
    now_before_daily = datetime(2026, 12, 20, 2, 30, tzinfo=timezone.utc)
    sched = InProcessScheduler()
    sched.reset(now_utc=now_before_daily)

    db_calls = 0

    def _fail_if_called():
        nonlocal db_calls
        db_calls += 1
        raise AssertionError("session_factory must not be called when nothing is due")

    # Repeated checks before 09:00 IST make zero DB calls
    for mins in (0, 5, 10, 25):
        ran = sched.run_once_if_due(
            _fail_if_called,  # type: ignore[arg-type]
            now_utc=now_before_daily + timedelta(minutes=mins),
        )
        assert ran is False
    assert db_calls == 0
    assert sched.next_wakeup_delay(now_before_daily) == 3600.0


def test_scheduler_enabled_defaults_to_production_only() -> None:
    from app.core.config import Settings

    assert Settings(APP_ENV="development", SCHEDULER_ENABLED=None).is_scheduler_enabled is False
    assert Settings(APP_ENV="production", SCHEDULER_ENABLED=None).is_scheduler_enabled is True
    assert Settings(APP_ENV="production", SCHEDULER_ENABLED=False).is_scheduler_enabled is False
