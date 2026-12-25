from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.deps import Db
from app.core.errors import AppError
from app.services import webhook_service

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

MAX_BODY = 1_000_000


async def raw_body(request: Request) -> bytes:
    """The exact bytes that were signed. Parsing and writing JSON again would change them."""
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > MAX_BODY:
            raise AppError(413, "too_large", "Body too large")
    return bytes(body)


@router.post("/{provider}")
def receive(
    provider: str, request: Request, body: Annotated[bytes, Depends(raw_body)], db: Db
) -> dict[str, bool]:
    # No sign-in here: the signature is the proof. Any 2xx answer means "do not send again".
    webhook_service.receive(db, provider, body, dict(request.headers))
    return {"received": True}
