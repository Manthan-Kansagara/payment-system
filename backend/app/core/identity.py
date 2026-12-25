"""Who is calling? Sign-in itself is not this project's job.

demo:    pick one of three demo users. Local use only.
authkit: ask ../auth-system who the token belongs to. Its secret never comes here, and
         signing out or suspending a user there works here at once.
"""

import re
import threading
import uuid
from dataclasses import dataclass
from datetime import timedelta

import httpx
import jwt

from app.core.config import settings
from app.core.errors import AppError
from app.models import now


@dataclass
class Identity:
    id: uuid.UUID
    name: str
    email: str
    is_admin: bool


def _demo(number: int, name: str, is_admin: bool = False) -> Identity:
    return Identity(uuid.UUID(int=number), name, f"{name.split()[0].lower()}@example.com", is_admin)


DEMO_USERS = {
    "asha": _demo(1, "Asha Rao"),
    "meera": _demo(2, "Meera Iyer"),
    "ravi": _demo(3, "Ravi Shah", is_admin=True),
}


def _signed_out() -> AppError:
    return AppError(401, "not_signed_in", "Sign in first", {"WWW-Authenticate": "Bearer"})


def demo_token(user: str) -> str:
    claims = {"sub": user, "exp": now() + timedelta(hours=12)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def identify(token: str) -> Identity:
    if not token:
        raise _signed_out()
    return _ask_authkit(token) if settings.auth_mode == "authkit" else _read_demo(token)


def _read_demo(token: str) -> Identity:
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
        return DEMO_USERS[claims["sub"]]
    except (jwt.InvalidTokenError, KeyError) as error:
        raise _signed_out() from error


_JWT = re.compile(r"[\w-]+\.[\w-]+\.[\w-]+", re.ASCII)
# If the auth system hangs, only this many requests hang with it. The shop stays readable.
_slots = threading.BoundedSemaphore(10)


def _unavailable() -> AppError:
    return AppError(503, "unavailable", "Sign-in service unavailable. Try again")


def _ask_authkit(token: str) -> Identity:
    if len(token) > 4000 or not _JWT.fullmatch(token):
        raise _signed_out()
    if not _slots.acquire(timeout=1):
        raise _unavailable()
    try:
        reply = httpx.get(
            f"{settings.authkit_url}/api/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=3,
        )
    except httpx.HTTPError as error:
        raise _unavailable() from error
    finally:
        _slots.release()
    if reply.status_code in (401, 403):
        raise _signed_out()
    try:
        me = reply.raise_for_status().json()
        # Refunds move money, so an admin must also have used a second factor.
        is_admin = settings.authkit_admin_permission in me["permissions"] and me["session_mfa"]
        return Identity(uuid.UUID(me["id"]), me["name"], me["email"], is_admin)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise _unavailable() from error
