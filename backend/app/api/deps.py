from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import forbidden
from app.core.identity import identify
from app.db.session import get_db
from app.models import User

Db = Annotated[Session, Depends(get_db)]


@dataclass
class Caller:
    user: User
    is_admin: bool


def get_caller(request: Request, db: Db) -> Caller:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    who = identify(token if scheme.lower() == "bearer" else "")
    user = db.get(User, who.id)
    if user is None or (user.name, user.email) != (who.name, who.email):
        facts = {"name": who.name, "email": who.email}
        db.execute(
            insert(User)
            .values(id=who.id, **facts)
            .on_conflict_do_update(index_elements=["id"], set_=facts)
        )
        db.commit()
        user = db.get_one(User, who.id, populate_existing=True)
    return Caller(user, who.is_admin)


Me = Annotated[Caller, Depends(get_caller)]


def get_admin(me: Me) -> User:
    if not me.is_admin:
        raise forbidden()
    return me.user


Admin = Annotated[User, Depends(get_admin)]
