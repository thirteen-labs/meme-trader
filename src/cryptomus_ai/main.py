"""FastAPI application factory for the local bot."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from starlette.responses import Response

from cryptomus_ai import __version__
from cryptomus_ai.api import health
from cryptomus_ai.config import Settings, get_settings
from cryptomus_ai.infrastructure.db import run_migrations
from cryptomus_ai.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app with an explicit settings object for tests and startup."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_dir, settings.log_level)
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(run_migrations, settings)
        log = structlog.get_logger("bot")
        log.info("bot_started", mode=settings.trading_mode, version=__version__)
        yield
        log.info("bot_stopped")

    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health.router)

    @app.middleware("http")
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request.headers.get("X-Request-ID", str(uuid4())),
            method=request.method,
            path=request.url.path,
        )
        try:
            return await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()

    return app


app = create_app()
