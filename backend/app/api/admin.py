from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select

from app.api.deps import Admin, Db, get_admin
from app.core.errors import not_found
from app.models import (
    Job,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
    User,
    WebhookEvent,
    now,
)
from app.schemas import (
    AdminOrderOut,
    AdminOrdersOut,
    AdminRefundOut,
    JobOut,
    RefundIn,
    SummaryOut,
    WebhookOut,
)
from app.services import payment_service

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(get_admin)])


@router.get("/summary")
def summary(db: Db) -> SummaryOut:
    def one(query: Any) -> int:
        return int(db.scalar(query) or 0)

    def orders(status: OrderStatus) -> int:
        return one(select(func.count()).where(Order.status == status))

    def refunds(*status: RefundStatus) -> int:
        return one(select(func.count()).where(Refund.status.in_(status)))

    captured = Payment.status == PaymentStatus.CAPTURED
    processed = Refund.status == RefundStatus.PROCESSED
    return SummaryOut(
        # Includes double payments, so received minus refunded matches the provider.
        received=one(select(func.sum(Payment.amount)).where(captured)),
        refunded=one(select(func.sum(Refund.amount)).where(processed)),
        paid_orders=orders(OrderStatus.PAID),
        waiting_orders=orders(OrderStatus.PENDING),
        refunds_in_progress=refunds(RefundStatus.QUEUED, RefundStatus.PENDING),
        failed_refunds=refunds(RefundStatus.FAILED),
        failed_jobs=one(select(func.count()).where(Job.failed_at.is_not(None))),
    )


@router.get("/orders")
def orders(
    db: Db,
    status: OrderStatus | None = None,
    q: Annotated[str, Query(max_length=100, pattern=r"^[^\x00]*$")] = "",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
) -> AdminOrdersOut:
    query = select(Order).join(User)
    if status:
        query = query.where(Order.status == status)
    if q := q.strip().removeprefix("#"):
        match = [User.email.icontains(q, autoescape=True), User.name.icontains(q, autoescape=True)]
        if q.isdecimal() and len(q) < 10:
            match.append(Order.number == int(q))
        # Support often gets only a payment id from the buyer's bank or the provider.
        paid = select(Payment.order_id).where(
            or_(Payment.provider_payment_id == q, Payment.provider_ref == q)
        )
        query = query.where(or_(*match, Order.id.in_(paid)))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Order.number.desc()).offset((page - 1) * 20).limit(20)).all()
    return AdminOrdersOut.model_validate({"orders": rows, "total": total}, from_attributes=True)


@router.get("/orders/{order_id}")
def order(order_id: UUID, db: Db) -> AdminOrderOut:
    row = db.get(Order, order_id)
    if row is None:
        raise not_found("Order")
    result = AdminOrderOut.model_validate(row)
    accepted = next((p for p in row.payments if p.accepted), None)
    result.refundable = payment_service.refundable(accepted) if accepted else 0
    return result


@router.post("/orders/{order_id}/refunds", status_code=202, response_model=AdminRefundOut)
def refund(order_id: UUID, body: RefundIn, admin: Admin, db: Db) -> Any:
    return payment_service.refund_order(db, admin, order_id, body.amount, body.reason, body.id)


@router.get("/jobs/failed", response_model=list[JobOut])
def failed_jobs(db: Db) -> Any:
    query = select(Job).where(Job.failed_at.is_not(None)).order_by(Job.failed_at.desc()).limit(50)
    return db.scalars(query).all()


@router.post("/jobs/{job_id}/retry", status_code=204)
def retry_job(job_id: UUID, db: Db) -> None:
    job = db.get(Job, job_id, with_for_update=True)
    if job is None or job.failed_at is None:
        raise not_found("Failed job")
    twin = db.scalar(
        select(Job.id).where(
            Job.kind == job.kind,
            Job.key == job.key,
            Job.done_at.is_(None),
            Job.failed_at.is_(None),
        )
    )
    if twin:  # the same work is already waiting
        job.done_at, job.failed_at = now(), None
    else:
        # Keep attempts above zero: a refund must check for its earlier self first.
        job.failed_at, job.run_at, job.attempts = None, now(), 1
    db.commit()


@router.get("/webhooks", response_model=list[WebhookOut])
def webhooks(db: Db) -> Any:
    query = select(WebhookEvent).order_by(WebhookEvent.received_at.desc()).limit(50)
    return db.scalars(query).all()
