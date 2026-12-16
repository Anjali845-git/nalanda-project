"""NGIS API.

    uvicorn ngis.main:app --reload          (from api/)

Serves the JSON API under /api and, in production, the built website
(web/dist) from the same origin — one server, one domain, no CORS.
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
from .routes import actions, assist, auth, devices, events, followups, letters, office, offices, reports

log = logging.getLogger("ngis")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.first_password:
        from .seed import first_start
        first_start(settings.first_password)
    stop = None
    if settings.inline_worker:
        from .worker import start_in_thread
        stop = start_in_thread()
    yield
    if stop:
        stop.set()


app = FastAPI(title="NGIS API", version="0.1.0", lifespan=lifespan,
              docs_url=None if settings.secure_cookies else "/api/docs",
              openapi_url=None if settings.secure_cookies else "/api/openapi.json")

for r in (auth.router, offices.router, devices.router, letters.router, actions.router, followups.router, assist.router, reports.router, office.router, events.router):
    app.include_router(r)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    began = time.perf_counter()
    resp = await call_next(request)
    path = request.url.path
    if path.startswith("/api/") and path not in ("/api/events", "/api/health"):
        reports.record(time.perf_counter() - began, resp.status_code)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")  # keeps #pair= codes private
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("X-Robots-Tag", "noindex, nofollow")  # an office tool, not for search engines
    resp.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=()")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.get("/api/health")
def health():
    return {"ok": True, "test_site": settings.test_site}


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)


# ---- the website (production build) ----
if settings.web_dist.is_dir():
    app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")
