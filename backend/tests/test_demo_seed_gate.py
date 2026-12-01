"""Phase 6: demo seed is refused in production and off by default. Pure: no database."""

from app.seed.gate import refusal


def test_off_by_default_is_refused_with_a_hint() -> None:
    reason = refusal("development", "dev", allow_demo_seed=False)
    assert reason is not None and "ALLOW_DEMO_SEED" in reason


def test_allowed_in_development() -> None:
    assert refusal("development", "dev", allow_demo_seed=True) is None


def test_production_is_refused_even_when_allowed() -> None:
    assert refusal("production", "dev", allow_demo_seed=True) is not None
    assert refusal("development", "production", allow_demo_seed=True) is not None


def test_production_check_ignores_case_and_spaces() -> None:
    assert refusal(" PRODUCTION ", "dev", allow_demo_seed=True) is not None
