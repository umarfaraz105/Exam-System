"""Formal orders (Phase 8): bulk generation for every faculty member, supervision itemised by day and session time,
QP setting and valuation from assignments, replacing a template changes the output with no code change, revisions only
for what changed, issue through the notification layer, viewed tracking, and template safety."""

import io
from typing import Any

import pdfplumber
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.storage import get_storage
from app.models import (
    AuditLog,
    DutyAssignment,
    DutyPlan,
    Notification,
    Order,
    OrderAssignment,
    OrderBatch,
    OrderTemplate,
    OrderType,
    User,
)
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN = "examsection@demo.edu"
YEAR = "2025-26"


def text_of(pdf: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return "\n".join(p.extract_text() or "" for p in doc.pages)


@pytest.fixture
def roster(client, db: Session):  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    pid = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR}).json()["id"]
    assert client.post(f"{API}/duty/plans/{pid}/publish", headers=h).status_code == 200
    yield {"admin": h, "plan": pid}
    db.rollback()
    db.execute(delete(Order))
    db.execute(delete(OrderBatch))
    db.execute(delete(OrderAssignment))
    db.execute(delete(OrderTemplate))
    db.execute(delete(Notification))
    db.execute(delete(AuditLog).where(AuditLog.action.like("order.%")))
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.commit()


def generate(client, h: dict[str, str], otype: str = "SUPERVISION") -> dict[str, Any]:  # type: ignore[no-untyped-def]
    r = client.post(
        f"{API}/admin/orders/generate", headers=h, json={"academic_year": YEAR, "order_type": otype}
    )
    assert r.status_code == 202, r.text
    b = client.get(f"{API}/admin/orders/batches/{r.json()['id']}", headers=h).json()
    assert b["status"] == "DONE", b
    return b


def orders(
    db: Session,
    otype: OrderType = OrderType.SUPERVISION,
    status: tuple[str, ...] = ("GENERATED", "ISSUED", "VIEWED"),
) -> list[Order]:
    db.expire_all()
    return list(
        db.scalars(
            select(Order).where(Order.type == otype, Order.status.in_(status)).order_by(Order.id)
        )
    )


# ---------------------------------------------------------------- bulk generation


def test_supervision_orders_for_every_faculty_member_with_duties(
    client, db: Session, roster
) -> None:  # type: ignore[no-untyped-def]
    b = generate(client, roster["admin"])
    people = db.scalar(
        select(func.count(func.distinct(DutyAssignment.faculty_id))).where(
            DutyAssignment.plan_id == roster["plan"]
        )
    )
    assert b["created"] == b["done"] == b["total"] == people > 0 and b["failed"] == 0
    got = orders(db)
    assert len(got) == people and len({o.order_no for o in got}) == people
    assert all(o.order_no.startswith(f"EXAM/{YEAR}/SUP/") for o in got)
    # every PDF exists and lists that person's duties by day and session timing
    o = max(got, key=lambda x: len(x.details["duties"]))
    text = text_of(get_storage().load(o.pdf_path))
    u = db.get(User, o.faculty_id)
    assert u.name in text and o.order_no in text and "Examination Supervision Duty" in text
    for d in o.details["duties"]:
        assert d["date_text"] in text and d["day"] in text
        assert (
            d["start_time_label"] in text
            and d["end_time_label"] in text
            and d["session_label"] in text
        )
    assert len(o.details["duties"]) == db.scalar(
        select(func.count())
        .select_from(DutyAssignment)
        .where(DutyAssignment.faculty_id == o.faculty_id)
    )


