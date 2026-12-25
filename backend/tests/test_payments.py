from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app.gateways import GATEWAYS
from app.gateways.base import GatewayUnavailable
from scripts import demo_gateway
from tests.conftest import Shop

both = pytest.mark.parametrize("provider", ["razorpay", "stripe"])


@both
def test_pay_and_come_back(shop: Shop, emails: list[Any], provider: str) -> None:
    order = shop.order()
    checkout = shop.start(order, provider)
    result = shop.at_gateway(checkout, "pay")
    proof = result.get("message", {}).get("data")
    assert shop.confirm(checkout, proof)["status"] == "paid"  # no webhook was needed
    shop.webhooks()  # and the webhook changes nothing
    order = shop.get(order, admin=True)
    assert order["payments"][0]["accepted"]
    assert shop.events(order).count("received") == 1
    assert emails == [("asha@example.com", f"Payment received for order #{order['number']}")]
    assert shop.stock(shop.tea) == 9


@both
def test_buyer_never_comes_back(shop: Shop, provider: str) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order, provider), "vanish")
    assert shop.get(order)["status"] == "pending"
    shop.webhooks()
    assert shop.get(order)["status"] == "paid"


@both
def test_webhook_is_lost_too(shop: Shop, provider: str) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order, provider), "vanish")
    shop.background()  # thrown away
    shop.time_passes("sync")
    assert shop.get(order)["status"] == "paid"


@both
def test_webhooks_repeated_and_out_of_order(shop: Shop, emails: list[Any], provider: str) -> None:
    order = shop.order()
    checkout = shop.start(order, provider)
    shop.at_gateway(checkout, "decline")
    shop.at_gateway(checkout, "pay")
    hooks = shop.background()
    for hook in [*reversed(hooks), *hooks, *hooks]:
        shop.post_hook(hook)
    shop.webhooks()
    assert shop.get(order)["status"] == "paid"
    assert len(emails) == 1
    seen = shop.call("GET", "/admin/webhooks", user="ravi")
    assert len(seen) == len(hooks)


@both
def test_decline_then_pay(shop: Shop, provider: str) -> None:
    order = shop.order()
    checkout = shop.start(order, provider)
    shop.at_gateway(checkout, "decline")
    shop.time_passes("sync")
    payment = shop.get(order)["payments"][0]
    assert (payment["status"], payment["last_error"]) == ("created", demo_gateway.DECLINED)
    assert shop.start(order, provider) == checkout  # the same checkout stays usable
    shop.at_gateway(checkout, "pay")
    shop.webhooks()
    assert shop.get(order)["payments"][0]["last_error"] is None


@both
def test_slow_bank(shop: Shop, provider: str) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order, provider), "slow")
    bank, demo_gateway.manual = demo_gateway.manual, []
    shop.time_passes("sync")
    order = shop.get(order)
    assert (order["status"], order["payments"][0]["in_progress"]) == ("pending", True)
    demo_gateway.manual = bank
    shop.webhooks()  # Razorpay: authorized, then captured by us
    order = shop.get(order)
    assert (order["status"], order["payments"][0]["in_progress"]) == ("paid", False)


def test_cancel_waits_for_a_slow_bank(shop: Shop) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order, "stripe"), "slow")
    reply = shop.call("POST", f"/orders/{order['id']}/cancel", status=409)
    assert reply["code"] == "payment_processing"
    shop.time_passes("expire")
    assert shop.get(order)["status"] == "pending"


def test_signature_must_belong_to_this_order(shop: Shop) -> None:
    """Pay for a cheap order, then show its valid proof for an expensive one."""
    cheap = shop.start(shop.order({shop.pot: 1}, total=11800))
    proof = shop.at_gateway(cheap, "pay")["message"]["data"]
    expensive_order = shop.order()
    expensive = shop.start(expensive_order)
    assert shop.confirm(expensive, proof, status=400)["code"] == "bad_signature"
    assert shop.confirm(expensive)["status"] == "pending"  # no proof: only asks the provider
    assert shop.get(expensive_order)["status"] == "pending"
    shop.confirm(cheap, proof, user="meera", status=404)


def test_typing_the_success_address_pays_nothing(shop: Shop) -> None:
    assert shop.confirm(shop.start(shop.order(), "stripe"))["status"] == "pending"


@both
def test_double_click_opens_one_checkout(shop: Shop, provider: str) -> None:
    order = shop.order()
    with ThreadPoolExecutor(6) as pool:
        opened = list(pool.map(lambda _: shop.start(order, provider), range(6)))
    assert all(o == opened[0] for o in opened)
    assert len(demo_gateway.orders) + len(demo_gateway.sessions) == 1


