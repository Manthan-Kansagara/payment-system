"""Webhook security, the job queue, sign-in, settings and the database schema."""

import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import worker
from app.core import identity
from app.core.config import DEMO_SECRET, Settings, settings
from app.core.errors import AppError
from app.db.session import SessionLocal
from app.models import Job, now
from app.services import jobs
from tests.conftest import Shop


def test_migrations_match_the_models() -> None:
    command.check(Config("alembic.ini"))


# --- webhooks --------------------------------------------------------------------


def test_changed_or_unsigned_webhooks_are_refused(shop: Shop) -> None:
    for provider in ("razorpay", "stripe"):
        shop.at_gateway(shop.start(shop.order(), provider), "pay")
    hooks = shop.background()
    assert len(hooks) == 2
    for provider, body, headers in hooks:
        shop.post_hook((provider, body.replace(b"50000", b"50001"), headers), status=400)
        # The same JSON with other spacing is a different message.
        shop.post_hook((provider, json.dumps(json.loads(body), indent=1).encode(), headers), 400)
        shop.post_hook((provider, body, {}), status=400)
        shop.post_hook((provider, body, headers))
    assert len(shop.call("GET", "/admin/webhooks", user="ravi")) == 2


def test_old_stripe_signature_is_refused(shop: Shop) -> None:
    body = b'{"id": "evt_1", "object": "event", "type": "x", "data": {"object": {}}}'

    def signed(age: int) -> dict[str, str]:
        moment = str(int(time.time()) - age)
        mac = hmac.new(DEMO_SECRET.encode(), f"{moment}.".encode() + body, hashlib.sha256)
        return {"Stripe-Signature": f"t={moment},v1={mac.hexdigest()}"}

    shop.post_hook(("stripe", body, signed(600)), status=400)
    shop.post_hook(("stripe", body, signed(10)))


def test_events_of_another_shop_are_ignored(shop: Shop) -> None:
    body = json.dumps(
        {"event": "payment.captured", "payload": {"payment": {"entity": {"order_id": "order_x"}}}}
    ).encode()
    mac = hmac.new(DEMO_SECRET.encode(), body, hashlib.sha256).hexdigest()
    shop.post_hook(("razorpay", body, {"X-Razorpay-Signature": mac}))
    shop.webhooks()
    assert shop.call("GET", "/admin/webhooks", user="ravi")[0]["result"].startswith("ignored")


def test_huge_body_is_refused(shop: Shop) -> None:
    shop.post_hook(("razorpay", b"x" * 1_000_001, {}), status=413)


def test_new_event_id_does_not_make_a_new_event(shop: Shop) -> None:
    shop.at_gateway(shop.start(shop.order()), "pay")
    [(provider, body, headers)] = shop.background()
    for number in range(3):
        shop.post_hook((provider, body, {**headers, "X-Razorpay-Event-Id": f"evt_{number}"}))
    assert len(shop.call("GET", "/admin/webhooks", user="ravi")) == 1


def test_large_or_odd_requests(shop: Shop) -> None:
    assert shop.http.post("/api/demo-login", content=b"x" * 1_000_001).status_code == 413
    shop.call("GET", "/admin/orders?q=%00", user="ravi", status=422)


def test_demo_sign_in_stays_on_this_computer() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, frontend_url="https://shop.example")


# --- jobs ------------------------------------------------------------------------


