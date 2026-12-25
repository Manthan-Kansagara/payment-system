"""Cases found by an independent review: things that happen during a network call."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from sqlalchemy import select, update

from app import worker
from app.db.session import SessionLocal
from app.gateways import GATEWAYS
from app.gateways.base import GatewayRejected, GatewayUnavailable, RefundSnapshot
from app.gateways.stripe import Stripe
from app.models import Job, Order, Payment, RefundStatus, now
from app.services import jobs, order_service, payment_service
from scripts import demo_gateway
from tests.conftest import Shop

both = pytest.mark.parametrize("provider", ["razorpay", "stripe"])
Patch = pytest.MonkeyPatch
BUSY = "Request failed because another payment operation is in progress"


def fails(error: Exception) -> Callable[..., Any]:
    def call(*_: Any, **__: Any) -> Any:
        raise error

    return call


def age_payments(shop: Shop, days: int) -> None:
    shop.db.execute(update(Payment).values(created_at=now() - timedelta(days=days)))
    shop.db.commit()


def refunds(shop: Shop, order: Any) -> list[Any]:
    return [r for p in shop.get(order, admin=True)["payments"] for r in p["refunds"]]


def test_automatic_refund_waits_for_balance(shop: Shop, monkeypatch: Patch) -> None:
    order = shop.order()
    first, second = shop.start(order), shop.start(order, "stripe")
    shop.at_gateway(second, "pay")
    shop.confirm(second)
    shop.at_gateway(first, "pay")
    with monkeypatch.context() as m:
        m.setattr(GATEWAYS["razorpay"], "refund", fails(GatewayRejected("not enough balance")))
        shop.webhooks()
        assert [r["status"] for r in refunds(shop, order)] == ["queued"]
    shop.time_passes("refund")
    shop.webhooks()
    assert [r["status"] for r in refunds(shop, order)] == ["processed"]
    assert len(demo_gateway.refunds) == 1


def test_refused_refund_that_did_happen(shop: Shop, monkeypatch: Patch) -> None:
    """Try 1 is lost, try 2 is refused, then the provider reports that try 1 worked."""
    order = shop.paid()
    gate = GATEWAYS["razorpay"]
    with monkeypatch.context() as m:
        m.setattr(gate, "refund", fails(GatewayUnavailable("timeout")))
        shop.refund(order, 20000)
        shop.time_passes("refund")
        m.setattr(gate, "refund", fails(GatewayRejected("refused")))
        shop.time_passes("refund")
    assert [r["status"] for r in refunds(shop, order)] == ["failed"]
    with SessionLocal() as db:
        payment = db.scalars(select(Payment)).one()
        gate.refund(payment, payment.refunds[0])
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert (order["amount_refunded"], order["refundable"]) == (20000, 30000)


def test_busy_payment_is_asked_again(shop: Shop, monkeypatch: Patch) -> None:
    order = shop.paid()
    shop.refund(order, 10000)
    gate: Any = GATEWAYS["razorpay"]
    reply = SimpleNamespace(
        is_success=False, status_code=400, json=lambda: {"error": {"description": BUSY}}
    )
    real = gate.http.request
    with monkeypatch.context() as m:
        m.setattr(
            gate.http,
            "request",
            lambda method, *a, **k: reply if method == "POST" else real(method, *a, **k),
        )
        shop.time_passes("refund")
    assert [r["status"] for r in refunds(shop, order)] == ["queued"]
    shop.time_passes("refund")
    shop.webhooks()
    assert [r["status"] for r in refunds(shop, order)] == ["processed"]


@both
def test_webhook_overtakes_the_refund_answer(
    shop: Shop, emails: list[Any], monkeypatch: Patch, provider: str
) -> None:
    order = shop.paid(provider)
    emails.clear()
    gate = GATEWAYS[provider]
    real = gate.refund

    def slow(payment: Any, refund: Any) -> RefundSnapshot:
        seen = real(payment, refund)
        shop.background()  # the refund is finished at the provider ...
        with SessionLocal() as other:  # ... and another worker already knows
            payment_service.sync(other, payment.id)
        return seen

    monkeypatch.setattr(gate, "refund", slow)
    shop.refund(order, 50000)
    while worker.work_once():
        assert shop.get(order)["status"] == "refunded"
    shop.time_passes("sync")
    assert len(emails) == 1


def test_old_refund_answer_changes_nothing(shop: Shop) -> None:
    order = shop.paid()
    shop.refund(order, 50000)
    shop.webhooks()
    with SessionLocal() as db:
        row = order_service.lock(db, uuid.UUID(order["id"]))
        payment = row.payments[0]
        done = payment.refunds[0]
        old = RefundSnapshot(
            done.provider_refund_id or "", done.amount, RefundStatus.PENDING, str(done.id)
        )
        payment_service.store_refund(db, row, payment, old)
        db.commit()
    assert shop.get(order)["status"] == "refunded"


def test_admin_retry_looks_first(shop: Shop, monkeypatch: Patch) -> None:
    """The answer was lost, the provider forgot the key, the job gave up, an admin retries."""
    order = shop.paid()
    gate = GATEWAYS["razorpay"]
    real = gate.refund

    def lost(payment: Any, refund: Any) -> RefundSnapshot:
        real(payment, refund)
        raise GatewayUnavailable("timeout")

    with monkeypatch.context() as m:
        m.setattr(gate, "refund", lost)
        m.setattr(jobs, "MAX_ATTEMPTS", 1)
        shop.refund(order, 20000)
        while worker.work_once():
            pass
    demo_gateway.answers.clear()
    (failed,) = shop.call("GET", "/admin/jobs/failed", user="ravi")
    shop.call("POST", f"/admin/jobs/{failed['id']}/retry", user="ravi", status=204)
    shop.webhooks()
    assert len(demo_gateway.refunds) == 1


@pytest.mark.parametrize("why", ["cancelled", "paid"])
def test_order_ends_while_a_checkout_opens(shop: Shop, monkeypatch: Patch, why: str) -> None:
    order = shop.order()
    other = shop.start(order)
    gate = GATEWAYS["stripe"]
    real = gate.create

    def slow(*args: Any) -> Any:
        checkout = real(*args)
        if why == "paid":
            shop.at_gateway(other, "pay")
            shop.webhooks()
        else:
            with SessionLocal() as db:
                payment_service.cancel(db, uuid.UUID(order["id"]), "test")
        return checkout

    monkeypatch.setattr(gate, "create", slow)
    shop.start(order, "stripe", status=409)
    shop.webhooks()
    assert shop.get(order)["status"] == why
    assert [s["status"] for s in demo_gateway.sessions.values()] == ["expired"]


def test_checkout_opened_during_cancel_is_closed(shop: Shop, monkeypatch: Patch) -> None:
    order = shop.order()
    real = order_service.lock
    opened: list[Any] = []

    def late(db: Any, order_id: uuid.UUID) -> Order:
        if not opened:
            opened.append(None)
            opened.append(shop.start(order, "stripe"))
        return real(db, order_id)

    monkeypatch.setattr(order_service, "lock", late)
    with SessionLocal() as db:
        payment_service.cancel(db, uuid.UUID(order["id"]), "test")
    shop.webhooks()
    assert [s["status"] for s in demo_gateway.sessions.values()] == ["expired"]


def test_giving_up_respects_a_payment_that_just_arrived(shop: Shop, monkeypatch: Patch) -> None:
    order = shop.order()
    checkout = shop.start(order)
    payment_id = uuid.UUID(checkout["payment_id"])
    age_payments(shop, 5)
    paid = False

    def pause() -> Any:  # between reading and writing in next_check
        nonlocal paid
        if not paid:
            paid = True
            shop.at_gateway(checkout, "pay")
            with SessionLocal() as other:
                payment_service.sync(other, payment_id)
        return now()

    monkeypatch.setattr(payment_service, "now", pause)
    with SessionLocal() as db:
        payment_service.next_check(db, payment_id)
    assert shop.get(order)["payments"][0]["status"] == "captured"


def test_very_slow_bank_keeps_the_order(shop: Shop) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order, "stripe"), "slow")
    bank, demo_gateway.manual = demo_gateway.manual, []
    age_payments(shop, 5)
    shop.time_passes("sync")
    shop.time_passes("expire")
    assert shop.get(order)["status"] == "pending"
    demo_gateway.manual = bank
    shop.webhooks()
    assert shop.get(order)["status"] == "paid"


def test_dead_link_is_replaced(shop: Shop, monkeypatch: Patch) -> None:
    order = shop.order()
    first = shop.start(order, "stripe")
    with monkeypatch.context() as m:
        m.setattr(GATEWAYS["stripe"], "fetch", fails(GatewayUnavailable("timeout")))
        shop.call("POST", f"/orders/{order['id']}/cancel", status=502)
    second = shop.start(order, "stripe")
    assert second["url"] != first["url"]
    shop.at_gateway(second, "pay")
    shop.webhooks()
    assert shop.get(order)["status"] == "paid"


def test_time_is_over_before_the_job_ran(shop: Shop) -> None:
    order = shop.order()
    shop.db.execute(update(Order).values(expires_at=now()))
    shop.db.commit()
    shop.start(order, status=409)


def test_failing_job_keeps_a_new_request(shop: Shop) -> None:
    key = uuid.uuid4()
    jobs.enqueue(shop.db, "sync", key)
    shop.db.flush()
    shop.db.execute(update(Job).values(attempts=jobs.MAX_ATTEMPTS - 1))
    shop.db.commit()
    with SessionLocal() as db:
        job = jobs.claim(db)
        assert job is not None
        db.scalars(select(Order)).all()  # the handler is in a transaction when it fails
        jobs.enqueue(shop.db, "sync", key)  # meanwhile the same work is requested again
        shop.db.commit()
        db.rollback()
        jobs.fail(db, job, RuntimeError("test"))
    assert shop.db.scalars(select(Job.failed_at)).one() is None


def test_second_worker_takes_the_second_job(shop: Shop) -> None:
    for _ in range(2):
        jobs.enqueue(shop.db, "sync", uuid.uuid4())
    shop.db.commit()
    due = select(Job).order_by(Job.run_at).limit(1).with_for_update()
    with SessionLocal() as first, SessionLocal() as second:
        held = first.scalars(due).one()  # the first worker is in the middle of claiming
        taken = jobs.claim(second)
        assert taken is not None and taken.id != held.id


def test_stripe_error_without_text() -> None:
    intent = {
        "id": "pi_1",
        "object": "payment_intent",
        "status": "requires_payment_method",
        "last_payment_error": {"type": "card_error", "code": "card_declined"},
        "latest_charge": None,
    }
    session = stripe.checkout.Session.construct_from(
        {
            "id": "cs_1",
            "object": "checkout.session",
            "payment_intent": intent,
            "amount_total": 1,
            "currency": "inr",
            "payment_status": "unpaid",
            "status": "open",
        },
        "key",
    )
    gate: Any = Stripe()
    sessions = SimpleNamespace(retrieve=lambda *_, **__: session)
    gate.client = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions)))
    payment: Any = SimpleNamespace(provider_ref="cs_1")
    assert gate.fetch(payment).error == "card_declined"
