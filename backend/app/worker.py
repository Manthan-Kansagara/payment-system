"""Runs the jobs: python -m app.worker

Start as many as you like. Each job may run more than once, never zero times, so every
handler is written to be harmless when repeated.
"""

import logging
import signal
import threading
import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core import mail
from app.core.config import settings
from app.core.errors import AppError
from app.core.money import show
from app.db.session import SessionLocal
from app.gateways import gateway
from app.models import Job, Order, Payment, Refund, User
from app.services import jobs, payment_service, webhook_service

logger = logging.getLogger("app.worker")


def run(db: Session, job: Job) -> timedelta | None:
    """Do one job. A returned time means: again after this long."""
    kind, _, target = job.key.rpartition(":")
    key = uuid.UUID(target)
    match job.kind:
        case "webhook":
            webhook_service.process(db, key)
        case "sync":
            payment_service.sync(db, key)
            return payment_service.next_check(db, key)
        case "refund":
            payment_service.send_refund(db, key, job.attempts)
        case "close":
            payment = db.get_one(Payment, key)
            db.commit()  # no open transaction during the network call
            gateway(payment.provider).close(payment)
            payment_service.sync(db, key)
        case "expire":
            try:
                payment_service.cancel(db, key, "not paid in time")
            except AppError as error:
                if error.code != "payment_processing":
                    raise
                return timedelta(minutes=15)
        case "email":
            _email(db, kind, key)
        case _:
            raise ValueError(f"unknown job {job.kind}")
    return None


def _email(db: Session, kind: str, key: uuid.UUID) -> None:
    if kind == "paid":
        order = db.get_one(Order, key)
        subject = f"Payment received for order #{order.number}"
        lines = [f"Thank you, {order.user.name}. We received {show(order.total, order.currency)}."]
        lines += [f"{i.quantity} x {i.name}" for i in order.items]
    else:
        refund = db.get_one(Refund, key)
        payment = db.get_one(Payment, refund.payment_id)
        order = db.get_one(Order, payment.order_id)
        money = show(refund.amount, payment.currency)
        subject = f"Refund for order #{order.number}"
        lines = [f"We sent {money} back to you.", "Banks usually need 5 to 7 working days."]
        if not payment.accepted:
            lines.insert(1, f"Reason: {refund.reason}.")
    user = db.get_one(User, order.user_id)
    link = ("Open your order", f"{settings.frontend_url}/orders/{order.id}")
    db.commit()  # do not hold a connection's transaction while the mail server thinks
    mail.send(user.email, subject, lines, link)


def work_once() -> bool:
    """Run one due job. False when there is nothing to do."""
    with SessionLocal() as db:
        job = jobs.claim(db)
        if job is None:
            return False
        try:
            again_in = run(db, job)
        except Exception as error:
            db.rollback()
            jobs.fail(db, job, error)
            logger.warning(
                "%s %s failed (try %s): %s",
                job.kind,
                job.key,
                job.attempts,
                type(error).__name__,
            )
        else:
            jobs.finish(db, job, again_in)
            logger.info("%s %s done", job.kind, job.key)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    for noisy in ("httpx", "stripe"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):  # finish the current job, then leave
        signal.signal(name, lambda *_: stop.set())
    logger.info("worker started")
    while not stop.is_set():
        try:
            busy = work_once()
        except Exception:  # the database is restarting, for example
            logger.exception("worker cannot reach the database")
            busy = False
        if not busy:
            stop.wait(1)


if __name__ == "__main__":
    main()
