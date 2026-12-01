"""FastAPI entrypoint: request-id middleware, health/readiness, /api/v1 router."""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from app.core.config import settings
from app.core.db import db_ready
from app.core.logging import request_id_var, setup_logging
from app.core.metrics import observe, report_error
from app.core.metrics import render as render_metrics
from app.core.ratelimit import middleware as rate_limit_mw
from app.core.routes import template_for
from app.modules.audit import router as audit_router
from app.modules.audit import rules_router
from app.modules.auth import data_router
from app.modules.auth import router as auth_router
from app.modules.cycle import router as cycle_router
from app.modules.duty import router as duty_router
from app.modules.exchange import router as exchange_router
from app.modules.notifications import router as notifications_router
from app.modules.orders import router as orders_router
from app.modules.registration import router as registration_router
from app.modules.reports import router as reports_router
from app.modules.seating import router as seating_router
from app.modules.students import router as students_router
from app.modules.faculty import router as faculty_router
from app.modules.timetable import router as timetable_router
from app.modules.workflow import router as workflow_router

setup_logging()
log = logging.getLogger(__name__)
app = FastAPI(title=settings.app_name, version="0.1.0")


@app.exception_handler(SQLAlchemyTimeoutError)
async def pool_busy(request: Request, exc: SQLAlchemyTimeoutError) -> JSONResponse:
    """No free database connection within the pool timeout: the system is busy. Say so (503 + Retry-After), do not
    hang or report it as a bug."""
    return JSONResponse(
        status_code=503,
        content={"detail": "The system is busy right now. Please try again in a few seconds."},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Any unexpected error returns JSON (never plain text) with the request id, so clients can show it and support
    can find the traceback in the server log under the same id."""
    rid = request_id_var.get()
    report_error(exc)
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"Something went wrong on the server. Reference {rid}. Check the server log for details.",
            "request_id": rid,
        },
        headers={"x-request-id": rid},
    )


app.middleware("http")(rate_limit_mw)


@app.middleware("http")
async def metrics_mw(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Count and time every request, labelled with the route template (not the raw path: bounded cardinality)."""
    start = time.perf_counter()
    response = await call_next(request)
    template = template_for(app, request.method, request.url.path) or "unmatched"
    observe(request.method, template, response.status_code, time.perf_counter() - start)
    return response


@app.middleware("http")
async def request_id_mw(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    rid = request.headers.get("x-request-id", str(uuid.uuid4()))
    request_id_var.set(rid)
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    return response


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness: process is up."""
    return {"status": "ok"}


@app.get("/metrics", response_class=Response)
def metrics() -> Response:
    """Prometheus text format. Restrict this path at the load balancer (it reveals traffic shape, not data)."""
    return Response(render_metrics(), media_type="text/plain; version=0.0.4")


@app.get("/ready")
def ready() -> Response:
    """Readiness: dependencies reachable."""
    ok = db_ready()
    return Response(
        status_code=200 if ok else 503,
        content=f'{{"db":{str(ok).lower()}}}',
        media_type="application/json",
    )


v1 = APIRouter(prefix="/api/v1")
v1.include_router(auth_router.router)
v1.include_router(audit_router.router)
v1.include_router(rules_router.router)
v1.include_router(data_router.router)
v1.include_router(registration_router.router)
v1.include_router(cycle_router.router)
v1.include_router(timetable_router.router)
v1.include_router(seating_router.router)
v1.include_router(duty_router.router)
v1.include_router(workflow_router.router)
v1.include_router(exchange_router.router)
v1.include_router(notifications_router.router)
v1.include_router(orders_router.router)
v1.include_router(reports_router.router)
v1.include_router(students_router.router)
v1.include_router(faculty_router.router)
app.include_router(v1)
