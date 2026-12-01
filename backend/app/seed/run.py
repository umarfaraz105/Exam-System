"""Idempotent seed: 3 depts, 300+ students, 40 faculty, 24 blocks, electives, buildings EC/Civil/MBA.

Run: python -m app.seed.run   (all passwords: see SEED_PASSWORD below; dev only)
"""

from datetime import date, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.rules_store import DEFAULT_RULES
from app.core.security import hash_password
from app.models import (
    Block,
    Building,
    Course,
    CourseRegistration,
    ExamSession,
    Institution,
    Role,
    Room,
    RuleConfig,
    Shift,
    Student,
    User,
)

SEED_PASSWORD = "Passw0rd!"
DEPTS = {"CSE": "1KE23CS", "ECE": "1KE23EC", "CIVIL": "1KE23CV"}
BUILDINGS = {"EC": 8, "Civil": 8, "MBA": 8}  # rooms per building


STAFF_EMAIL = "staff@demo.edu"


def ensure_staff(session: Session) -> int:
    """Add the demo Exam Office STAFF login if missing (databases seeded before the STAFF role existed)."""
    if session.scalar(select(User).where(User.email == STAFF_EMAIL)) is not None:
        return 0
    session.add(
        User(
            institution_id=1,
            name="Exam Office Staff",
            email=STAFF_EMAIL,
            password_hash=hash_password(SEED_PASSWORD),
            role=Role.STAFF,
        )
    )
    session.commit()
    return 1


def seed(session: Session) -> dict[str, int]:
    if session.scalar(select(Institution).limit(1)) is not None:
        return {"skipped": 1, "staff_added": ensure_staff(session)}
    session.add(Institution(id=1, name="Demo College"))
    session.flush()
    pw = hash_password(SEED_PASSWORD)  # hash once, reuse (PBKDF2 is slow by design)

    def user(**kw: object) -> User:
        u = User(institution_id=1, password_hash=pw, **kw)
        session.add(u)
        return u

    user(
        name="Principal",
        email="principal@demo.edu",
        role=Role.ADMIN,
        is_principal=True,
        years_of_experience=30,
        is_phd=True,
    )
    user(name="Exam Section", email="examsection@demo.edu", role=Role.ADMIN)
    user(name="Exam Office Staff", email=STAFF_EMAIL, role=Role.STAFF)

    for i in range(40):
        dept = list(DEPTS)[i % 3]
        user(
            name=f"Faculty {i + 1}",
            email=f"faculty{i + 1}@demo.edu",
            role=Role.FACULTY,
            department=dept,
            years_of_experience=2 + (i * 7) % 28,
            is_phd=i % 5 == 0,
            is_hod=i < 3,
            is_dean=i in (3, 4),
        )

    courses: list[Course] = []
    for d in DEPTS:
        for n in range(1, 5):
            courses.append(
                Course(
                    institution_id=1,
                    course_code=f"{d}{300 + n}",
                    name=f"{d} Core {n}",
                    department=d,
                    credits=3 if n % 2 else 2,
                    is_design=n == 4,
                )
            )
        for n in range(1, 3):
            courses.append(
                Course(
                    institution_id=1,
                    course_code=f"{d}E{n}",
                    name=f"{d} Elective {n}",
                    department=d,
                    credits=3,
                    is_elective=True,
                )
            )
    session.add_all(courses)

    count = 0
    for d, prefix in DEPTS.items():
        for n in range(1, 111):  # 330 students
            usn = f"{prefix}{n:03d}"
            session.add(
                Student(
                    institution_id=1,
                    usn=usn,
                    name=f"{d} Student {n}",
                    department=d,
                    branch=d,
                    semester=5,
                    email=f"{usn.lower()}@demo.edu",
                )
            )
            session.add(
                User(
                    institution_id=1,
                    name=f"{d} Student {n}",
                    email=f"{usn.lower()}@demo.edu",
                    password_hash=pw,
                    role=Role.STUDENT,
                    department=d,
                    usn=usn,
                )
            )
            count += 1
    session.flush()
    for d, prefix in DEPTS.items():
        core = [c.course_code for c in courses if c.department == d and not c.is_elective]
        elect = [c.course_code for c in courses if c.department == d and c.is_elective]
        for n in range(1, 111):
            for code in [*core, elect[n % 2]]:
                session.add(
                    CourseRegistration(
                        institution_id=1,
                        usn=f"{prefix}{n:03d}",
                        course_code=code,
                        semester=5,
                        academic_year="2025-26",
                    )
                )

    start = date(2026, 11, 2)
    block_no = 0
    for name, nrooms in BUILDINGS.items():
        b = Building(institution_id=1, name=name)
        session.add(b)
        session.flush()
        for r in range(1, nrooms + 1):
            room = Room(
                institution_id=1,
                room_no=f"{name[0]}{100 + r}",
                building_id=b.id,
                rows=6,
                columns=8,
                capacity=48,
            )
            session.add(room)
            session.flush()
            block_no += 1
            session.add(
                Block(
                    institution_id=1,
                    exam_date=start,
                    shift=Shift.MORNING,
                    room_id=room.id,
                    block_no=block_no,
                )
            )
    session.add(
        ExamSession(institution_id=1, code="FN", shift=Shift.MORNING, start_time=time(9, 30))
    )
    session.add(
        ExamSession(institution_id=1, code="AN", shift=Shift.AFTERNOON, start_time=time(14, 0))
    )
    for k, (v, desc) in DEFAULT_RULES.items():
        session.add(RuleConfig(institution_id=1, key=k, value=v, description=desc))
    session.commit()
    return {"students": count, "faculty": 40, "blocks": block_no, "courses": len(courses)}


if __name__ == "__main__":
    from app.core.config import settings
    from app.seed.gate import refusal

    reason = refusal(settings.app_env, settings.environment, settings.allow_demo_seed)
    if reason:
        raise SystemExit(reason)
    with SessionLocal() as s:
        print(seed(s))
