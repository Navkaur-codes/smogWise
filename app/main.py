"""FastAPI app factory: shared HTTP client, routes, static frontend, middleware and error handling."""

import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.config import STATIC_DIR, Settings, get_settings
from app.data.air_quality import make_air_provider
from app.data.geocode import make_geocoder
from app.errors import SmogWiseError
from app.middleware import register_middleware
from app.rate_limit import RateLimiter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("smogwise")

# ES modules must be served with a JavaScript MIME type; some OS registries map ".js" incorrectly.
mimetypes.add_type("text/javascript", ".js")

USER_AGENT = "SmogWise/1.0"
MAX_FIELD_PATH_CHARS = 60


def validation_message(exc: RequestValidationError) -> str:
    """Name the first invalid field (never echo its value) so the user knows what to fix."""
    errors = exc.errors()
    location = [str(part) for part in (errors[0].get("loc", ()) if errors else ()) if part != "body"]
    field = ".".join(location)[:MAX_FIELD_PATH_CHARS]
    return f"Please check this field: {field}." if field else "Please check the details you entered."


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app; tests pass their own settings and override dependencies."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}) as client:
            app.state.air_provider = make_air_provider(settings, client)
            app.state.geocoder = make_geocoder(settings, client)
            yield

    app = FastAPI(title="SmogWise", version="1.0.0", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.client_ip_header = settings.client_ip_header.strip().lower()
    app.state.plan_limiter = RateLimiter(
        settings.plan_rate_limit_requests,
        settings.plan_rate_limit_window_s,
        "You have made several plans in a short time. Please wait a few minutes and try again.",
    )
    app.state.geocode_limiter = RateLimiter(
        settings.geocode_rate_limit_requests,
        settings.geocode_rate_limit_window_s,
        "Too many searches. Please wait a moment and try again.",
    )
    register_middleware(app, settings)
    logger.info("LLM mode: %s, air data: %s", settings.llm_mode, settings.aq_mode)

    @app.exception_handler(SmogWiseError)
    async def handle_app_error(request: Request, exc: SmogWiseError) -> JSONResponse:
        logger.info("request failed status=%d error=%s", exc.status_code, type(exc).__name__)
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_bad_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": validation_message(exc)})

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unexpected error")
        return JSONResponse(status_code=500, content={"detail": "Something went wrong. Please try again."})

    app.include_router(router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
