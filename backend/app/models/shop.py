import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Identity, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Created, Id
from app.models.payment import Payment


class User(Base):
    """A buyer. Sign-in lives in the auth system; here we keep only what an order needs."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # same id as in the auth system
    email: Mapped[str]
    name: Mapped[str]
    created_at: Mapped[Created]


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price >= 100", name="price"),  # Razorpay's minimum is Rs 1
        CheckConstraint("stock >= 0", name="stock"),  # the last guard against overselling
    )

    id: Mapped[Id]
    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    description: Mapped[str]
    icon: Mapped[str]
    price: Mapped[int]  # smallest unit, tax included
    tax_rate: Mapped[int]  # percent
    stock: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)


class OrderStatus(StrEnum):
    PENDING = "pending"  # stock is reserved, waiting for money
    PAID = "paid"
    REFUNDED = "refunded"  # all of it; a partial refund leaves the order paid
    CANCELLED = "cancelled"  # by the buyer or because time ran out


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),
        CheckConstraint("total > 0", name="total"),
        CheckConstraint("amount_refunded BETWEEN 0 AND total", name="refunded"),
    )

    id: Mapped[Id]
    number: Mapped[int] = mapped_column(Identity(start=1001), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    idempotency_key: Mapped[str]
    status: Mapped[OrderStatus] = mapped_column(default=OrderStatus.PENDING, index=True)
    currency: Mapped[str]
    total: Mapped[int]
    tax: Mapped[int]  # already inside total
    amount_refunded: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[Created]
    expires_at: Mapped[datetime]
    paid_at: Mapped[datetime | None]

    user: Mapped[User] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.name")
    payments: Mapped[list[Payment]] = relationship(order_by="Payment.created_at")
    events: Mapped[list["OrderEvent"]] = relationship(order_by="OrderEvent.id")


class OrderItem(Base):
    """A copy of the product as it was sold. Later price changes must not rewrite history."""

    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity"),)

    id: Mapped[Id]
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id"))
    name: Mapped[str]
    unit_price: Mapped[int]
    tax_rate: Mapped[int]
    quantity: Mapped[int]


class OrderEvent(Base):
    """What happened to an order, in order. Support reads this first."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    message: Mapped[str]
    created_at: Mapped[Created]
