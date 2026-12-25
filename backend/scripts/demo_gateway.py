"""A stand-in for Razorpay and Stripe: uvicorn scripts.demo_gateway:app --port 8190

It answers the few API calls the shop makes, shows a checkout page and sends signed
webhooks, so the whole flow can be tried and tested without an account. Everything is
kept in memory. It moves no money and must never run in production.
"""

import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.core.config import DEMO_SECRET

logger = logging.getLogger("demo_gateway")
JSON = dict[str, Any]

WEBHOOKS = os.getenv("WEBHOOK_BASE_URL", "http://127.0.0.1:8100/api/webhooks")

orders: dict[str, JSON] = {}
payments: dict[str, JSON] = {}  # Razorpay payments
sessions: dict[str, JSON] = {}
intents: dict[str, JSON] = {}
refunds: dict[str, JSON] = {}
answers: dict[str, tuple[Any, JSON]] = {}  # idempotency key -> request and its answer

# Tests set this to a list: then nothing happens in the background and they decide when.
manual: list[tuple[str, bytes, dict[str, str]] | Callable[[], None]] | None = None

if os.getenv("APP_ENV") == "production":
    raise SystemExit("the demo gateway must not run in production")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def stamp() -> int:
    return int(time.time())


def later(seconds: float, action: Callable[[], None]) -> None:
    if manual is not None:
        manual.append(action)
        return
    timer = threading.Timer(seconds, action)
    timer.daemon = True
    timer.start()


def hmac_hex(message: bytes) -> str:
    return hmac.new(DEMO_SECRET.encode(), message, hashlib.sha256).hexdigest()


def deliver(provider: str, body: bytes, headers: dict[str, str], attempt: int = 1) -> None:
    try:
        reply = httpx.post(f"{WEBHOOKS}/{provider}", content=body, headers=headers, timeout=5)
        ok = reply.is_success
    except httpx.HTTPError:
        ok = False
    logger.info("webhook %s attempt %s: %s", provider, attempt, "ok" if ok else "failed")
    if not ok and attempt < 6:
        later(5 * 2**attempt, lambda: deliver(provider, body, headers, attempt + 1))


def send(provider: str, body: bytes, headers: dict[str, str]) -> None:
    headers = {"content-type": "application/json", **headers}
    if manual is not None:
        manual.append((provider, body, headers))
    else:
        later(1, lambda: deliver(provider, body, headers))


def error(status: int, text: str) -> JSONResponse:
    """One body that both client libraries can read."""
    detail = {"type": "invalid_request_error", "code": "BAD_REQUEST_ERROR"}
    return JSONResponse({"error": {**detail, "message": text, "description": text}}, status)


# --- the part that looks like Razorpay -------------------------------------------


def razorpay_event(kind: str, payment: JSON, refund: JSON | None = None) -> None:
    payload = {"payment": {"entity": payment}}
    if refund:
        payload["refund"] = {"entity": refund}
    body = json.dumps(
        {
            "entity": "event",
            "event": kind,
            "contains": list(payload),
            "payload": payload,
            "created_at": stamp(),
        }
    ).encode()
    send(
        "razorpay",
        body,
        {"X-Razorpay-Signature": hmac_hex(body), "X-Razorpay-Event-Id": new_id("evt")},
    )


@app.post("/v1/orders")
async def create_order(request: Request) -> Any:
    body = await request.json()
    if body["amount"] < 100:
        return error(400, "The amount must be at least INR 1.00")
    if any(o["receipt"] == body["receipt"] for o in orders.values()):
        return error(400, "Duplicate request. This request has already been processed.")
    order: JSON = {
        "id": new_id("order"),
        "entity": "order",
        "status": "created",
        "attempts": 0,
        **body,
    }
    orders[order["id"]] = order
    return order


@app.get("/v1/orders")
def find_orders(receipt: str) -> JSON:
    return {"items": [o for o in orders.values() if o["receipt"] == receipt]}


@app.get("/v1/orders/{order_id}/payments")
def order_payments(order_id: str) -> Any:
    if order_id not in orders:
        return error(400, "The id provided does not exist")
    return {"items": [p for p in payments.values() if p["order_id"] == order_id]}


def razorpay_payment(order_id: str, status: str, reason: str | None = None) -> JSON:
    order = orders[order_id]
    payment: JSON = {
        "id": new_id("pay"),
        "entity": "payment",
        "amount": order["amount"],
        "currency": order["currency"],
        "status": status,
        "captured": status == "captured",
        "order_id": order_id,
        "method": "upi",
        "error_description": reason,
        "created_at": stamp(),
    }
    payments[payment["id"]] = payment
    order["status"] = "paid" if status == "captured" else "attempted"
    return payment


