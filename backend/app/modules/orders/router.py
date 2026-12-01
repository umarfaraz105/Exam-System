"""Formal order endpoints: assignments, generate (background), issue, list, download, preview, templates; faculty view."""

from collections.abc import Callable
from datetime import date
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import OrderBatch, OrderType, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.orders import service, tasks
from app.modules.orders import templates as T

router = APIRouter(tags=["orders"])
Admin = Depends(require_perm(Perm.ORDERS_MANAGE))
Own = Depends(require_perm(Perm.ORDERS_VIEW_OWN))
YEAR = Query(..., pattern=r"^\d{4}-\d{2}$")


def _pdf(data: bytes, name: str) -> Response:
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


R = TypeVar("R")


def _run(fn: Callable[..., R], *a: Any) -> R:
    try:
        return fn(*a)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except service.OrderError as exc:
        raise HTTPException(409, str(exc)) from exc
    except T.TemplateInvalid as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------- assignments ----------------


class AssignmentIn(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")
    order_type: OrderType
    course_code: str = Field(min_length=1, max_length=20)
    faculty_id: int
    due_date: date | None = None
    remarks: str | None = Field(None, max_length=300)


@router.get("/admin/order-assignments")
def assignments(
    academic_year: str = YEAR,
    order_type: OrderType = Query(...),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return {
        "items": service.list_assignments(session, user.institution_id, academic_year, order_type)
    }


@router.post("/admin/order-assignments", status_code=201)
def add_assignment(
    body: AssignmentIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _run(
        service.add_assignment,
        session,
        user,
        body.academic_year,
        body.order_type,
        body.course_code,
        body.faculty_id,
        body.due_date,
        body.remarks,
    )


@router.delete("/admin/order-assignments/{aid}")
def remove_assignment(
    aid: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, bool]:
    _run(service.remove_assignment, session, user, aid)
    return {"removed": True}


# ---------------- generate, issue, list ----------------


class GenerateIn(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")
    order_type: OrderType


@router.post("/admin/orders/generate", status_code=202)
def generate(
    body: GenerateIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Start bulk generation (background job). Unchanged orders are kept; changed ones get a new revision."""
    b = _run(service.start_batch, session, user, body.academic_year, body.order_type)
    tasks.enqueue(b.id)
    session.refresh(b)
    out: dict[str, Any] = service.batch_out(b)
    return out


@router.get("/admin/orders/batches/{bid}")
def batch(bid: int, user: User = Admin, session: Session = Depends(get_session)) -> dict[str, Any]:
    b = session.get(OrderBatch, bid)
    if b is None or b.institution_id != user.institution_id:
        raise HTTPException(404, "Batch not found")
    return service.batch_out(b)


@router.post("/admin/orders/issue")
def issue(
    body: GenerateIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, int]:
    """Issue every generated order of the type: notify each faculty member (once)."""
    return service.issue(session, user, body.academic_year, body.order_type)


@router.get("/admin/orders")
def list_orders(
    academic_year: str = YEAR,
    order_type: OrderType = Query(...),
    status: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.admin_list(
        session, user.institution_id, academic_year, order_type, status, q, page, size
    )


@router.get("/admin/orders/{oid}/pdf")
def admin_pdf(oid: int, user: User = Admin, session: Session = Depends(get_session)) -> Response:
    data, name = _run(service.download_admin, session, user.institution_id, oid)
    return _pdf(data, name)


@router.get("/admin/orders/preview.pdf")
def preview(
    academic_year: str = YEAR,
    order_type: OrderType = Query(...),
    faculty_id: int | None = None,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> Response:
    """One order rendered with the current templates and data, nothing saved (sample data when there is none)."""
    try:
        return _pdf(
            service.preview(session, user, academic_year, order_type, faculty_id),
            f"preview-{order_type.value.lower()}.pdf",
        )
    except Exception as exc:  # a broken template must explain itself, not 500
        raise HTTPException(422, f"Preview failed: {exc}") from exc


# ---------------- templates ----------------


@router.get("/admin/order-templates")
def templates(user: User = Admin, session: Session = Depends(get_session)) -> dict[str, Any]:
    return {"items": service.list_templates(session, user.institution_id)}


@router.get("/admin/order-templates/{name}")
def template(
    name: str, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _run(service.get_template, session, user.institution_id, name)


@router.put("/admin/order-templates/{name}")
async def replace_template(
    name: str,
    file: UploadFile = File(...),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Upload a replacement .html template. It is validated (syntax, placeholders, sandbox, drawing) before use."""
    raw = await file.read(T.MAX_BYTES + 1)
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "The template must be UTF-8 text") from exc
    return _run(service.save_template, session, user, name, content)


@router.delete("/admin/order-templates/{name}")
def reset_template(
    name: str, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _run(service.reset_template, session, user, name)


# ---------------- faculty ----------------


@router.get("/me/orders")
def my_orders(user: User = Own, session: Session = Depends(get_session)) -> dict[str, Any]:
    return {"items": service.my_orders(session, user)}


@router.get("/me/orders/{oid}/pdf")
def my_order_pdf(oid: int, user: User = Own, session: Session = Depends(get_session)) -> Response:
    """Download my order; the first download marks it VIEWED."""
    data, name = _run(service.download_own, session, user, oid)
    return _pdf(data, name)
