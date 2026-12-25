import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Created, Id


class PaymentStatus(StrEnum):
    CREATED = "created"  # the buyer can still pay
    CAPTURED = "captured"  # we have the money. Never goes back; refunds are separate rows
    CLOSED = "closed"  # expired or given up


class Payment(Base):
    """One checkout at one provider. Declined cards inside it are attempts, not new rows."""

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "provider_ref"),
        CheckConstraint("amount > 0", name="amount"),
        # A double click cannot open two checkouts at the same provider.
        Index(
            "uq_payments_open",
            "order_id",
            "provider",
            unique=True,
            postgresql_where=text("status = 'created'"),
        ),
        # At most one payment pays for an order. The database itself refuses a second one.
        Index("uq_payments_accepted", "order_id", unique=True, postgresql_where=text("accepted")),
    )

    id: Mapped[Id]
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    provider: Mapped[str]
    status: Mapped[PaymentStatus] = mapped_column(default=PaymentStatus.CREATED)
    accepted: Mapped[bool] = mapped_column(default=False)  # this one paid for the order
    amount: Mapped[int]
    currency: Mapped[str]
    provider_ref: Mapped[str | None]  # Razorpay order_..., Stripe cs_...
    provider_payment_id: Mapped[str | None] = mapped_column(index=True)  # pay_... or pi_...
    checkout_url: Mapped[str | None]
    method: Mapped[str | None]
    last_error: Mapped[str | None]
    in_progress: Mapped[bool] = mapped_column(default=False)  # the bank has not answered yet
    created_at: Mapped[Created]
    captured_at: Mapped[datetime | None]

    refunds: Mapped[list["Refund"]] = relationship(order_by="Refund.created_at")


class RefundStatus(StrEnum):
    QUEUED = "queued"  # decided by us, not yet confirmed by the provider
    PENDING = "pending"
    PROCESSED = "processed"
    FAILED = "failed"


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (CheckConstraint("amount > 0", name="amount"),)

    id: Mapped[Id]
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), index=True)
    amount: Mapped[int]
    status: Mapped[RefundStatus] = mapped_column(default=RefundStatus.QUEUED)
    reason: Mapped[str]
    provider_refund_id: Mapped[str | None] = mapped_column(unique=True)
    error: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))  # empty: automatic
    created_at: Mapped[Created]
    processed_at: Mapped[datetime | None]


class WebhookEvent(Base):
    """Proof that an event arrived, and the guard against handling it twice.

    The body holds names, emails and phone numbers. We ask the provider for the
    truth anyway, so only the reference is kept.
    """

    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)

    id: Mapped[Id]
    provider: Mapped[str]
    event_id: Mapped[str]
    type: Mapped[str]
    ref: Mapped[str | None]
    received_at: Mapped[Created]
    result: Mapped[str | None]


class Job(Base):
    """Work to do after a commit. Written in the same transaction as the change that needs it,
    so it cannot be lost and cannot exist without that change (transactional outbox)."""

    __tablename__ = "jobs"
    __table_args__ = (
        # Asking twice for the same waiting work gives one job.
        Index(
            "uq_jobs_waiting",
            "kind",
            "key",
            unique=True,
            postgresql_where=text("done_at IS NULL AND failed_at IS NULL"),
        ),
        Index(
            "ix_jobs_due",
            "run_at",
            postgresql_where=text("done_at IS NULL AND failed_at IS NULL"),
        ),
    )

    id: Mapped[Id]
    kind: Mapped[str]
    key: Mapped[str]
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    run_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]
    created_at: Mapped[Created]
    done_at: Mapped[datetime | None]
    failed_at: Mapped[datetime | None]  # gave up; a person must look