def test_regenerating_with_nothing_changed_creates_nothing(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    first = generate(client, roster["admin"])
    again = generate(client, roster["admin"])
    assert (
        again["created"] == 0
        and again["unchanged"] == first["created"]
        and again["superseded"] == 0
    )


def test_only_changed_orders_get_a_new_revision(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    generate(client, roster["admin"])
    d = db.scalar(
        select(DutyAssignment)
        .where(DutyAssignment.plan_id == roster["plan"])
        .order_by(DutyAssignment.id)
        .limit(1)
    )
    busy = set(
        db.scalars(
            select(DutyAssignment.faculty_id).where(
                DutyAssignment.exam_date == d.exam_date, DutyAssignment.shift == d.shift
            )
        )
    )
    free = db.scalar(select(User.id).where(User.role == "FACULTY", User.id.not_in(busy)).limit(1))
    old_holder, d.faculty_id = d.faculty_id, free
    db.commit()
    b = generate(client, roster["admin"])
    assert b["created"] == 2 and b["superseded"] == 2  # the two people whose duties changed
    revised = {o.faculty_id: o for o in orders(db) if o.revision == 1}
    if old_holder in revised:
        assert revised[old_holder].order_no.endswith("-R1")
    assert free in revised or free in {o.faculty_id for o in orders(db) if o.revision == 0}


def test_qp_setting_and_valuation_from_assignments(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    f1, f2 = db.scalars(
        select(User.id).where(User.role == "FACULTY").order_by(User.id).limit(2)
    ).all()
    assert (
        client.post(
            f"{API}/admin/orders/generate",
            headers=h,
            json={"academic_year": YEAR, "order_type": "QP_SETTING"},
        ).status_code
        == 409
    )  # no assignments yet
    for t, fid, course in (
        ("QP_SETTING", f1, "CSE301"),
        ("QP_SETTING", f1, "CSE304"),
        ("VALUATION", f1, "CSE301"),
        ("VALUATION", f2, "CSE301"),
    ):
        r = client.post(
            f"{API}/admin/order-assignments",
            headers=h,
            json={
                "academic_year": YEAR,
                "order_type": t,
                "course_code": course,
                "faculty_id": fid,
                "due_date": "2026-10-20",
                "remarks": "Bring the sealed cover",
            },
        )
        assert r.status_code == 201, r.text
    dup = client.post(
        f"{API}/admin/order-assignments",
        headers=h,
        json={
            "academic_year": YEAR,
            "order_type": "QP_SETTING",
            "course_code": "CSE301",
            "faculty_id": f1,
        },
    )
    assert dup.status_code == 409
    assert (
        client.post(
            f"{API}/admin/order-assignments",
            headers=h,
            json={
                "academic_year": YEAR,
                "order_type": "SUPERVISION",
                "course_code": "CSE301",
                "faculty_id": f1,
            },
        ).status_code
        == 422
    )
    generate(client, h, "QP_SETTING")
    qp = orders(db, OrderType.QP_SETTING)
    assert len(qp) == 1 and [c["course_code"] for c in qp[0].details["courses"]] == [
        "CSE301",
        "CSE304",
    ]
    text = text_of(get_storage().load(qp[0].pdf_path))
    assert (
        "Question Paper Setting" in text
        and "CSE304" in text
        and "20 Oct 2026" in text
        and "4 h" in text
    )  # design paper: 4 hours
    generate(client, h, "VALUATION")
    val = {o.faculty_id: o for o in orders(db, OrderType.VALUATION)}
    assert set(val) == {f1, f2}
    assert (
        val[f1].details["courses"][0]["scripts"] == 55
    )  # 110 students split between two evaluators
    assert "55" in text_of(get_storage().load(val[f2].pdf_path))


# ---------------------------------------------------------------- templates


MARKER = "MENTOR-OFFICIAL-TEMPLATE-v1"


def upload(client, h: dict[str, str], name: str, content: str):  # type: ignore[no-untyped-def]
    return client.put(
        f"{API}/admin/order-templates/{name}",
        headers=h,
        files={"file": (f"{name}.html", content.encode(), "text/html")},
    )


def test_replacing_a_template_changes_output_without_code_change(
    client, db: Session, roster
) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    generate(client, h)
    custom = (
        '{% extends "base.html" %}{% block heading %}'
        + MARKER
        + "{% endblock %}{% block body %}<p>Duties: {{ total_duties }}</p>{% for d in duties %}<p>{{ d.date_text }} {{ d.session }}</p>{% endfor %}{% endblock %}"
    )
    assert upload(client, h, "supervision", custom).status_code == 200
    lst = {
        t["name"]: t for t in client.get(f"{API}/admin/order-templates", headers=h).json()["items"]
    }
    assert lst["supervision"]["source"] == "custom" and lst["base"]["source"] == "default"
    b = generate(client, h)
    assert (
        b["created"] == b["superseded"] > 0
    )  # the template changed, so every order is regenerated
    o = orders(db)[0]
    assert o.revision == 1 and MARKER in text_of(get_storage().load(o.pdf_path))
    assert client.delete(f"{API}/admin/order-templates/supervision", headers=h).status_code == 200
    generate(client, h)
    o = orders(db)[0]
    assert o.revision == 2 and MARKER not in text_of(get_storage().load(o.pdf_path))
    assert (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "order.template_replace")
        )
        == 1
    )


def test_replacing_the_base_template_affects_every_order_type(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    base = "<h2>LETTERHEAD-X</h2><h1>{% block heading %}{% endblock %}</h1><p>{{ faculty.name }} {{ order_no }}</p>{% block body %}{% endblock %}"
    assert upload(client, h, "base", base).status_code == 200
    pdf = client.get(
        f"{API}/admin/orders/preview.pdf?academic_year={YEAR}&order_type=VALUATION", headers=h
    )
    assert pdf.status_code == 200 and "LETTERHEAD-X" in text_of(pdf.content)
    assert db.scalar(select(func.count()).select_from(Order)) == 0  # preview saves nothing


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{{ ''.__class__.__mro__[1].__subclasses__() }}", "Not allowed"),
        ("{{ faculty.name.__class__ }}", "Not allowed"),
        ("{% for d in duties %}<p>{{ d.date }}</p>", "Syntax error"),
        ("<p>{{ faculty.nmae }}</p>", "nmae"),
        ("", "empty"),
    ],
)
def test_bad_templates_are_rejected(
    client, db: Session, roster, content: str, message: str
) -> None:  # type: ignore[no-untyped-def]
    r = upload(client, roster["admin"], "supervision", content)
    assert r.status_code == 422 and message in r.json()["detail"], r.json()
    assert db.scalar(select(OrderTemplate.id)) is None


