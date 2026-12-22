"""CareLine backend application."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .api import admin, auth, dev, hospital, mother, voice
from .config import ROOT, get_settings
from .services import scheduler

log = logging.getLogger("careline")
MAX_BODY = 1_000_000  # 1 MB

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
# Swagger UI loads from a CDN; only allowed on the docs pages, and docs only exist outside production.
DOCS_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
            "frame-ancestors 'none'")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    task = None
    if s.scheduler_enabled:
        task = asyncio.create_task(scheduler.loop(s.scheduler_interval_seconds))
    yield
    if task:
        task.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="CareLine API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if s.is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if s.is_prod else "/openapi.json",
    )

    @app.middleware("http")
    async def security(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"detail": "Request too large"}, status_code=413)
        response = await call_next(request)
        h = response.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Content-Security-Policy"] = DOCS_CSP if request.url.path in ("/docs", "/openapi.json") else CSP
        if s.cookie_secure:
            h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            h["Cache-Control"] = "no-store"  # patient data must never sit in a browser or proxy cache
        return response

    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"],
                           allow_headers=["content-type", "x-csrf-token"])

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Field names and messages only: never echo submitted values (they may be patient data).
        errors = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse({"detail": "Invalid input", "errors": errors}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal error"}, status_code=500)

    for r in (auth.router, hospital.router, admin.router, mother.router, voice.router):
        app.include_router(r)

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"ok": True}

    if not s.is_prod and s.test_console:
        app.include_router(dev.router)
        app.mount("/console", StaticFiles(directory=ROOT / "app" / "static", html=True), name="console")

        @app.get("/", include_in_schema=False)
        async def root():
            return RedirectResponse("/console/")

    return app


app = create_app()