@app.post("/v1/payments/{payment_id}/capture")
async def capture(payment_id: str, request: Request) -> Any:
    payment = payments[payment_id]
    if payment["status"] != "authorized":
        return error(400, "This payment has already been captured")
    if (await request.json())["amount"] != payment["amount"]:
        return error(400, "Capture amount must be equal to the amount authorized")
    payment.update(status="captured", captured=True)
    orders[payment["order_id"]]["status"] = "paid"
    razorpay_event("payment.captured", payment)
    return payment


@app.get("/v1/payments/{payment_id}/refunds")
def payment_refunds(payment_id: str) -> JSON:
    return {"items": [r for r in refunds.values() if r.get("payment_id") == payment_id]}


@app.post("/v1/payments/{payment_id}/refund")
async def razorpay_refund(payment_id: str, request: Request) -> Any:
    body = await request.json()
    key = request.headers.get("x-refund-idempotency")
    if key and key in answers:
        before, answer = answers[key]
        return answer if before == body else error(409, "Different request, same key")
    payment = payments[payment_id]
    left = payment["amount"] - refunded(payment_id)
    if body["amount"] > left:
        return error(400, "The refund amount provided is greater than amount captured")
    refund: JSON = {
        "id": new_id("rfnd"),
        "entity": "refund",
        "amount": body["amount"],
        "currency": payment["currency"],
        "payment_id": payment_id,
        "notes": body.get("notes") or [],
        "status": "pending",
        "created_at": stamp(),
    }
    refunds[refund["id"]] = refund
    if key:
        answers[key] = (body, dict(refund))

    def settle() -> None:
        refund["status"] = "processed"
        if refunded(payment_id) == payment["amount"]:
            payment["status"] = "refunded"
        razorpay_event("refund.processed", payment, refund)

    later(3, settle)
    return refund


def refunded(payment_id: str) -> int:
    return sum(
        r["amount"]
        for r in refunds.values()
        if payment_id in (r.get("payment_id"), r.get("payment_intent")) and r["status"] != "failed"
    )


# --- the part that looks like Stripe ---------------------------------------------


def stripe_event(kind: str, thing: JSON) -> None:
    event = {
        "id": new_id("evt"),
        "object": "event",
        "type": kind,
        "api_version": None,
        "created": stamp(),
        "livemode": False,
        "data": {"object": thing},
    }
    body = json.dumps(event).encode()
    moment = str(stamp())
    signature = hmac_hex(moment.encode() + b"." + body)
    send("stripe", body, {"Stripe-Signature": f"t={moment},v1={signature}"})


@app.post("/v1/checkout/sessions")
async def create_session(request: Request) -> Any:
    form = dict(await request.form())
    key = f"stripe:{request.headers.get('idempotency-key') or new_id('key')}"
    if key in answers:
        before, answer = answers[key]
        return answer if before == form else error(400, "Same key, different parameters")
    expires_at = int(str(form["expires_at"]))
    if not 30 * 60 <= expires_at - stamp() + 5 <= 24 * 3600:
        return error(400, "expires_at must be 30 minutes to 24 hours from now")
    session: JSON = {
        "id": new_id("cs_test"),
        "object": "checkout.session",
        "status": "open",
        "payment_status": "unpaid",
        "amount_total": int(str(form["line_items[0][price_data][unit_amount]"])),
        "currency": form["line_items[0][price_data][currency]"],
        "title": form["line_items[0][price_data][product_data][name]"],
        "success_url": form["success_url"],
        "cancel_url": form["cancel_url"],
        "expires_at": expires_at,
        "payment_intent": None,
    }
    session["url"] = str(request.base_url) + f"pay/{session['id']}"
    if browser := os.getenv("BROWSER_URL"):
        session["url"] = f"{browser}/pay/{session['id']}"
    sessions[session["id"]] = session
    answers[key] = (form, dict(session))
    return session


def current(session_id: str) -> JSON:
    session = sessions[session_id]
    if session["status"] == "open" and session["expires_at"] < stamp():
        session["status"] = "expired"
    return session


@app.get("/v1/checkout/sessions/{session_id}")
def get_session(session_id: str) -> Any:
    if session_id not in sessions:
        return error(404, "No such checkout session")
    session = current(session_id)
    # The shop always asks for the payment intent to be included.
    return {**session, "payment_intent": intents.get(session["payment_intent"] or "")}


