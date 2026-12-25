from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Quantity = Annotated[int, Field(ge=1, le=20)]
Money = Annotated[int, Field(ge=1, le=100_000_000)]


class Out(BaseModel):
    """Only the listed fields leave the API."""

    model_config = ConfigDict(from_attributes=True)


class ProviderOut(Out):
    name: str
    label: str


class ConfigOut(BaseModel):
    shop: str
    currency: str
    auth_mode: str
    demo_payments: bool
    providers: list[ProviderOut]


class DemoLoginIn(BaseModel):
    user: Literal["asha", "meera", "ravi"]


class TokenOut(BaseModel):
    access_token: str


class MeOut(BaseModel):
    id: UUID
    name: str
    email: str
    is_admin: bool


class ProductOut(Out):
    id: UUID
    slug: str
    name: str
    description: str
    icon: str
    price: int
    tax_rate: int
    stock: int


class BasketLine(BaseModel):
    product_id: UUID
    quantity: Quantity


class OrderIn(BaseModel):
    items: Annotated[list[BasketLine], Field(min_length=1, max_length=50)]
    expected_total: Money


class ItemOut(Out):
    product_id: UUID
    name: str
    unit_price: int
    tax_rate: int
    quantity: int


class EventOut(Out):
    message: str
    created_at: datetime


class RefundOut(Out):
    id: UUID
    amount: int
    status: str
    created_at: datetime
    processed_at: datetime | None


class PaymentOut(Out):
    id: UUID
    provider: str
    status: str
    accepted: bool
    amount: int
    method: str | None
    last_error: str | None
    in_progress: bool
    created_at: datetime
    captured_at: datetime | None
    refunds: list[RefundOut]


class OrderLineOut(Out):
    id: UUID
    number: int
    status: str
    currency: str
    total: int
    amount_refunded: int
    created_at: datetime


class OrderOut(OrderLineOut):
    tax: int
    expires_at: datetime
    paid_at: datetime | None
    items: list[ItemOut]
    payments: list[PaymentOut]


class StartIn(BaseModel):
    provider: Annotated[str, Field(max_length=20)]


class CheckoutOut(BaseModel):
    payment_id: UUID
    provider: str
    url: str | None = None  # redirect checkout
    script: str | None = None  # popup checkout
    options: dict[str, Any] | None = None


class ConfirmIn(BaseModel):
    """What the popup gave the browser. Empty after a redirect or a closed popup."""

    razorpay_payment_id: Annotated[str, Field(max_length=100)] = ""
    razorpay_signature: Annotated[str, Field(max_length=200)] = ""


# --- admin ---------------------------------------------------------------------


class BuyerOut(Out):
    name: str
    email: str


class AdminOrderLineOut(OrderLineOut):
    user: BuyerOut


class AdminOrdersOut(BaseModel):
    orders: list[AdminOrderLineOut]
    total: int


class AdminRefundOut(RefundOut):
    reason: str
    error: str | None
    provider_refund_id: str | None


class AdminPaymentOut(PaymentOut):
    provider_ref: str | None
    provider_payment_id: str | None
    refunds: list[AdminRefundOut]  # type: ignore[assignment]


class AdminOrderOut(OrderOut):
    user: BuyerOut
    payments: list[AdminPaymentOut]  # type: ignore[assignment]
    events: list[EventOut]
    refundable: int = 0


class RefundIn(BaseModel):
    id: UUID  # chosen by the page: pressing the button twice refunds once
    amount: Money
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class SummaryOut(BaseModel):
    received: int
    refunded: int
    paid_orders: int
    waiting_orders: int
    refunds_in_progress: int
    failed_refunds: int
    failed_jobs: int


class JobOut(Out):
    id: UUID
    kind: str
    key: str
    attempts: int
    error: str | None
    failed_at: datetime | None


class WebhookOut(Out):
    provider: str
    type: str
    ref: str | None
    received_at: datetime
    result: str | None
