"""The tests use a real Postgres and real HTTP calls to the demo gateway.

Nothing happens in the background: a test decides when webhooks arrive and jobs run.
"""

import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
# Run in parallel (pytest -n 4) and every worker gets its own database.
WORKER = os.getenv("PYTEST_XDIST_WORKER", "")
BASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@127.0.0.1:5439/payments_test"
)
os.environ.update(
    APP_ENV="test",
    PAYMENT_BACKEND="demo",
    AUTH_MODE="demo",
    DATABASE_URL=BASE_URL + (f"_{WORKER}" if WORKER else ""),
    DEMO_GATEWAY_SERVER_URL=f"http://127.0.0.1:{PORT}",
)

import pytest  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text, update  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import worker  # noqa: E402
from app.core import mail  # noqa: E402
from app.core.identity import demo_token  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Job, Product, now  # noqa: E402
from scripts import demo_gateway  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def services() -> Iterator[None]:
    if WORKER:
        with create_engine(BASE_URL, isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {engine.url.database}"))
            c.execute(text(f"CREATE DATABASE {engine.url.database}"))
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    demo_gateway.manual = []
    server = uvicorn.Server(
        uvicorn.Config(demo_gateway.app, host="127.0.0.1", port=PORT, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield
    server.should_exit = True
    thread.join()


@pytest.fixture(autouse=True)
def clean() -> None:
    with engine.begin() as c:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    for store in (
        demo_gateway.orders,
        demo_gateway.payments,
        demo_gateway.sessions,
        demo_gateway.intents,
        demo_gateway.refunds,
        demo_gateway.answers,
    ):
        store.clear()
    demo_gateway.manual = []


@pytest.fixture
def db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@pytest.fixture
def emails(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail, "send", lambda to, subject, lines, link: sent.append((to, subject)))
    return sent


@pytest.fixture
def shop(db: Session, emails: list[tuple[str, str]]) -> "Shop":
    return Shop(db)


class Shop:
    """Short names for what buyers, admins, providers and the worker do."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.http = TestClient(app)
        self.tea = self.product("tea", 50000, 5)
        self.pot = self.product("pot", 11800, 18)

    def product(self, slug: str, price: int, tax: int, stock: int = 10) -> uuid.UUID:
        row = Product(
            slug=slug, name=slug, description="", icon="", price=price, tax_rate=tax, stock=stock
        )
        self.db.add(row)
        self.db.commit()
        return row.id

    def stock(self, product: uuid.UUID) -> int:
        self.db.rollback()
        return self.db.scalars(select(Product.stock).where(Product.id == product)).one()

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        user: str = "asha",
        status: int = 200,
        **kw: Any,
    ) -> Any:
        headers = {"Authorization": f"Bearer {demo_token(user)}", **kw.pop("headers", {})}
        reply = self.http.request(method, f"/api{path}", json=body, headers=headers, **kw)
        assert reply.status_code == status, reply.text
        return reply.json() if reply.content else None

    def order(
        self,
        items: dict[uuid.UUID, int] | None = None,
        total: int = 50000,
        key: str | None = None,
        user: str = "asha",
        status: int = 201,
    ) -> Any:
        lines = [{"product_id": str(p), "quantity": q} for p, q in (items or {self.tea: 1}).items()]
        return self.call(
            "POST",
            "/orders",
            {"items": lines, "expected_total": total},
            user=user,
            status=status,
            headers={"Idempotency-Key": key or uuid.uuid4().hex},
        )

    def start(self, order: Any, provider: str = "razorpay", status: int = 200) -> Any:
        return self.call(
            "POST", f"/orders/{order['id']}/payments", {"provider": provider}, status=status
        )

    def at_gateway(self, checkout: Any, action: str) -> Any:
        """Press a button on the demo gateway's page."""
        if checkout["provider"] == "stripe":
            return demo_gateway.stripe_action(checkout["url"].rsplit("/", 1)[1], action)
        return demo_gateway.razorpay_action(checkout["options"]["order_id"], action)

    def confirm(self, checkout: Any, proof: Any = None, **kw: Any) -> Any:
        return self.call("POST", f"/payments/{checkout['payment_id']}/confirm", proof or {}, **kw)

    def get(self, order: Any, admin: bool = False) -> Any:
        if admin:
            return self.call("GET", f"/admin/orders/{order['id']}", user="ravi")
        return self.call("GET", f"/orders/{order['id']}")

    def paid(self, provider: str = "razorpay", **kw: Any) -> Any:
        order = self.order(**kw)
        self.at_gateway(self.start(order, provider), "pay")
        self.webhooks()
        order = self.get(order)
        assert order["status"] == "paid"
        return order

    def refund(self, order: Any, amount: int, status: int = 202, id: str | None = None) -> Any:
        body = {"id": id or str(uuid.uuid4()), "amount": amount, "reason": "test"}
        return self.call(
            "POST", f"/admin/orders/{order['id']}/refunds", body, user="ravi", status=status
        )

    def background(self) -> list[tuple[str, bytes, dict[str, str]]]:
        """Let the provider's timers run out and return the webhooks it wants to send."""
        waiting = demo_gateway.manual or []
        demo_gateway.manual = []
        hooks = []
        for item in waiting:
            if callable(item):
                item()
                hooks += self.background()
            else:
                hooks.append(item)
        return hooks

    def post_hook(self, hook: tuple[str, bytes, dict[str, str]], status: int = 200) -> None:
        provider, body, headers = hook
        reply = self.http.post(f"/api/webhooks/{provider}", content=body, headers=headers)
        assert reply.status_code == status, reply.text

    def webhooks(self) -> None:
        """Deliver everything and work until nothing is left to do right now."""
        for _ in range(10):
            for hook in self.background():
                self.post_hook(hook)
            while worker.work_once():
                pass
            if not demo_gateway.manual:
                return
        raise AssertionError("the system never became quiet")

    def time_passes(self, kind: str) -> None:
        """Make waiting jobs of this kind due, then run them."""
        self.db.execute(
            update(Job)
            .where(Job.kind == kind, Job.done_at.is_(None))
            .values(run_at=now() - timedelta(seconds=1))
        )
        self.db.commit()
        while worker.work_once():
            pass

    def events(self, order: Any) -> str:
        return "\n".join(e["message"] for e in self.get(order, admin=True)["events"])