@app.post("/v1/checkout/sessions/{session_id}/expire")
def expire_session(session_id: str) -> Any:
    session = current(session_id)
    if session["status"] != "open":
        return error(400, "Only open sessions can be expired")
    session["status"] = "expired"
    stripe_event("checkout.session.expired", session)
    return session


def intent_for(session: JSON) -> JSON:
    if session["payment_intent"] is None:
        intent: JSON = {
            "id": new_id("pi"),
            "object": "payment_intent",
            "status": "requires_payment_method",
            "last_payment_error": None,
            "latest_charge": None,
        }
        intents[intent["id"]] = intent
        session["payment_intent"] = intent["id"]
    return intents[str(session["payment_intent"])]


def stripe_paid(session: JSON) -> None:
    intent = intent_for(session)
    charge = {"object": "charge", "payment_method_details": {"type": "card"}}
    intent.update(status="succeeded", last_payment_error=None, latest_charge=charge)
    session.update(status="complete", payment_status="paid")


@app.post("/v1/refunds")
async def stripe_refund(request: Request) -> Any:
    form = dict(await request.form())
    key = f"stripe:{request.headers.get('idempotency-key') or new_id('key')}"
    if key in answers:
        before, answer = answers[key]
        return answer if before == form else error(400, "Same key, different parameters")
    intent_id, amount = str(form["payment_intent"]), int(str(form["amount"]))
    session = next(s for s in sessions.values() if s["payment_intent"] == intent_id)
    if amount > session["amount_total"] - refunded(intent_id):
        return error(400, "Refund amount is greater than unrefunded amount on charge")
    refund: JSON = {
        "id": new_id("re"),
        "object": "refund",
        "amount": amount,
        "currency": session["currency"],
        "payment_intent": intent_id,
        "status": "succeeded",
        "metadata": {"refund_id": form.get("metadata[refund_id]")},
    }
    refunds[refund["id"]] = refund
    answers[key] = (form, dict(refund))
    stripe_event("refund.created", refund)
    return refund


@app.get("/v1/refunds")
def list_refunds(payment_intent: str) -> JSON:
    found = [r for r in refunds.values() if r.get("payment_intent") == payment_intent]
    return {"object": "list", "data": found, "has_more": False, "url": "/v1/refunds"}


# --- the pages the buyer sees ----------------------------------------------------

