"""Exam cycle abstraction: the scheduling unit (institution, academic_year, scope).

Scope = semester number as string ("1"..."8") for single-semester schedules,
or "" for legacy whole-year behavior.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session
    from app.models import Role


@dataclass(frozen=True)
class Cycle:
    """Encapsulates (year, scope) as the scheduling key.

    Old callers use Cycle(year, "") for whole-year behavior.
    New cycle-aware code passes explicit semester scopes.
    """

    year: str
    scope: str = ""

    def label(self) -> str:
        """Human-readable label for display.

        Returns:
            "ESA · Odd term · 2026-27" for odd semesters (1,3,5,7)
            "ESA · Even term · 2026-27" for even semesters (2,4,6,8)
            "2025-26" for legacy empty scope
        """
        if not self.scope:
            return self.year

        # Determine term from scope (semester number)
        try:
            sem = int(self.scope)
            term = "Odd" if sem % 2 == 1 else "Even"
            return f"ESA · {term} term · {self.year}"
        except ValueError:
            # Fallback for non-numeric scopes
            return f"ESA · {self.scope} · {self.year}"

    def is_odd_term(self) -> bool:
        """True if scope represents an odd-semester cycle (1, 3, 5, 7)."""
        try:
            return int(self.scope) % 2 == 1
        except (ValueError, TypeError):
            return False

    def is_even_term(self) -> bool:
        """True if scope represents an even-semester cycle (2, 4, 6, 8)."""
        try:
            return int(self.scope) % 2 == 0 and int(self.scope) > 0
        except (ValueError, TypeError):
            return False

    def term(self) -> str:
        """Return 'ODD' or 'EVEN' for cycle registry, empty string for legacy scope."""
        if not self.scope:
            return ""
        try:
            sem = int(self.scope)
            return "ODD" if sem % 2 == 1 else "EVEN"
        except ValueError:
            return ""



def get_accessible_years(
    session: "Session",
    institution_id: int,
    academic_year: str | None,
    user_role: "Role",
) -> list[str]:
    """Get list of academic years the user can access based on cycle status.

    Args:
        session: Database session
        institution_id: Institution ID
        academic_year: Optional academic year filter
        user_role: User's role

    Returns:
        List of academic year strings that are accessible

    Rules:
        - ADMIN: Can access all cycles (OPEN, CLOSED, ARCHIVED)
        - Other roles: Can only access OPEN cycles
        - If no cycle record exists for a year, it's accessible (legacy behavior)
    """
    from sqlalchemy import select
    from app.models import ExamCycle, ExamCycleStatus, Role

    query = select(ExamCycle.academic_year.distinct()).where(
        ExamCycle.institution_id == institution_id
    )

    if academic_year:
        query = query.where(ExamCycle.academic_year == academic_year)

    # Non-admin users can only see OPEN cycles
    if user_role != Role.ADMIN:
        query = query.where(ExamCycle.status == ExamCycleStatus.OPEN)

    years = list(session.scalars(query).all())
    return years


def is_cycle_accessible(
    session: "Session",
    institution_id: int,
    academic_year: str,
    user_role: "Role",
) -> bool:
    """Check if a user can access data from a specific cycle.

    Args:
        session: Database session
        institution_id: Institution ID
        academic_year: Academic year (e.g., "2025-26")
        user_role: User's role

    Returns:
        True if accessible, False otherwise

    Rules:
        - ADMIN: Can access all cycles
        - Others: Can only access OPEN cycles
        - If no cycle record exists, allow access (legacy behavior)
    """
    from sqlalchemy import func, select
    from app.models import ExamCycle, ExamCycleStatus, Role

    if user_role == Role.ADMIN:
        return True  # Admins can access everything

    base = select(ExamCycle).where(
        ExamCycle.institution_id == institution_id,
        ExamCycle.academic_year == academic_year,
    )
    total_count = session.scalar(select(func.count()).select_from(base.subquery()))

    # If no cycle record exists for this year, allow access (legacy behavior)
    if total_count == 0:
        return True

    # True only if at least one cycle for the year is OPEN
    open_count = session.scalar(
        select(func.count()).select_from(
            base.where(ExamCycle.status == ExamCycleStatus.OPEN).subquery()
        )
    )
    return (open_count or 0) > 0
