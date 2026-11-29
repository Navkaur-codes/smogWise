"""HTTP middleware: early body-size rejection, response compression and security headers."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.config import Settings

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
        # Open-Meteo: the browser fetches weather on the visitor's own IP (user-approved exception, see README).
        "connect-src 'self' https://api.open-meteo.com; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    # Geolocation is allowed for this origin only ("Use my location"); everything else is off.
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=(), payment=(), usb=()",
}
GZIP_MIN_BYTES = 1024

# Fonts never change, so browsers may keep them for a year. Pages, styles and scripts are not
# fingerprinted, so browsers revalidate them (cheap 304s via ETag) and a redeploy is never half-cached.
# API responses can hold personal household details, so they are never stored.
CACHE_FONTS = "public, max-age=31536000, immutable"
CACHE_REVALIDATE = "no-cache"
CACHE_API = "no-store"

CallNext = Callable[[Request], Awaitable[Response]]


def body_size_error(content_length: str | None, max_bytes: int) -> JSONResponse | None:
    """Reject request bodies by their declared size before anything is read."""
    if content_length is None:
        return JSONResponse(status_code=411, content={"detail": "The request size could not be determined."})
    if not content_length.isdigit():
        return JSONResponse(status_code=400, content={"detail": "Invalid request."})
    if int(content_length) > max_bytes:
        return JSONResponse(status_code=413, content={"detail": "The request is too large."})
    return None


def cache_control_for(path: str) -> str:
    """Cache-Control value for a request path."""
    if path.startswith("/api/"):
        return CACHE_API
    if path.startswith("/fonts/"):
        return CACHE_FONTS
    return CACHE_REVALIDATE


def register_middleware(app: FastAPI, settings: Settings) -> None:
    """Install middleware. The last one registered runs first (outermost)."""
    app.add_middleware(GZipMiddleware, minimum_size=GZIP_MIN_BYTES)

    @app.middleware("http")
    async def limit_body_size(request: Request, call_next: CallNext) -> Response:
        if request.method == "POST":
            error = body_size_error(request.headers.get("content-length"), settings.max_body_bytes)
            if error is not None:
                return error
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: CallNext) -> Response:
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        response.headers.setdefault("Cache-Control", cache_control_for(request.url.path))
        return response
