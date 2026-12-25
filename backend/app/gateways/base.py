"""What the shop needs from a payment provider. Nothing outside this folder knows which one."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from app.core.errors import AppError
from app.models import Payment, Refund, RefundStatus


class GatewayUnavailable(AppError):
    """No clear answer: timeout, 5xx, rate limit, wrong key. The action MAY have happened."""

    def __init__(self, detail: str) -> None:
        super().__init__(502, "gateway_unavailable", "The payment provider did not answer")
        self.detail = detail

    def __str__(self) -> str:
        return self.detail


class GatewayRejected(AppError):
    """A clear no. Trying the same request again gives the same answer."""

    def __init__(self, detail: str) -> None:
        super().__init__(502, "gateway_rejected", "The payment provider refused the request")
        self.detail = detail

    def __str__(self) -> str:
        return self.detail


class BadSignature(AppError):
    def __init__(self) -> None:
        super().__init__(400, "bad_signature", "The signature does not match")


class State(StrEnum):
    OPEN = "open"  # nobody has paid yet
    PROCESSING = "processing"  # the buyer is done, the bank is not
    AUTHORIZED = "authorized"  # the bank holds the money until we capture it
    CAPTURED = "captured"
    CLOSED = "closed"  # can no longer be paid


@dataclass
class Checkout:
    """What the provider created and what the browser needs to continue."""

    ref: str
    url: str | None = None  # redirect checkout only


@dataclass
class RefundSnapshot:
    id: str
    amount: int
    status: RefundStatus
    our_id: str | None = None  # None: someone refunded in the provider's dashboard
    error: str | None = None


@dataclass
class Snapshot:
    """The truth about one checkout, as the provider sees it right now."""

    state: State
    payment_id: str | None = None
    amount: int = 0
    currency: str = ""
    method: str | None = None
    error: str | None = None  # why the latest attempt was declined
    # The latest attempt has no answer yet. Unlike PROCESSING, the buyer may also try again.
    unanswered: bool = False
    refunds: list[RefundSnapshot] = field(default_factory=list)


@dataclass
class Event:
    id: str
    type: str
    ref: str | None  # our provider_ref or provider_payment_id


class Gateway(Protocol):
    name: str
    label: str

    def create(self, payment: Payment, title: str, email: str) -> Checkout: ...

    def browser_data(self, payment: Payment, title: str, name: str, email: str) -> dict[str, Any]:
        """Data for the checkout page. Must contain no secret."""
        ...

    def verify_return(self, payment: Payment, proof: dict[str, str]) -> None:
        """Check what the browser brought back. Raises BadSignature."""
        ...

    def fetch(self, payment: Payment) -> Snapshot: ...

    def capture(self, payment: Payment, held: Snapshot) -> None: ...

    def close(self, payment: Payment) -> None:
        """Stop accepting money, where the provider allows it."""
        ...

    def refund(self, payment: Payment, refund: Refund) -> RefundSnapshot: ...

    def read_webhook(self, body: bytes, headers: dict[str, str]) -> Event:
        """Check the signature of the raw body, then read it. Raises BadSignature."""
        ...