@both
def test_lost_answer_does_not_open_a_second_checkout(
    shop: Shop, provider: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = GATEWAYS[provider]
    real = gate.create

    def answer_lost(*args: Any) -> Any:
        real(*args)
        raise GatewayUnavailable("timeout")

    order = shop.order()
    monkeypatch.setattr(gate, "create", answer_lost)
    assert shop.start(order, provider, status=502)["code"] == "gateway_unavailable"
    monkeypatch.setattr(gate, "create", real)
    shop.start(order, provider)
    assert len(demo_gateway.orders) + len(demo_gateway.sessions) == 1


def test_paid_twice_in_two_tabs(shop: Shop) -> None:
    order = shop.order()
    first, second = shop.start(order), shop.start(order, "stripe")
    shop.at_gateway(first, "pay")
    shop.at_gateway(second, "pay")
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert (order["status"], order["amount_refunded"]) == ("paid", 0)
    assert [p["accepted"] for p in order["payments"]].count(True) == 1
    extra = next(p for p in order["payments"] if not p["accepted"])
    assert [(r["amount"], r["status"]) for r in extra["refunds"]] == [(50000, "processed")]
    assert "already paid" in extra["refunds"][0]["reason"]


def test_paying_closes_the_other_checkout(shop: Shop) -> None:
    order = shop.order()
    first, second = shop.start(order), shop.start(order, "stripe")
    shop.at_gateway(first, "pay")
    shop.webhooks()
    assert shop.at_gateway(second, "pay") == {"error": "This checkout is closed"}


def test_money_after_cancelling_goes_back(shop: Shop, emails: list[Any]) -> None:
    order = shop.order()
    checkout = shop.start(order)
    assert shop.call("POST", f"/orders/{order['id']}/cancel")["status"] == "cancelled"
    assert shop.stock(shop.tea) == 10
    shop.at_gateway(checkout, "pay")  # Razorpay orders cannot be closed
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert order["status"] == "cancelled"
    assert order["payments"][0]["refunds"][0]["status"] == "processed"
    assert shop.stock(shop.tea) == 10
    assert emails[-1][1] == f"Refund for order #{order['number']}"


def test_cancel_finds_a_payment_nobody_told_us_about(shop: Shop) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order), "vanish")
    assert shop.call("POST", f"/orders/{order['id']}/cancel")["status"] == "paid"
    assert shop.stock(shop.tea) == 9


def test_held_money_is_not_captured_for_a_dead_order(shop: Shop) -> None:
    order = shop.order()
    shop.at_gateway(shop.start(order), "slow")
    shop.call("POST", f"/orders/{order['id']}/cancel")
    shop.webhooks()
    assert [p["status"] for p in demo_gateway.payments.values()] == ["authorized"]
    assert shop.get(order)["status"] == "cancelled"


@both
def test_wrong_amount_is_sent_back(shop: Shop, provider: str) -> None:
    order = shop.order()
    checkout = shop.start(order, provider)
    for thing in demo_gateway.orders.values():
        thing["amount"] = 100
    for thing in demo_gateway.sessions.values():
        thing["amount_total"] = 100
    shop.at_gateway(checkout, "pay")
    shop.webhooks()
    order = shop.get(order, admin=True)
    assert order["status"] == "pending"
    assert order["payments"][0]["refunds"][0]["amount"] == 100
    shop.start(order, provider)  # the buyer can still pay properly


def test_time_runs_out(shop: Shop) -> None:
    order = shop.order()
    checkout = shop.start(order, "stripe")
    shop.time_passes("expire")
    order = shop.get(order)
    assert (order["status"], order["payments"][0]["status"]) == ("cancelled", "closed")
    assert shop.stock(shop.tea) == 10
    assert shop.at_gateway(checkout, "pay") == {"error": "This checkout is closed"}
    assert shop.start(order, status=409)["code"] == "not_payable"


def test_asking_again_about_a_paid_order_is_free(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    order = shop.order()
    checkout = shop.start(order)
    proof = shop.at_gateway(checkout, "pay")["message"]["data"]
    shop.confirm(checkout, proof)
    monkeypatch.setattr(GATEWAYS["razorpay"], "fetch", None)  # calling it would now crash
    assert shop.confirm(checkout, proof)["status"] == "paid"


def test_unknown_provider(shop: Shop) -> None:
    shop.start(shop.order(), "paypal", status=404)
