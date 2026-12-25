"""A small job queue in Postgres. No extra server, and it commits together with the data."""

import smtplib
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Job, now

MAX_ATTEMPTS = 12
LEASE = timedelta(minutes=2)  # a job whose worker died is free again after this


def enqueue(
    db: Session, kind: str, key: object, run_at: datetime | None = None, **data: Any
) -> None:
    """Add work to the caller's transaction. The caller commits."""
    when = run_at or now()
    row = insert(Job).values(kind=kind, key=str(key), data=data, run_at=when)
    db.execute(
        row.on_conflict_do_update(
            index_elements=["kind", "key"],
            index_where=text("done_at IS NULL AND failed_at IS NULL"),
            set_={"run_at": func.least(Job.run_at, when)},
        )
    )


def claim(db: Session) -> Job | None:
    """Take the next due job. SKIP LOCKED lets several workers run without waiting."""
    job = db.scalar(
        select(Job)
        .where(Job.done_at.is_(None), Job.failed_at.is_(None), Job.run_at <= now())
        .order_by(Job.run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is not None:
        job.attempts += 1
        job.run_at = now() + LEASE
    db.commit()
    if job is not None:
        db.expunge(job)  # keep the run_at of this claim: _finish compares with it
    return job


def _finish(db: Session, job: Job, **values: Any) -> None:
    # If someone asked for this job again while it ran, run_at has moved. Then it stays
    # open and runs once more, because the new request may be about newer facts.
    db.execute(update(Job).where(Job.id == job.id, Job.run_at == job.run_at).values(**values))
    db.commit()


def finish(db: Session, job: Job, again_in: timedelta | None) -> None:
    if again_in is None:
        _finish(db, job, done_at=now(), error=None)
    else:
        _finish(db, job, run_at=now() + again_in, attempts=0, error=None)


def fail(db: Session, job: Job, error: Exception) -> None:
    detail = f"{type(error).__name__}: {error}"[:500]
    if isinstance(error, smtplib.SMTPException):  # its text contains the buyer's address
        detail = type(error).__name__
    if job.attempts >= MAX_ATTEMPTS:
        _finish(db, job, failed_at=now(), error=detail)
    else:  # 10 s, 20 s, 40 s ... at most an hour: about 3.5 hours in total
        wait = min(timedelta(seconds=5 * 2**job.attempts), timedelta(hours=1))
        _finish(db, job, run_at=now() + wait, error=detail)