def test_job_retries_then_waits_for_a_person(
    shop: Shop, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    order = shop.paid()

    def broken(*_: Any) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(worker.payment_service, "send_refund", broken)
    shop.refund(order, 100)
    for _ in range(jobs.MAX_ATTEMPTS):
        shop.time_passes("refund")
    [failed] = shop.call("GET", "/admin/jobs/failed", user="ravi")
    assert (failed["attempts"], failed["error"]) == (jobs.MAX_ATTEMPTS, "RuntimeError: bug")
    monkeypatch.undo()
    shop.call("POST", f"/admin/jobs/{failed['id']}/retry", user="ravi", status=204)
    shop.webhooks()
    assert shop.get(order)["amount_refunded"] == 100
    shop.call("POST", f"/admin/jobs/{failed['id']}/retry", user="ravi", status=404)


def test_only_one_worker_gets_a_job(db: Session) -> None:
    jobs.enqueue(db, "sync", uuid.uuid4())
    db.commit()
    with SessionLocal() as other:
        assert jobs.claim(db) is not None
        assert jobs.claim(other) is None  # and it comes back if the worker dies
    db.execute(update(Job).values(run_at=now() - timedelta(seconds=1)))
    db.commit()
    assert jobs.claim(db) is not None


def test_work_requested_while_it_runs_is_not_lost(db: Session) -> None:
    key = uuid.uuid4()
    jobs.enqueue(db, "sync", key)
    db.commit()
    job = jobs.claim(db)
    assert job is not None
    with SessionLocal() as other:
        jobs.enqueue(other, "sync", key)
        other.commit()
    jobs.finish(db, job, None)
    assert db.scalars(select(Job.done_at)).all() == [None]
    assert jobs.claim(db) is not None


def test_rollback_takes_the_job_with_it(db: Session) -> None:
    jobs.enqueue(db, "sync", uuid.uuid4())
    db.rollback()
    assert db.scalars(select(Job)).all() == []


# --- sign-in ---------------------------------------------------------------------


def test_authkit_decides_who_you_are(monkeypatch: pytest.MonkeyPatch) -> None:
    me = {
        "id": str(uuid.uuid4()),
        "name": "Real User",
        "email": "real@example.com",
        "permissions": ["payments:manage"],
        "session_mfa": True,
    }
    replies = {
        "good.x.y": (200, me),
        "no-mfa.x.y": (200, {**me, "session_mfa": False}),
        "old.x.y": (401, {}),
    }

    def get(url: str, headers: dict[str, str], timeout: int) -> httpx.Response:
        assert url == "http://127.0.0.1:8000/api/me"
        if "html" in headers["Authorization"]:
            return httpx.Response(200, text="<html>", request=httpx.Request("GET", url))
        code, body = replies.get(headers["Authorization"].removeprefix("Bearer "), (500, {}))
        return httpx.Response(code, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(settings, "auth_mode", "authkit")
    monkeypatch.setattr(identity.httpx, "get", get)
    assert identity.identify("good.x.y").is_admin
    assert not identity.identify("no-mfa.x.y").is_admin
    for token, status in (
        ("old.x.y", 401),
        ("broken.x.y", 503),
        ("html.x.y", 503),
        ("", 401),
        ("garbage", 401),  # refused without asking
        ("a.b.c\n", 401),
    ):
        with pytest.raises(AppError) as caught:
            identity.identify(token)
        assert caught.value.status == status


def test_demo_login_is_off_with_authkit(shop: Shop, monkeypatch: pytest.MonkeyPatch) -> None:
    assert shop.http.post("/api/demo-login", json={"user": "ravi"}).status_code == 200
    monkeypatch.setattr(settings, "auth_mode", "authkit")
    assert shop.http.post("/api/demo-login", json={"user": "ravi"}).status_code == 404


def test_other_sites_cannot_post(shop: Shop) -> None:
    reply = shop.http.post(
        "/api/demo-login", json={"user": "ravi"}, headers={"Origin": "https://evil.example"}
    )
    assert reply.json()["code"] == "bad_origin"


# --- settings --------------------------------------------------------------------

LIVE = {
    "app_env": "production",
    "payment_backend": "real",
    "auth_mode": "authkit",
    "frontend_url": "https://shop.example",
    "razorpay_key_id": "rzp_live_x",
    "razorpay_key_secret": "x",
    "razorpay_webhook_secret": "a-long-random-value",
    "database_url": "postgresql+psycopg://shop:secret@db/payments",
    "authkit_url": "http://auth:8000",
}


def test_production_settings() -> None:
    Settings(_env_file=None, **LIVE)
    for change in (
        {"payment_backend": "demo"},
        {"auth_mode": "demo"},
        {"frontend_url": "http://shop.example"},
        {"razorpay_key_id": "rzp_test_x"},
        {"razorpay_webhook_secret": ""},
        {"stripe_secret_key": "sk_live_x"},
        {"app_env": "development"},  # live keys, but somebody forgot APP_ENV
        {"razorpay_webhook_secret": DEMO_SECRET},
        {"database_url": "postgresql+psycopg://postgres:postgres@db/payments"},
        {"authkit_url": "http://auth.example"},
        {"smtp_user": "shop"},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{**LIVE, **change})