DECLINED = "Your bank declined the payment"

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Demo gateway</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#eef1f6;color:#1d2433}
main{max-width:25rem;margin:0 auto;padding:1.5rem}
.note{background:#1d2433;color:#fff;padding:.5rem 1rem;border-radius:.4rem;font-size:.9rem}
h1{font-size:2rem;margin:1.2rem 0 0}p{margin:.2rem 0 1rem}
button{display:block;width:100%;text-align:left;font:inherit;padding:.8rem 1rem;margin:.6rem 0;
border:1px solid #aab3c5;border-radius:.4rem;background:#fff;color:inherit;cursor:pointer}
button:hover,button:focus-visible{border-color:#2450c8;outline:2px solid #2450c8}
button.main{background:#2450c8;border-color:#2450c8;color:#fff}small{display:block;opacity:.8}
#error{color:#a3121f;font-weight:600}
</style><main><div class="note">Demo gateway. No real money moves.</div>
<h1>__AMOUNT__</h1><p>__TITLE__</p><p id="error" role="alert"></p>
<button class="main" data-do="pay">Pay now<small>The normal case</small></button>
<button data-do="decline">Decline<small>The bank says no. You can try again</small></button>
<button data-do="vanish">Pay, then lose the connection
<small>The shop hears about it only from the webhook</small></button>
<button data-do="slow">Pay with a slow bank<small>Confirmed after 15 seconds</small></button>
<button data-do="back">Go back without paying</button></main>
<script>
const kind = "__KIND__", id = "__ID__";
const shop = new URLSearchParams(location.search).get("origin");
document.querySelectorAll("button").forEach(b => b.onclick = async () => {
  const reply = await fetch(`/demo/${kind}/${id}/${b.dataset.do}`, {method: "POST"});
  const result = await reply.json();
  document.getElementById("error").textContent = result.error || "";
  if (result.go) location.href = result.go;
  if (result.message) parent.postMessage(result.message, shop);
  if (result.end) document.querySelector("main").innerHTML = `<h1>${result.end}</h1>`;
});
</script></html>"""


def page(kind: str, key: str, amount: int, currency: str, title: str) -> HTMLResponse:
    text = PAGE.replace("__AMOUNT__", f"{html.escape(currency.upper())} {amount / 100:,.2f}")
    text = text.replace("__TITLE__", html.escape(title))
    return HTMLResponse(text.replace("__KIND__", kind).replace("__ID__", key))


@app.get("/v1/checkout.js")
def checkout_script(request: Request) -> Response:
    """The same small surface as Razorpay's script: new Razorpay(options), on, open."""
    script = """
(() => {
  const gateway = new URL(document.currentScript.src).origin;
  window.Razorpay = class {
    constructor(options) { this.options = options; this.listeners = {}; }
    on(name, action) { this.listeners[name] = action; }
    open() {
      const frame = document.createElement("iframe");
      frame.title = "Demo checkout";
      frame.src = `${gateway}/popup/${this.options.order_id}?origin=${location.origin}`;
      frame.style.cssText = "position:fixed;inset:0;margin:auto;width:min(27rem,96vw);" +
        "height:min(39rem,96vh);border:0;border-radius:12px;z-index:9999;" +
        "box-shadow:0 0 0 100vmax #000a;background:#fff";
      const close = () => { removeEventListener("message", hear); frame.remove(); };
      const hear = event => {
        if (event.origin !== gateway || event.source !== frame.contentWindow) return;
        const {type, data} = event.data;
        if (type === "failed") this.listeners["payment.failed"]?.({error: data});
        if (type === "paid") { close(); this.options.handler?.(data); }
        if (type === "closed") { close(); this.options.modal?.ondismiss?.(); }
      };
      addEventListener("message", hear);
      document.body.append(frame);
    }
  };
})();
"""
    return Response(script, media_type="text/javascript")


@app.get("/popup/{order_id}")
def popup(order_id: str) -> HTMLResponse:
    order = orders[order_id]
    title = (order.get("notes") or {}).get("order", "")
    return page("razorpay", order_id, order["amount"], order["currency"], title)


@app.get("/pay/{session_id}")
def hosted(session_id: str) -> HTMLResponse:
    session = current(session_id)
    if session["status"] != "open":
        return HTMLResponse("<h1>This checkout is closed.</h1>", 410)
    return page(
        "stripe", session_id, session["amount_total"], session["currency"], session["title"]
    )


@app.post("/demo/razorpay/{order_id}/{action}")
def razorpay_action(order_id: str, action: str) -> JSON:
    if action == "back":
        return {"message": {"type": "closed"}}
    if orders[order_id]["status"] == "paid":
        return {"error": "This order is already paid"}
    if action == "decline":
        payment = razorpay_payment(order_id, "failed", DECLINED)
        razorpay_event("payment.failed", payment)
        return {
            "error": DECLINED,
            "message": {"type": "failed", "data": {"description": DECLINED}},
        }
    if action == "slow":
        payment = razorpay_payment(order_id, "created")

        def bank_confirms() -> None:
            payment["status"] = "authorized"
            razorpay_event("payment.authorized", payment)

        later(15, bank_confirms)
        return {"message": {"type": "closed"}}
    payment = razorpay_payment(order_id, "captured")
    razorpay_event("payment.captured", payment)
    if action == "vanish":
        return {"end": "Paid. The connection to the shop is gone: close this browser tab."}
    proof = {
        "razorpay_payment_id": payment["id"],
        "razorpay_order_id": order_id,
        "razorpay_signature": hmac_hex(f"{order_id}|{payment['id']}".encode()),
    }
    return {"message": {"type": "paid", "data": proof}}


@app.post("/demo/stripe/{session_id}/{action}")
def stripe_action(session_id: str, action: str) -> JSON:
    session = current(session_id)
    if action == "back":
        return {"go": session["cancel_url"]}
    if session["status"] != "open":
        return {"error": "This checkout is closed"}
    if action == "decline":
        intent_for(session)["last_payment_error"] = {"message": DECLINED}
        return {"error": DECLINED}
    if action == "slow":
        intent_for(session)["status"] = "processing"
        session["status"] = "complete"
        stripe_event("checkout.session.completed", session)

        def bank_confirms() -> None:
            stripe_paid(session)
            stripe_event("checkout.session.async_payment_succeeded", session)

        later(15, bank_confirms)
        return {"go": session["success_url"]}
    stripe_paid(session)
    stripe_event("checkout.session.completed", session)
    if action == "vanish":
        return {"end": "Paid. The connection to the shop is gone: close this browser tab."}
    return {"go": session["success_url"]}
