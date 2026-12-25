"""Payments. The browser, webhooks and scheduled checks all end in `sync`."""

import uuid
from contextlib import suppress
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.core.money import show
from app.gateways import gateway
from app.gateways.base import GatewayRejected, RefundSnapshot, Snapshot, State
from app.models import (
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
    User,
    now,
)
from app.services import order_service
from app.services.jobs import enqueue
from app.services.order_service import log

FIRST_CHECK = timedelta(minutes=1)
# Banks can confirm a payment days later. Razorpay itself keeps asking for three days.
GIVE_UP = timedelta(days=4)


def title(order: Order) -> str:
    return f"Order #{order.number}"


def own_payment(db: Session, user: User, payment_id: uuid.UUID) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("Payment")
    order_service.own_order(db, user, payment.order_id)
    return payment


# --- starting ----------------------------------------------------------------


def start(db: Session, user: User, order_id: uuid.UUID, provider: str) -> dict[str, Any]:
    """Open a checkout at the provider, or return the one that is already open."""
    gate = gateway(provider)
    order_service.own_order(db, user, order_id)
    order = order_service.lock(db, order_id)
    if order.status is not OrderStatus.PENDING or order.expires_at <= now():
        raise AppError(409, "not_payable", "This order can no longer be paid")
    payment = db.scalar(
        select(Payment).where(
            Payment.order_id == order.id,
            Payment.provider == provider,
            Payment.status == PaymentStatus.CREATED,
        )
    )
    if payment and payment.provider_ref is None and payment.created_at < now() - FIRST_CHECK * 4:
        payment.status = PaymentStatus.CLOSED  # never reached the provider and is now too old
        db.flush()
        payment = None
    if payment is None:
        payment = Payment(
            order_id=order.id, provider=provider, amount=order.total, currency=order.currency
        )
        db.add(payment)
        db.flush()
        db.refresh(payment)
    # Commit BEFORE the network call: our row must exist whatever happens next, and a slow
    # provider must not keep a database lock. Its id is the idempotency key for retries.
    db.commit()

    if payment.provider_ref is not None:
        # The buyer may already have paid here, or the checkout may be closed by now.
        seen = sync(db, payment.id)
        if seen and seen.state is State.PROCESSING:
            raise AppError(409, "payment_processing", "The bank is still working on a payment")
        if payment.status is not PaymentStatus.CREATED:
            return start(db, user, order_id, provider)
    else:
        checkout = gate.create(payment, title(order), user.email)
        order = order_service.lock(db, order_id)
        db.refresh(payment)
        if payment.provider_ref is None:
            payment.provider_ref, payment.checkout_url = checkout.ref, checkout.url
            log(db, order.id, f"Checkout opened at {gate.label}")
            enqueue(db, "sync", payment.id, run_at=now() + FIRST_CHECK)
        dead = order.status is not OrderStatus.PENDING  # paid or cancelled during the call
        if dead:
            _close_checkouts(db, order)
        db.commit()
        if dead:
            raise AppError(409, "not_payable", "This order can no longer be paid")
    return {
        "payment_id": payment.id,
        "provider": provider,
        **gate.browser_data(payment, title(order), user.name, user.email),
    }


def _close_checkouts(db: Session, order: Order) -> None:
    """Nobody should pay for this order any more. Call it with the order locked.

    A checkout that is being created right now has no reference yet. `start` closes it.
    """
    for payment_id in db.scalars(
        select(Payment.id).where(
            Payment.order_id == order.id,
            Payment.status == PaymentStatus.CREATED,
            Payment.provider_ref.is_not(None),
        )
    ):
        enqueue(db, "close", payment_id)


# --- learning the truth ------------------------------------------------------


def sync(db: Session, payment_id: uuid.UUID) -> Snapshot | None:
    """Ask the provider what happened and store it. Safe to call any number of times.

    Because it reads the current state instead of trusting a message, it does not matter
    whether webhooks arrive twice, late or in the wrong order.
    """
    payment = db.get_one(Payment, payment_id, populate_existing=True)
    if payment.provider_ref is None:
        return None
    order_status = db.get_one(Order, payment.order_id, populate_existing=True).status
    db.commit()  # no transaction stays open during the network calls
    gate = gateway(payment.provider)
    seen = gate.fetch(payment)
    # Held money for a dead order is not captured; the bank lets it go by itself.
    if seen.state is State.AUTHORIZED and order_status is OrderStatus.PENDING:
        # Refused when someone else captured it a moment ago; fetch tells.
        with suppress(GatewayRejected):
            gate.capture(payment, seen)
        seen = gate.fetch(payment)
    _store(db, payment, seen)
    return seen


