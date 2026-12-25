import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, BackgroundTasks, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import admin, shop, webhooks
from app.api.deps import Db
from app.api.webhooks import MAX_BODY
from app.core.config import settings
from app.core.errors import AppError

logger = logging.getLogger("app")

HEADERS = {
    "Cache-Control": "no-store",  # answers contain personal data
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _error(
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    tasks: BackgroundTasks | None = None,
) -> Response:
    body = {"code": code, "message": message}
    return JSONResponse(body, status, headers=headers, background=tasks)


def create_app() -> FastAPI:
    docs = not settings.is_production
    app = FastAPI(
        title=f"{settings.app_name} API",
        version="1.0.0",
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Browsers always add Origin to a POST from another site, and a page cannot fake it.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin not in (None, settings.frontend_url):
            return _error(403, "bad_origin", "Request from another site refused")
        # nginx refuses large bodies too. This also protects an API that is reached directly.
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return _error(413, "too_large", "Body too large")
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(AppError)
    async def expected(request: Request, error: AppError) -> Response:
        tasks = getattr(request.state, "tasks", None)
        return _error(error.status, error.code, error.message, error.headers, tasks)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> Response:
        # The default answer repeats the input, which can be personal.
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:]) or "request"
        message = first["msg"].removeprefix("Value error, ")
        return _error(422, "invalid_input", f"{field}: {message}")

    api = APIRouter(prefix="/api")
    for module in (shop, webhooks, admin):
        api.include_router(module.router)

    @api.get("/health", tags=["health"])
    def health(db: Db) -> dict[str, str]:
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.include_router(api)
    return app


app = create_app()
