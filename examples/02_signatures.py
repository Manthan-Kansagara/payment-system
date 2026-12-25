"""The three signatures of an online payment, made and checked by hand."""

import hashlib
import hmac
import time

SECRET = "demo_secret"


def sign(message: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)  # always takes the same time


# 1. Razorpay checkout: the browser brings a payment id and a signature
order_id, payment_id = "order_OUR_DATABASE", "pay_123"
from_browser = sign(f"{order_id}|{payment_id}".encode())
print("checkout, right order:", same(sign(f"{order_id}|{payment_id}".encode()), from_browser))
print("checkout, other order:", same(sign(f"order_OTHER|{payment_id}".encode()), from_browser))

# 2. Razorpay webhook: the raw body is signed
body = b'{"event":"payment.captured","amount":49900}'
header = sign(body)
print("webhook, raw body:", same(sign(body), header))
print("webhook, one space added:", same(sign(body.replace(b":", b": ")), header))

# 3. Stripe webhook: time and body are signed, so an old message can be refused
moment = int(time.time())
header = f"t={moment},v1={sign(f'{moment}.'.encode() + body)}"


def check_stripe(body: bytes, header: str, now: float, tolerance: int = 300) -> str:
    parts = dict(p.split("=", 1) for p in header.split(","))
    if not same(sign(f"{parts['t']}.".encode() + body), parts["v1"]):
        return "refused, wrong signature"
    if now - int(parts["t"]) > tolerance:
        return "refused, too old"
    return "accepted"


print("stripe, now:", check_stripe(body, header, moment))
print("stripe, replayed after 10 minutes:", check_stripe(body, header, moment + 600))
print("stripe, changed amount:", check_stripe(body.replace(b"499", b"100"), header, moment))