def _store(db: Session, payment: Payment, seen: Snapshot) -> None:
    order = order_service.lock(db, payment.order_id)
    db.refresh(payment)
    # Compare with what we have NOW, not before the network call: another worker may have
    # stored a newer answer. That is why a captured payment never goes back.
    if payment.status is not PaymentStatus.CAPTURED:
        payment.in_progress = seen.unanswered or seen.state is State.PROCESSING
        if seen.error and seen.error != payment.last_error:
            log(db, order.id, f"Payment attempt declined: {seen.error}")
            payment.last_error = seen.error
        if seen.state is State.CAPTURED:
            _captured(db, order, payment, seen)
        elif seen.state is State.CLOSED and payment.status is PaymentStatus.CREATED:
            payment.status = PaymentStatus.CLOSED
            log(db, order.id, f"Checkout at {gateway(payment.provider).label} closed")
    for refund in seen.refunds:
        store_refund(db, order, payment, refund)
    db.commit()


def _captured(db: Session, order: Order, payment: Payment, seen: Snapshot) -> None:
    money = show(seen.amount, seen.currency)
    label = gateway(payment.provider).label
    payment.status = PaymentStatus.CAPTURED
    payment.captured_at = now()
    payment.provider_payment_id = seen.payment_id
    payment.method = seen.method
    payment.last_error = None

    problem = None
    if (seen.amount, seen.currency) != (payment.amount, payment.currency):
        problem = f"Expected {show(payment.amount, payment.currency)}, received {money}"
        payment.amount, payment.currency = seen.amount, seen.currency
    elif order.status is OrderStatus.CANCELLED:
        problem = "Payment arrived after the order was cancelled"
    elif order.status is not OrderStatus.PENDING:
        problem = "Order was already paid"
    if problem:
        log(db, order.id, f"{money} received at {label}. {problem}: refunding automatically")
        request_refund(db, payment, payment.amount, problem, None)
        return

    payment.accepted = True
    order.status = OrderStatus.PAID
    order.paid_at = now()
    log(db, order.id, f"{money} received at {label}")
    enqueue(db, "email", f"paid:{order.id}")
    db.flush()
    _close_checkouts(db, order)


# --- refunds -----------------------------------------------------------------


def request_refund(
    db: Session, payment: Payment, amount: int, reason: str, by: uuid.UUID | None
) -> Refund:
    """Write down the decision. The worker sends it, so a crash cannot lose or double it."""
    refund = Refund(
        id=uuid.uuid4(), payment_id=payment.id, amount=amount, reason=reason, created_by=by
    )
    db.add(refund)
    db.flush()
    enqueue(db, "refund", refund.id)
    return refund


def refundable(payment: Payment) -> int:
    if payment.status is not PaymentStatus.CAPTURED:
        return 0
    used = sum(r.amount for r in payment.refunds if r.status is not RefundStatus.FAILED)
    return max(payment.amount - used, 0)


def refund_order(
    db: Session, admin: User, order_id: uuid.UUID, amount: int, reason: str, refund_id: uuid.UUID
) -> Refund:
    """`refund_id` is chosen by the admin page, so a double click refunds once."""
    if db.get(Order, order_id) is None:
        raise not_found("Order")
    order = order_service.lock(db, order_id)  # two admins cannot both use the same remainder
    if (earlier := db.get(Refund, refund_id)) is not None:
        payment = db.get_one(Payment, earlier.payment_id)
        if (payment.order_id, earlier.amount) != (order_id, amount):
            raise AppError(409, "key_reused", "This refund id was already used")
        return earlier
    accepted = next((p for p in order.payments if p.accepted), None)
    left = refundable(accepted) if accepted else 0
    if accepted is None or amount > left:
        raise AppError(
            409, "refund_too_large", f"At most {show(left, order.currency)} can be refunded"
        )
    refund = Refund(
        id=refund_id, payment_id=accepted.id, amount=amount, reason=reason, created_by=admin.id
    )
    db.add(refund)
    enqueue(db, "refund", refund.id)
    log(db, order.id, f"{admin.name} requested a refund of {show(amount, order.currency)}")
    db.commit()
    return refund


