"""Initial passwords for student login accounts. Pure: no database.

Every account gets its own random password, never a shared default. The password is shown to the
admin once, when the account is created or reset, and only its hash is stored.
"""

from __future__ import annotations

import secrets
import string

_ALPHABET = string.ascii_letters + string.digits


def generate_password(length: int = 16) -> str:
    """Random password from letters and digits, using the OS random source."""
    if length < 12:
        raise ValueError("password length must be at least 12")
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))