def test_template_cannot_read_files_or_urls(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    sneaky = '{% extends "base.html" %}{% block body %}<img src="file:///etc/passwd" width="50"><img src="http://169.254.169.254/latest"><script>x</script><p>ok</p>{% endblock %}'
    assert upload(client, h, "supervision", sneaky).status_code == 200
    pdf = client.get(
        f"{API}/admin/orders/preview.pdf?academic_year={YEAR}&order_type=SUPERVISION", headers=h
    ).content
    text = text_of(pdf)
    assert "root:" not in text and "ok" in text
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        assert sum(len(p.images) for p in doc.pages) == 0  # nothing was fetched or embedded


def test_unknown_template_name(client, roster) -> None:  # type: ignore[no-untyped-def]
    assert upload(client, roster["admin"], "../etc", "<p>x</p>").status_code in (404, 422)
    assert (
        client.get(f"{API}/admin/order-templates/nope", headers=roster["admin"]).status_code == 404
    )


# ---------------------------------------------------------------- issue and view


def test_issue_notify_and_viewed(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    generate(client, h)
    n = len(orders(db))
    assert client.post(
        f"{API}/admin/orders/issue",
        headers=h,
        json={"academic_year": YEAR, "order_type": "SUPERVISION"},
    ).json() == {"issued": n}
    assert client.post(
        f"{API}/admin/orders/issue",
        headers=h,
        json={"academic_year": YEAR, "order_type": "SUPERVISION"},
    ).json() == {"issued": 0}
    assert (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.type == "ORDER_ISSUED")
        )
        == n
    )
    o = orders(db)[0]
    owner = db.get(User, o.faculty_id)
    fh = login(client, owner.email)
    mine = client.get(f"{API}/me/orders", headers=fh).json()["items"]
    assert [x["id"] for x in mine] == [o.id] and mine[0]["status"] == "ISSUED"
    assert client.get(f"{API}/admin/orders/{o.id}/pdf", headers=h).status_code == 200
    db.expire_all()
    assert db.get(Order, o.id).status == "ISSUED"  # an admin download does not count as viewed
    r = client.get(f"{API}/me/orders/{o.id}/pdf", headers=fh)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    db.expire_all()
    assert db.get(Order, o.id).status == "VIEWED" and db.get(Order, o.id).viewed_at is not None
    other = db.scalar(select(User).where(User.role == "FACULTY", User.id != o.faculty_id).limit(1))
    assert (
        client.get(f"{API}/me/orders/{o.id}/pdf", headers=login(client, other.email)).status_code
        == 404
    )
    log = client.get(
        f"{API}/admin/orders?academic_year={YEAR}&order_type=SUPERVISION", headers=h
    ).json()
    assert log["counts"]["VIEWED"] == 1 and log["counts"]["ISSUED"] == n - 1
    # the notification text points the faculty member to their orders
    title = client.get(f"{API}/me/notifications", headers=fh).json()["items"][0]["title"]
    assert title.startswith("New order")


def test_withdrawn_order_is_announced(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    generate(client, h)
    client.post(
        f"{API}/admin/orders/issue",
        headers=h,
        json={"academic_year": YEAR, "order_type": "SUPERVISION"},
    )
    fid = orders(db)[0].faculty_id
    db.execute(delete(DutyAssignment).where(DutyAssignment.faculty_id == fid))
    db.commit()
    generate(client, h)
    assert (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.type == "ORDER_WITHDRAWN", Notification.user_id == fid)
        )
        == 1
    )
    assert fid not in {o.faculty_id for o in orders(db)}


def test_one_generation_at_a_time_and_needs_a_roster(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    h = roster["admin"]
    db.add(
        OrderBatch(
            institution_id=1,
            academic_year=YEAR,
            order_type=OrderType.SUPERVISION,
            status="RUNNING",
            total=0,
            done=0,
            failed=0,
            created=0,
            superseded=0,
            unchanged=0,
        )
    )
    db.commit()
    r = client.post(
        f"{API}/admin/orders/generate",
        headers=h,
        json={"academic_year": YEAR, "order_type": "SUPERVISION"},
    )
    assert r.status_code == 409 and "still running" in r.json()["detail"]
    r = client.post(
        f"{API}/admin/orders/generate",
        headers=h,
        json={"academic_year": "2099-00", "order_type": "SUPERVISION"},
    )
    assert r.status_code == 409 and "duty roster" in r.json()["detail"]


def test_rbac(client, roster) -> None:  # type: ignore[no-untyped-def]
    for who in ("faculty10@demo.edu", "staff@demo.edu", "1ke23cs001@demo.edu"):
        h = login(client, who)
        assert (
            client.get(
                f"{API}/admin/orders?academic_year={YEAR}&order_type=SUPERVISION", headers=h
            ).status_code
            == 403
        )
        assert client.get(f"{API}/admin/order-templates", headers=h).status_code == 403
    assert (
        client.get(f"{API}/me/orders", headers=login(client, "1ke23cs001@demo.edu")).status_code
        == 403
    )
