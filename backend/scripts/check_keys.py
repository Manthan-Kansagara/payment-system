"""Try your own TEST keys: python -m scripts.check_keys

Creates one unpaid checkout of Rs 100 at every configured provider and reads it back.
No money moves. Refuses live keys.
"""

import uuid
from datetime import UTC, datetime

from app.core.config import settings
from app.core.errors import AppError
from app.gateways import GATEWAYS
from app.models import Payment


def main() -> None:
    if settings.payment_backend != "real":
        raise SystemExit("Set PAYMENT_BACKEND=real and your test keys in .env first")
    if "_live_" in settings.razorpay_key_id + settings.stripe_secret_key:
        raise SystemExit("These are live keys. Use test keys here")
    failed = False
    for gate in GATEWAYS.values():
        payment = Payment(
            id=uuid.uuid4(),
            order_id=uuid.uuid4(),
            amount=10000,
            currency=settings.currency,
            created_at=datetime.now(UTC),
        )
        try:
            checkout = gate.create(payment, "Key check", "test@example.com")
            payment.provider_ref = checkout.ref
            print(f"{gate.label}: ok, {checkout.ref} is {gate.fetch(payment).state}")
            gate.close(payment)
        except AppError as error:
            failed = True
            print(f"{gate.label}: FAILED, {error}")
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
