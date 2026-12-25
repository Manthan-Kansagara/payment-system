import uuid

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.gateways import gateway
from app.models import Payment, WebhookEvent
from app.services import payment_service
from app.services.jobs import enqueue


def receive(db: Session, provider: str, body: bytes, headers: dict[str, str]) -> None:
    """Check, store, answer. The provider waits only seconds, so the work happens later."""
    event = gateway(provider).read_webhook(body, headers)
    event_id = db.scalar(
        insert(WebhookEvent)
        .values(provider=provider, event_id=event.id, type=event.type, ref=event.ref)
        .on_conflict_do_nothing(index_elements=["provider", "event_id"])
        .returning(WebhookEvent.id)
    )
    if event_id is not None:  # None: this event was delivered before
        enqueue(db, "webhook", event_id)
    db.commit()


def process(db: Session, event_id: uuid.UUID) -> None:
    event = db.get_one(WebhookEvent, event_id)
    payment = event.ref and db.scalar(
        select(Payment).where(
            Payment.provider == event.provider,
            or_(Payment.provider_ref == event.ref, Payment.provider_payment_id == event.ref),
        )
    )
    if payment:
        payment_service.sync(db, payment.id)
        event.result = "processed"
    else:  # for example another shop that uses the same provider account
        event.result = "ignored: not one of our payments"
    db.commit()
