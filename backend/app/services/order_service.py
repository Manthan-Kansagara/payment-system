"""Orders and stock. No payment provider is involved here."""

import uuid
from collections.abc import Mapping
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, not_found
from app.core.money import included_tax
from app.models import Order, OrderEvent, OrderItem, OrderStatus, Product, User, now
from app.services.jobs import enqueue


def log(db: Session, order_id: uuid.UUID, message: str) -> None:
    db.add(OrderEvent(order_id=order_id, message=message))


def lock(db: Session, order_id: uuid.UUID) -> Order:
    """Every change to an order, its payments and refunds starts here, so they form a queue."""
    return db.scalars(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def own_order(db: Session, user: User, order_id: uuid.UUID) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:  # 404 for both: do not reveal which ids exist
        raise not_found("Order")
    return order


def place(
    db: Session, user: User, key: str, basket: Mapping[uuid.UUID, int], expected_total: int
) -> Order:
    """Create the order and reserve its stock. The same key always gives the same order."""
    # One buyer's requests wait for each other. So a double click finds the first order, and
    # many requests at once cannot slip past the limits below.
    db.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    earlier = db.scalar(select(Order).where(Order.user_id == user.id, Order.idempotency_key == key))
    if earlier is not None:
        if {i.product_id: i.quantity for i in earlier.items} != dict(basket):
            raise AppError(409, "key_reused", "This idempotency key belongs to another basket")
        return earlier
    _check_limits(db, user, basket)

    order = Order(
        user_id=user.id,
        idempotency_key=key,
        currency=settings.currency,
        total=0,
        tax=0,
        expires_at=now() + timedelta(minutes=settings.order_minutes),
    )
    # Always in the same sequence. Two orders locking A then B, and B then A, would deadlock.
    for product_id in sorted(basket):
        quantity = basket[product_id]
        # Check and subtract in ONE statement: two buyers cannot both get the last one.
        product = db.scalars(
            update(Product)
            .where(Product.id == product_id, Product.active, Product.stock >= quantity)
            .values(stock=Product.stock - quantity)
            .returning(Product)
        ).one_or_none()
        if product is None:
            db.rollback()
            known = db.get(Product, product_id)
            name = known.name if known else "A product"
            raise AppError(409, "out_of_stock", f"{name} is not available in this quantity")
        line = product.price * quantity
        order.total += line
        order.tax += included_tax(line, product.tax_rate)
        order.items.append(
            OrderItem(
                product_id=product.id,
                name=product.name,
                unit_price=product.price,
                tax_rate=product.tax_rate,
                quantity=quantity,
            )
        )
    if order.total != expected_total:
        # The price comes from our database, never from the browser. The buyer's number is
        # only used to notice that the price changed while the page was open.
        db.rollback()
        raise AppError(409, "price_changed", "A price has changed. Check your basket again")
    db.add(order)
    db.flush()
    log(db, order.id, "Order placed, stock reserved")
    enqueue(db, "expire", order.id, run_at=order.expires_at)
    db.commit()
    return order


def _check_limits(db: Session, user: User, basket: Mapping[uuid.UUID, int]) -> None:
    """Reserving is free, so without limits one person could empty the shop."""
    mine = (Order.user_id == user.id, Order.status == OrderStatus.PENDING)
    waiting = db.scalar(select(func.count()).where(*mine)) or 0
    if waiting >= settings.max_open_orders:
        raise AppError(429, "too_many_open_orders", "Pay or cancel your open orders first")
    held = db.execute(
        select(OrderItem.product_id, func.sum(OrderItem.quantity))
        .join(Order, Order.id == OrderItem.order_id)
        .where(*mine, OrderItem.product_id.in_(basket))
        .group_by(OrderItem.product_id)
    )
    if any(basket[product] + units > settings.max_units for product, units in held):
        raise AppError(429, "too_many_units", "Pay or cancel your open orders first")


def release_stock(db: Session, order: Order) -> None:
    for item in sorted(order.items, key=lambda i: i.product_id):
        db.execute(
            update(Product)
            .where(Product.id == item.product_id)
            .values(stock=Product.stock + item.quantity)
        )
