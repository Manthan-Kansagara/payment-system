import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.money import included_tax, show
from tests.conftest import Shop


@pytest.mark.parametrize(
    ("amount", "rate", "tax"),
    [(11800, 18, 1800), (10500, 5, 500), (34900, 5, 1662), (100, 0, 0), (1900, 18, 290)],
)
def test_tax_is_inside_the_price(amount: int, rate: int, tax: int) -> None:
    assert included_tax(amount, rate) == tax


def test_money_for_people() -> None:
    assert show(123456789, "INR") == "₹12,34,567.89"
    assert show(5, "INR") == "₹0.05"
    assert show(100000, "INR") == "₹1,000.00"
    assert show(123456789, "USD") == "USD 1,234,567.89"


def test_order_reserves_stock_and_adds_up(shop: Shop) -> None:
    order = shop.order({shop.tea: 2, shop.pot: 1}, total=111800)
    assert (order["status"], order["total"], order["tax"]) == ("pending", 111800, 4762 + 1800)
    assert (shop.stock(shop.tea), shop.stock(shop.pot)) == (8, 9)


def test_browser_cannot_choose_the_price(shop: Shop) -> None:
    assert shop.order(total=1, status=409)["code"] == "price_changed"
    assert shop.stock(shop.tea) == 10


def test_out_of_stock_changes_nothing(shop: Shop) -> None:
    body = shop.order({shop.tea: 1, shop.pot: 11}, total=1, status=409)
    assert body["code"] == "out_of_stock"
    assert (shop.stock(shop.tea), shop.stock(shop.pot)) == (10, 10)


def test_same_key_same_order(shop: Shop) -> None:
    key = uuid.uuid4().hex
    first = shop.order(key=key)
    assert shop.order(key=key)["id"] == first["id"]
    assert shop.stock(shop.tea) == 9
    other = shop.order({shop.pot: 1}, total=11800, key=key, status=409)
    assert other["code"] == "key_reused"


def test_double_click_at_the_same_moment(shop: Shop) -> None:
    key = uuid.uuid4().hex
    with ThreadPoolExecutor(8) as pool:
        orders = list(pool.map(lambda _: shop.order(key=key), range(8)))
    assert len({o["id"] for o in orders}) == 1
    assert shop.stock(shop.tea) == 9


def test_last_item_is_sold_once(shop: Shop) -> None:
    last = shop.product("last", 10000, 5, stock=1)

    def buy(user: str) -> int:
        lines = [{"product_id": str(last), "quantity": 1}]
        reply = shop.http.post(
            "/api/orders",
            json={"items": lines, "expected_total": 10000},
            headers={
                "Authorization": f"Bearer {_token(user)}",
                "Idempotency-Key": uuid.uuid4().hex,
            },
        )
        return reply.status_code

    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(buy, ["asha", "meera", "ravi"] * 4))
    assert codes == [201] + [409] * 11
    assert shop.stock(last) == 0


def test_opposite_baskets_do_not_deadlock(shop: Shop) -> None:
    def buy(number: int) -> str:
        pair = [shop.tea, shop.pot]
        items = dict.fromkeys(pair if number % 2 else reversed(pair), 1)
        user = ["asha", "meera", "ravi"][number % 3]
        return str(shop.order(items, total=61800, user=user)["id"])

    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(buy, range(9)))) == 9
    assert shop.stock(shop.tea) == 1


def test_one_person_cannot_reserve_everything(shop: Shop) -> None:
    for _ in range(5):
        shop.order()
    assert shop.order(status=429)["code"] == "too_many_open_orders"


def test_limits_hold_for_many_requests_at_once(shop: Shop) -> None:
    def buy(_: int) -> int:
        lines = [{"product_id": str(shop.pot), "quantity": 1}]
        headers = {"Authorization": f"Bearer {_token('asha')}", "Idempotency-Key": uuid.uuid4().hex}
        body = {"items": lines, "expected_total": 11800}
        return shop.http.post("/api/orders", json=body, headers=headers).status_code

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(buy, range(9))) == [201] * 5 + [429] * 4


def test_one_person_cannot_hold_all_units(shop: Shop) -> None:
    many = shop.product("many", 1000, 5, stock=100)
    shop.order({many: 15}, total=15000)
    assert shop.order({many: 6}, total=6000, status=429)["code"] == "too_many_units"
    shop.order({many: 5}, total=5000)


def test_other_people_see_nothing(shop: Shop) -> None:
    order = shop.order()
    shop.call("GET", f"/orders/{order['id']}", user="meera", status=404)
    shop.call("POST", f"/orders/{order['id']}/cancel", user="meera", status=404)
    shop.call("GET", "/admin/orders", status=403)
    shop.call("POST", f"/admin/orders/{order['id']}/refunds", {}, status=403)
    assert shop.http.get("/api/orders").status_code == 401


def _token(user: str) -> str:
    from app.core.identity import demo_token

    return demo_token(user)
