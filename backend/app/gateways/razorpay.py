"""Razorpay Standard Checkout: a popup on our own page.

Orders, payments and refunds: https://razorpay.com/docs/api/
"""

import hashlib
import hmac
import json
from typing import Any

import httpx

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

JSON = dict[str, Any]


def sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _check(secret: str, message: bytes, signature: str) -> None:
    # compare_digest takes the same time wherever the first difference is.
    if not hmac.compare_digest(sign(secret, message).encode(), signature.encode()):
        raise BadSignature


def _read_refund(item: JSON) -> RefundSnapshot:
    notes = item.get("notes") or {}  # an empty list when there are none
    return RefundSnapshot(
        id=item["id"],
        amount=item["amount"],
        status=RefundStatus(item["status"]),  # pending, processed or failed
        our_id=notes.get("refund_id") if isinstance(notes, dict) else None,
    )


class Razorpay:
    name = "razorpay"
    label = "Razorpay"

    def __init__(self) -> None:
        if settings.payment_backend == "demo":
            api = settings.demo_gateway_server_url
            self.script = f"{settings.demo_gateway_browser_url}/v1/checkout.js"
        else:
            api = "https://api.razorpay.com"
            self.script = "https://checkout.razorpay.com/v1/checkout.js"
        self.http = httpx.Client(
            base_url=f"{api}/v1",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            timeout=10,
        )

    def _call(
        self,
        method: str,
        path: str,
        body: JSON | None = None,
        headers: dict[str, str] | None = None,
    ) -> JSON:
        try:
            reply = self.http.request(method, path, json=body, headers=headers)
        except httpx.HTTPError as error:
            raise GatewayUnavailable(f"razorpay: {type(error).__name__}") from error
        if reply.is_success:
            result: JSON = reply.json()
            return result
        try:
            detail = reply.json()["error"]["description"]
        except (ValueError, KeyError, TypeError):
            detail = "no details"
        message = f"razorpay {reply.status_code}: {detail}"
        # 401 is our own wrong key, 409 a twin request still running, 429 a rate limit.
        # Two refunds of one payment at the same moment: a 400 that only means "not now".
        busy = "operation is in progress" in str(detail)
        if reply.status_code in (400, 404, 422) and not busy:
            raise GatewayRejected(message)
        raise GatewayUnavailable(message)

    def create(self, payment: Payment, title: str, email: str) -> Checkout:
        receipt = payment.id.hex  # at most 40 characters, unique per account
        body = {
            "amount": payment.amount,
            "currency": payment.currency,
            "receipt": receipt,
            "notes": {"order": title},
        }
        try:
            return Checkout(self._call("POST", "/orders", body)["id"])
        except GatewayRejected:
            # Perhaps an earlier try did reach Razorpay and only its answer was lost.
            found = self._call("GET", f"/orders?receipt={receipt}")["items"]
            if not found:
                raise
            return Checkout(found[0]["id"])

    def browser_data(self, payment: Payment, title: str, name: str, email: str) -> dict[str, Any]:
        return {
            "script": self.script,
            "options": {
                "key": settings.razorpay_key_id,  # the public half
                "order_id": payment.provider_ref,
                "amount": payment.amount,
                "currency": payment.currency,
                "name": settings.app_name,
                "description": title,
                "prefill": {"name": name, "email": email},
            },
        }

    def verify_return(self, payment: Payment, proof: dict[str, str]) -> None:
        # The order id comes from OUR database. With the browser's copy, a buyer could
        # present the valid signature of another, cheaper order.
        message = f"{payment.provider_ref}|{proof.get('razorpay_payment_id', '')}"
        _check(settings.razorpay_key_secret, message.encode(), proof.get("razorpay_signature", ""))

    def fetch(self, payment: Payment) -> Snapshot:
        tries = self._call("GET", f"/orders/{payment.provider_ref}/payments")["items"]
        # `captured` stays true after a refund, while the status becomes "refunded".
        captured = next((t for t in tries if t["captured"]), None)
        if captured:
            return self._read(captured, State.CAPTURED)
        held = next((t for t in tries if t["status"] == "authorized"), None)
        if held:
            return self._read(held, State.AUTHORIZED)
        latest = max(tries, key=lambda t: t["created_at"], default=None)
        # A declined card leaves the order open: the buyer can try another one.
        if latest is None:
            return Snapshot(State.OPEN)
        return Snapshot(
            State.OPEN,
            error=latest.get("error_description"),
            unanswered=latest["status"] == "created",
        )

    def _read(self, item: JSON, state: State) -> Snapshot:
        refunds = []
        if state is State.CAPTURED:
            refunds = self._call("GET", f"/payments/{item['id']}/refunds?count=100")["items"]
        return Snapshot(
            state=state,
            payment_id=item["id"],
            amount=item["amount"],
            currency=item["currency"],
            method=item["method"],
            refunds=[_read_refund(r) for r in refunds],
        )

    def capture(self, payment: Payment, held: Snapshot) -> None:
        body = {"amount": held.amount, "currency": held.currency}
        self._call("POST", f"/payments/{held.payment_id}/capture", body)

    def close(self, payment: Payment) -> None:
        """Razorpay orders cannot be closed. A late payment is refunded automatically."""

    def refund(self, payment: Payment, refund: Refund) -> RefundSnapshot:
        body = {
            "amount": refund.amount,
            "speed": "normal",
            "notes": {"refund_id": str(refund.id)},
        }
        path = f"/payments/{payment.provider_payment_id}/refund"
        return _read_refund(self._call("POST", path, body, {"X-Refund-Idempotency": refund.id.hex}))

    def read_webhook(self, body: bytes, headers: dict[str, str]) -> Event:
        _check(settings.razorpay_webhook_secret, body, headers.get("x-razorpay-signature", ""))
        data = json.loads(body)
        payload = data.get("payload", {})
        ref = payload.get("payment", {}).get("entity", {}).get("order_id")
        ref = ref or payload.get("order", {}).get("entity", {}).get("id")
        # Razorpay also sends x-razorpay-event-id, but the signature does not cover it. With
        # a hash of the signed body, nobody can replay an old event as a new one.
        event_id = hashlib.sha256(body).hexdigest()
        return Event(id=event_id, type=data["event"], ref=ref)
