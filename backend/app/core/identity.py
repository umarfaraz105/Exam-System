"""Student identifiers (SRN). Structure of an SRN, for example 02FE25BCS414:

    02    campus code
    F     study mode: full-time
    E     academic FACULTY the student is enrolled in: Faculty of Engineering
          (an academic division that holds several departments; it describes the student's
          enrolment, not a teacher, staff member or job category)
    25    admission year (2025)
    B     programme: Bachelor's
    CS    department code (Computer Science)
    414   unique serial number of the student

The SRN is the student identifier now. A legacy USN is still accepted on login. New students get
usn equal to their SRN, so the storage primary key stays stable.

Only the known values are labelled. Other letters in the mode, faculty and programme positions are
accepted structurally, because the full code lists have not been confirmed.
"""

from __future__ import annotations

import re
from typing import Any

SRN_RE = re.compile(r"^(\d{2})([A-Z])([A-Z])(\d{2})([A-Z])([A-Z]{2})(\d{3})$")

MODE_LABELS = {"F": "Full-time"}
FACULTY_LABELS = {"E": "Faculty of Engineering"}
PROGRAMME_LABELS = {"B": "Bachelor's programme"}


def normalize(text: str) -> str:
    """Trim and upper-case an identifier, as typed or read from a file."""
    return text.strip().upper()


def decode_srn(text: str) -> dict[str, Any] | None:
    """Split an SRN into its parts. None when the text does not have the SRN structure."""
    match = SRN_RE.match(normalize(text))
    if match is None:
        return None
    campus, mode, faculty, year, programme, dept, serial = match.groups()
    return {
        "srn": normalize(text),
        "campus_code": campus,
        "study_mode_code": mode,
        "study_mode": MODE_LABELS.get(mode, mode),
        "faculty_code": faculty,
        "faculty": FACULTY_LABELS.get(faculty, faculty),
        "admission_year": 2000 + int(year),
        "programme_code": programme,
        "programme": PROGRAMME_LABELS.get(programme, programme),
        "department_code": dept,
        "serial": serial,
    }


def is_srn(text: str) -> bool:
    return SRN_RE.match(normalize(text)) is not None
