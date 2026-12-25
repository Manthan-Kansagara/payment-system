import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app.gateways import GATEWAYS
from app.gateways.base import GatewayUnavailable
from app.services import payment_service
from scripts import demo_gateway
from tests.conftest import Shop

both = pytest.mark.parametrize("provider", ["razorpay", "stripe"])


@both
def test_partial_then_rest(shop: Shop, emails: list[Any], provider: str) -> None:
    order = shop.paid(provider)
    assert shop.refund(order, 20000)["status"] == "queued"
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert (order["status"], order["amount_refunded"], order["refundable"]) == (
        "paid",
        20000,
        30000,
    )
    assert shop.refund(order, 30001, status=409)["code"] == "refund_too_large"
    shop.refund(order, 30000)
    shop.webhooks()
    order = shop.get(order)
    assert (order["status"], order["amount_refunded"]) == ("refunded", 50000)
    assert [e[1].split()[0] for e in emails] == ["Payment", "Refund", "Refund"]
    summary = shop.call("GET", "/admin/summary", user="ravi")
    assert (summary["received"], summary["refunded"]) == (50000, 50000)


def test_double_click_refunds_once(shop: Shop) -> None:
    order = shop.paid()
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda _: shop.refund(order, 10000, id=key), range(5)))
    shop.webhooks()
    assert shop.get(order)["amount_refunded"] == 10000
    shop.refund(order, 20000, id=key, status=409)


def test_two_admins_cannot_refund_too_much(shop: Shop) -> None:
    order = shop.paid()

    def ask(_: int) -> int:
        body = {"id": str(uuid.uuid4()), "amount": 30000, "reason": "test"}
        from app.core.identity import demo_token

        headers = {"Authorization": f"Bearer {demo_token('ravi')}"}
        path = f"/api/admin/orders/{order['id']}/refunds"
        return shop.http.post(path, json=body, headers=headers).status_code

    with ThreadPoolExecutor(5) as pool:
        assert sorted(pool.map(ask, range(5))) == [202, 409, 409, 409, 409]


@both
@pytest.mark.parametrize("keys_forgotten", [False, True])
def test_lost_answer_does_not_refund_twice(
    shop: Shop, provider: str, keys_forgotten: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    order = shop.paid(provider)
    gate = GATEWAYS[provider]
    real = gate.refund

    def answer_lost(*args: Any) -> Any:
        real(*args)
        raise GatewayUnavailable("timeout")

    monkeypatch.setattr(gate, "refund", answer_lost)
    shop.refund(order, 10000)
    shop.time_passes("refund")
    shop.background()
    monkeypatch.setattr(gate, "refund", real)
    if keys_forgotten:
        demo_gateway.answers.clear()
    shop.time_passes("refund")
    shop.webhooks()
    shop.time_passes("sync")
    assert len(demo_gateway.refunds) == 1
    assert shop.get(order)["amount_refunded"] == 10000


def test_provider_says_no(shop: Shop) -> None:
    order = shop.paid()
    next(iter(demo_gateway.payments.values()))["amount"] = 5000  # it knows of less money
    shop.refund(order, 10000)
    shop.webhooks()
    order = shop.get(order, admin=True)
    refund = order["payments"][0]["refunds"][0]
    assert refund["status"] == "failed"
    assert "greater than amount captured" in refund["error"]
    assert (order["status"], order["refundable"]) == ("paid", 50000)


@both
def test_refund_made_in_the_dashboard(shop: Shop, provider: str) -> None:
    order = shop.paid(provider)
    if provider == "razorpay":
        payment = next(iter(demo_gateway.payments.values()))
        refund = {"id": "rfnd_x", "payment_id": payment["id"], "notes": []}
        demo_gateway.refunds["rfnd_x"] = {**refund, "amount": 700, "status": "processed"}
        demo_gateway.razorpay_event("refund.processed", payment, demo_gateway.refunds["rfnd_x"])
    else:
        intent = next(iter(demo_gateway.intents))
        demo_gateway.refunds["re_x"] = {
            "id": "re_x",
            "object": "refund",
            "payment_intent": intent,
            "metadata": {},
            "amount": 700,
            "status": "succeeded",
        }
        demo_gateway.stripe_event("refund.created", demo_gateway.refunds["re_x"])
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert order["amount_refunded"] == 700
    assert "dashboard" in order["payments"][0]["refunds"][0]["reason"]


def test_bank_returns_a_finished_refund(shop: Shop, db: Any) -> None:
    order = shop.paid("stripe")
    shop.refund(order, 50000)
    shop.webhooks()
    assert shop.get(order)["status"] == "refunded"
    next(iter(demo_gateway.refunds.values()))["status"] = "failed"
    payment_service.sync(db, uuid.UUID(order["payments"][0]["id"]))
    order = shop.get(order, admin=True)
    assert (order["status"], order["amount_refunded"], order["refundable"]) == ("paid", 0, 50000)


def test_unpaid_order_has_nothing_to_refund(shop: Shop) -> None:
    shop.refund(shop.order(), 100, status=409)
