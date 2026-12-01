"""Decides whether the demo seed may run from the command line. Pure: no database.

Demo data (fake students, a shared demo password) must never reach a production database. The seed
runs only when ALLOW_DEMO_SEED is set and the environment is not production.
"""

from __future__ import annotations


def refusal(app_env: str, environment: str, allow_demo_seed: bool) -> str | None:
    """None when the demo seed may run; otherwise the reason it is refused."""
    if "production" in {app_env.strip().lower(), environment.strip().lower()}:
        return (
            "Demo seed refused: this is a production environment. Demo data is never loaded here."
        )
    if not allow_demo_seed:
        return "Demo seed is off. Set ALLOW_DEMO_SEED=true in a development .env to load demo data."
    return None
