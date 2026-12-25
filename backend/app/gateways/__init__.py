from app.core.config import settings
from app.core.errors import not_found
from app.gateways.base import Gateway
from app.gateways.razorpay import Razorpay
from app.gateways.stripe import Stripe

GATEWAYS: dict[str, Gateway] = {}
if settings.razorpay_key_id:
    GATEWAYS["razorpay"] = Razorpay()
if settings.stripe_secret_key:
    GATEWAYS["stripe"] = Stripe()


def gateway(name: str) -> Gateway:
    if name not in GATEWAYS:
        raise not_found("Payment provider")
    return GATEWAYS[name]