def send_refund(db: Session, refund_id: uuid.UUID, attempt: int) -> None:
    refund = db.get_one(Refund, refund_id)
    payment = db.get_one(Payment, refund.payment_id)
    if attempt > 1:
        # The last try may have worked although we saw an error. Look before asking again:
        # providers forget idempotency keys (Stripe after 24 hours).
        sync(db, payment.id)
        db.refresh(refund)
    if refund.status is not RefundStatus.QUEUED:
        return
    db.commit()
    try:
        seen = gateway(payment.provider).refund(payment, refund)
    except GatewayRejected as error:
        if refund.created_by is None:
            # Nobody is watching an automatic refund, and the usual reason is an empty account
            # balance. Try again later; in the end it is listed for the admin.
            raise
        seen = RefundSnapshot("", refund.amount, RefundStatus.FAILED, str(refund.id), str(error))
    order = order_service.lock(db, payment.order_id)
    store_refund(db, order, payment, seen)
    if seen.status is RefundStatus.PENDING:
        enqueue(db, "sync", payment.id, run_at=now() + FIRST_CHECK)
    db.commit()


# A status may only move to the right. An old answer cannot undo a newer one. A processed
# refund can still fail: the bank may send the money back days later.
_RANK = [RefundStatus.QUEUED, RefundStatus.PENDING, RefundStatus.PROCESSED, RefundStatus.FAILED]


def store_refund(db: Session, order: Order, payment: Payment, seen: RefundSnapshot) -> None:
    db.flush()
    db.refresh(payment, ["refunds"])
    for row in payment.refunds:  # another worker may have changed them during our network call
        db.refresh(row)
    refund = next(
        (r for r in payment.refunds if str(r.id) == seen.our_id or r.provider_refund_id == seen.id),
        None,
    )
    if refund is None:  # made by a person in the provider's dashboard
        refund = Refund(
            payment_id=payment.id,
            amount=seen.amount,
            reason=f"Made in the {gateway(payment.provider).label} dashboard",
        )
        db.add(refund)
        payment.refunds.append(refund)
        db.flush()
    # "Failed" without a provider id is our own conclusion from a refusal. If the provider does
    # know the refund, an earlier try got through, and its answer counts.
    disproved = refund.status is RefundStatus.FAILED and not refund.provider_refund_id and seen.id
    refund.provider_refund_id = seen.id or refund.provider_refund_id
    if not disproved and _RANK.index(seen.status) <= _RANK.index(refund.status):
        return
    refund.status = seen.status
    refund.error = seen.error
    money = show(refund.amount, payment.currency)
    if seen.status is RefundStatus.PROCESSED:
        refund.processed_at = now()
        log(db, order.id, f"Refund of {money} sent back to the buyer")
        enqueue(db, "email", f"refunded:{refund.id}")
    elif seen.status is RefundStatus.FAILED:
        log(db, order.id, f"Refund of {money} failed: {seen.error or 'no reason given'}")
    if payment.accepted:  # returning a double payment does not refund the order
        # Added up again every time, so running this twice gives the same result.
        done = sum(r.amount for r in payment.refunds if r.status is RefundStatus.PROCESSED)
        order.amount_refunded = min(done, order.total)
        order.status = OrderStatus.REFUNDED if done >= order.total else OrderStatus.PAID


# --- giving up ---------------------------------------------------------------


def cancel(db: Session, order_id: uuid.UUID, why: str) -> Order:
    """Cancel an unpaid order and free its stock, after a last look for money."""
    order = db.get_one(Order, order_id, populate_existing=True)
    if order.status is OrderStatus.PENDING:
        for payment in list(order.payments):
            if payment.status is PaymentStatus.CREATED and payment.provider_ref:
                gateway(payment.provider).close(payment)  # first close, then look
                seen = sync(db, payment.id)
                if seen and seen.state is State.PROCESSING:
                    raise AppError(
                        409, "payment_processing", "The bank is still working on a payment"
                    )
    order = order_service.lock(db, order_id)
    if order.status is OrderStatus.PENDING:
        order.status = OrderStatus.CANCELLED
        order_service.release_stock(db, order)
        _close_checkouts(db, order)  # one may have been opened after the loop above
        log(db, order.id, f"Order cancelled: {why}. Stock released")
    db.commit()
    return order


def next_check(db: Session, payment_id: uuid.UUID) -> timedelta | None:
    """When to look at this payment again: often at first, then less and less."""
    payment = db.get_one(Payment, payment_id, populate_existing=True)
    age = now() - payment.created_at
    if payment.status is PaymentStatus.CREATED:
        if age > GIVE_UP:
            order = order_service.lock(db, payment.order_id)
            db.refresh(payment)  # it may have been paid a moment ago
            waiting = payment.in_progress and order.status is OrderStatus.PENDING
            if payment.status is PaymentStatus.CREATED and not waiting:
                payment.status = PaymentStatus.CLOSED
            db.commit()
            return timedelta(hours=6) if waiting else None
        return min(max(age, FIRST_CHECK), timedelta(hours=6))
    if any(r.status is RefundStatus.PENDING for r in payment.refunds):
        return timedelta(hours=1)
    return None
