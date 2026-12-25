from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header
from sqlalchemy import select

from app.api.deps import Db, Me
from app.core.config import settings
from app.core.errors import AppError, not_found
from app.core.identity import demo_token
from app.gateways import GATEWAYS, gateway
from app.models import Order, PaymentStatus, Product
from app.schemas import (
    CheckoutOut,
    ConfigOut,
    ConfirmIn,
    DemoLoginIn,
    MeOut,
    OrderIn,
    OrderLineOut,
    OrderOut,
    ProductOut,
    ProviderOut,
    StartIn,
    TokenOut,
)
from app.services import order_service, payment_service

router = APIRouter()

Key = Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=100)]


@router.get("/config", tags=["shop"])
def config() -> ConfigOut:
    return ConfigOut(
        shop=settings.app_name,
        currency=settings.currency,
        auth_mode=settings.auth_mode,
        demo_payments=settings.payment_backend == "demo",
        providers=[ProviderOut(name=g.name, label=g.label) for g in GATEWAYS.values()],
    )


@router.post("/demo-login", tags=["shop"])
def demo_login(body: DemoLoginIn) -> TokenOut:
    if settings.auth_mode != "demo":
        raise not_found("Page")
    return TokenOut(access_token=demo_token(body.user))


@router.get("/me", tags=["shop"])
def me(me: Me) -> MeOut:
    return MeOut(id=me.user.id, name=me.user.name, email=me.user.email, is_admin=me.is_admin)


@router.get("/products", tags=["shop"], response_model=list[ProductOut])
def products(db: Db) -> Any:
    return db.scalars(select(Product).where(Product.active).order_by(Product.name)).all()


@router.post("/orders", tags=["orders"], status_code=201, response_model=OrderOut)
def place_order(body: OrderIn, key: Key, me: Me, db: Db) -> Any:
    basket = {line.product_id: line.quantity for line in body.items}
    if len(basket) != len(body.items):
        raise AppError(422, "invalid_input", "List each product once")
    return order_service.place(db, me.user, key, basket, body.expected_total)


@router.get("/orders", tags=["orders"], response_model=list[OrderLineOut])
def my_orders(me: Me, db: Db) -> Any:
    return db.scalars(
        select(Order).where(Order.user_id == me.user.id).order_by(Order.number.desc()).limit(100)
    ).all()


@router.get("/orders/{order_id}", tags=["orders"], response_model=OrderOut)
def my_order(order_id: UUID, me: Me, db: Db) -> Any:
    return order_service.own_order(db, me.user, order_id)


@router.post("/orders/{order_id}/cancel", tags=["orders"], response_model=OrderOut)
def cancel_order(order_id: UUID, me: Me, db: Db) -> Any:
    order_service.own_order(db, me.user, order_id)
    return payment_service.cancel(db, order_id, "by the buyer")


@router.post("/orders/{order_id}/payments", tags=["payments"])
def start_payment(order_id: UUID, body: StartIn, me: Me, db: Db) -> CheckoutOut:
    return CheckoutOut(**payment_service.start(db, me.user, order_id, body.provider))


@router.post("/payments/{payment_id}/confirm", tags=["payments"], response_model=OrderOut)
def confirm_payment(payment_id: UUID, body: ConfirmIn, me: Me, db: Db) -> Any:
    """The buyer is back. Ask the provider now instead of waiting for the webhook.

    A proof must be genuine, but it is never enough: only `sync` can mark an order as paid.
    """
    payment = payment_service.own_payment(db, me.user, payment_id)
    if body.razorpay_payment_id:
        gateway(payment.provider).verify_return(payment, body.model_dump())
    if payment.status is not PaymentStatus.CAPTURED:  # otherwise there is nothing to learn
        payment_service.sync(db, payment.id)
    return db.get_one(Order, payment.order_id, populate_existing=True)
