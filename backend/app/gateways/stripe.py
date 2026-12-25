"""Stripe Checkout: the buyer goes to a page hosted by Stripe and comes back.

https://docs.stripe.com/api/checkout/sessions
"""

from collections.abc import Callable
from contextlib import suppress
from datetime import timedelta
from typing import Any

import stripe

from app.core.config import settings
from app.gateways.base import (
    BadSignature,
    Checkout,
    Event,
    GatewayRejected,
    GatewayUnavailable,
    RefundSnapshot,
    Snapshot,
    State,
)
from app.models import Payment, Refund, RefundStatus

REFUND_STATUS = {
    "succeeded": RefundStatus.PROCESSED,
    "failed": RefundStatus.FAILED,
    "canceled": RefundStatus.FAILED,
}  # everything else is still pending

# Stripe wants 30 minutes to 24 hours, counted from when IT creates the session.
SESSION_LIFETIME = timedelta(minutes=35)

# A label for this checkout flow in Stripe's dashboard.
INTEGRATION = "shop-checkout-qmzvhxtd"


def _call[T](action: Callable[[], T]) -> T:
    try:
        return action()
    except (stripe.InvalidRequestError, stripe.CardError) as error:
        raise GatewayRejected(f"stripe: {error.user_message or error}") from error
    except stripe.StripeError as error:
        raise GatewayUnavailable(f"stripe: {type(error).__name__}") from error


def _read_refund(item: stripe.Refund) -> RefundSnapshot:
    return RefundSnapshot(
        id=item.id,
        amount=item.amount,
        status=REFUND_STATUS.get(item.status or "", RefundStatus.PENDING),
        our_id=item.metadata.to_dict().get("refund_id") if item.metadata else None,
        error=getattr(item, "failure_reason", None),
    )


class Stripe:
    name = "stripe"
    label = "Stripe"

    def __init__(self) -> None:
        demo = settings.payment_backend == "demo"
        self.client = stripe.StripeClient(
            settings.stripe_secret_key,
            base_addresses={"api": settings.demo_gateway_server_url} if demo else {},
            http_client=stripe.HTTPXClient(timeout=10, allow_sync_methods=True),
            max_network_retries=1,
        )

    def create(self, payment: Payment, title: str, email: str) -> Checkout:
        page = f"{settings.frontend_url}/orders/{payment.order_id}"
        session = _call(
            lambda: self.client.v1.checkout.sessions.create(
                params={
                    "mode": "payment",
                    "ui_mode": "hosted_page",
                    "integration_identifier": INTEGRATION,
                    "client_reference_id": str(payment.id),
                    "customer_email": email,
                    "line_items": [
                        {
                            "quantity": 1,
                            "price_data": {
                                "currency": payment.currency.lower(),
                                "unit_amount": payment.amount,
                                "product_data": {"name": title},
                            },
                        }
                    ],
                    "success_url": f"{page}?payment={payment.id}",
                    "cancel_url": page,
                    # From created_at, not from now: a retry must send identical parameters.
                    "expires_at": int((payment.created_at + SESSION_LIFETIME).timestamp()),
                },
                options={"idempotency_key": f"checkout-{payment.id}"},
            )
        )
        return Checkout(session.id, session.url)

    def browser_data(self, payment: Payment, title: str, name: str, email: str) -> dict[str, Any]:
        return {"url": payment.checkout_url}

    def verify_return(self, payment: Payment, proof: dict[str, str]) -> None:
        """Arriving at success_url proves nothing: anyone can type it. fetch() decides."""

    def fetch(self, payment: Payment) -> Snapshot:
        session = _call(
            lambda: self.client.v1.checkout.sessions.retrieve(
                payment.provider_ref or "",
                params={"expand": ["payment_intent.latest_charge"]},
            )
        )
        intent: Any = session.payment_intent  # an object, because of expand
        error = intent and intent.last_payment_error
        result = Snapshot(
            state=State.OPEN,
            payment_id=intent and intent.id,
            amount=session.amount_total or 0,
            currency=(session.currency or "").upper(),
            error=error and (getattr(error, "message", None) or getattr(error, "code", None)),
        )
        if session.payment_status == "paid":
            result.state = State.CAPTURED
            details = intent.latest_charge and intent.latest_charge.payment_method_details
            result.method = details and details.type
            found = _call(
                lambda: self.client.v1.refunds.list(
                    params={"payment_intent": intent.id, "limit": 100}
                )
            )
            result.refunds = [_read_refund(r) for r in found.data]
        elif session.status == "expired":
            result.state = State.CLOSED
        elif session.status == "complete":  # a slow method such as a bank debit
            failed = intent and intent.status in ("requires_payment_method", "canceled")
            result.state = State.CLOSED if failed else State.PROCESSING
        return result

    def capture(self, payment: Payment, held: Snapshot) -> None:
        """Checkout captures by itself, so fetch() never reports AUTHORIZED."""

    def close(self, payment: Payment) -> None:
        # Refused when already paid or expired; the next fetch() tells which.
        with suppress(GatewayRejected):
            _call(lambda: self.client.v1.checkout.sessions.expire(payment.provider_ref or ""))

    def refund(self, payment: Payment, refund: Refund) -> RefundSnapshot:
        return _read_refund(
            _call(
                lambda: self.client.v1.refunds.create(
                    params={
                        "payment_intent": payment.provider_payment_id or "",
                        "amount": refund.amount,
                        "metadata": {"refund_id": str(refund.id)},
                    },
                    options={"idempotency_key": f"refund-{refund.id}"},
                )
            )
        )

    def read_webhook(self, body: bytes, headers: dict[str, str]) -> Event:
        try:
            # Also refuses signatures older than five minutes, which stops replays.
            event = self.client.construct_event(
                body, headers.get("stripe-signature", ""), settings.stripe_webhook_secret
            )
        except (stripe.SignatureVerificationError, ValueError) as error:
            raise BadSignature from error
        thing: Any = event.data.object
        is_session = event.type.startswith("checkout.session.")
        ref = thing.id if is_session else getattr(thing, "payment_intent", None)
        return Event(id=event.id, type=event.type, ref=ref)
