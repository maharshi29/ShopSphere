import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from redis.exceptions import RedisError
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.pool import QueuePool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import analytics, auth, basket, catalog, media, orders
from .config import cfg
from .core import DB, cache, engine, require

requests = Counter("shop_requests", "HTTP requests", ["route", "status"])
latency = Histogram("shop_latency_seconds", "Latency", ["route"])
active = Gauge("shop_active", "In flight")
pool = Gauge("shop_pool", "Database connections in use")
jobs = Gauge("shop_mail", "Notification rows", ["state"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()
    await cache.aclose()


app = FastAPI(
    title="ShopSphere",
    version="1.0",
    openapi_url=None if cfg.mode == "production" else "/openapi.json",
    lifespan=lifespan,
    description="Amounts in INR paise. Use Authorize with an access token.",
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts, www_redirect=False
)
for module in (auth, catalog, basket, orders, analytics, media):
    app.include_router(module.router, prefix="/api/v1")


def error(request, status, message):
    return JSONResponse(
        {
            "success": False,
            "error": {"code": f"HTTP_{status}", "message": message},
            "request_id": request.state.rid,
        },
        status_code=status,
    )


@app.exception_handler(StarletteHTTPException)
async def failed(request, exc):
    response = error(request, exc.status_code, exc.detail)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    # Arbitrary JSON keys and parser details can include sensitive input.
    return error(request, 422, "Invalid request fields")


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return error(request, 409, "Duplicate or invalid reference or value")


@app.exception_handler(DataError)
async def invalid_data(request, exc):
    return error(request, 422, "Invalid or out-of-range value")


@app.exception_handler(PoolTimeout)
@app.exception_handler(ConnectionError)
async def unavailable(request, exc):
    return error(request, 503, "Dependency unavailable")


@app.middleware("http")
async def trace(request: Request, call_next):
    start = time.monotonic()
    request.state.rid = uuid.uuid4().hex
    request.state.uid = None
    active.inc()
    category = None
    try:
        lengths = request.headers.getlist("content-length")
        length = lengths[0] if lengths else "0"
        if len(lengths) > 1 or not length.isascii() or not length.isdecimal():
            response = error(request, 400, "Invalid content length")
        elif (
            len(length) > 10
            or int(length) > 2200000
            or "transfer-encoding" in request.headers
        ):
            response = error(request, 413, "Body too large or missing length")
        else:
            response = await call_next(request)
    except Exception as exc:
        category = type(exc).__name__
        response = error(request, 500, "Unexpected error")
    finally:
        active.dec()
    route = getattr(request.scope.get("route"), "path", "static")
    if (
        request.url.path.startswith("/api/v1/")
        and route.startswith("/")
        and not route.startswith("/api/v1/")
    ):
        route = "/api/v1" + route
    duration = time.monotonic() - start
    requests.labels(route, response.status_code).inc()
    latency.labels(route).observe(duration)
    print(
        json.dumps(
            dict(
                time=time.time(),
                level="ERROR" if response.status_code >= 500 else "INFO",
                service="shop",
                request_id=request.state.rid,
                method=request.method,
                route=route,
                status=response.status_code,
                duration=duration,
                uid=request.state.uid,
                error=category,
            )
        ),
        flush=True,
    )
    response.headers.update(
        {
            "X-Request-ID": request.state.rid,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Cache-Control": "no-store",
        }
    )
    # FastAPI's development-only API explorers load their own CDN assets.
    if request.url.path not in {"/docs", "/redoc", "/docs/oauth2-redirect"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "object-src 'none'; form-action 'self'"
        )
    return response


@app.get("/health/live")
async def live():
    return {"live": True}


@app.get("/health/ready")
async def ready():
    try:
        async with engine.begin() as conn:
            require(
                await DB(conn).one(
                    "select version_num from alembic_version where version_num='002'"
                ),
                "Migration required",
                503,
            )
        await cache.ping()
    except (DBAPIError, RedisError, OSError, PoolTimeout):
        raise HTTPException(503, "Dependency unavailable") from None
    return {"ready": True}


@app.get("/metrics", include_in_schema=False)
async def metrics(request: Request):
    require(
        len(request.headers.getlist("authorization")) == 1
        and hmac.compare_digest(
            request.headers.get("authorization", "").encode(),
            ("Bearer " + cfg.metrics_token).encode(),
        ),
        "Private",
        403,
    )
    pool.set(cast(QueuePool, engine.sync_engine.pool).checkedout())
    async with engine.begin() as conn:
        stats = await DB(conn).get(
            "select count(sent) sent,count(*) filter(where sent is null and attempts>=6) failed,count(*) filter(where sent is null and attempts<6) pending from outbox"
        )
        for key, value in stats.items():
            jobs.labels(key).set(value)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


app.mount(
    "/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "demo", html=True)
)
