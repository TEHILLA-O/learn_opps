"""Background delivery of xAPI statements and grade passback.

The loop only forwards live or explicitly pending work. It does not mark a job
successful until the service call returns.
"""

from __future__ import annotations

import threading

from sqlalchemy import select

from app.config import get_settings
from app.db import get_session_factory
from app.models import GradeSyncJob
from app.services.learning import process_grade_job, process_outbox


def _tick() -> None:
    factory = get_session_factory()
    session = factory()
    try:
        process_outbox(session, limit=20)
        jobs = session.scalars(
            select(GradeSyncJob)
            .where(
                GradeSyncJob.status.in_(["pending", "retryable_failure"]),
                GradeSyncJob.data_origin == "live",
            )
            .limit(10)
        ).all()
        for job in jobs:
            if job.status == "retryable_failure" and job.attempt_count >= 5:
                job.status = "permanent_failure"
                continue
            process_grade_job(session, job)
        session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


def start_worker() -> threading.Event:
    stop = threading.Event()

    def loop() -> None:
        interval = get_settings().worker_interval_seconds
        while not stop.wait(interval):
            _tick()

    threading.Thread(target=loop, name="learnops-worker", daemon=True).start()
    return stop
