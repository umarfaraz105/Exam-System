"""Docs match the code (spec section A): every API route is in API.md, every setting in .env.example with the same
default, every rule key in RULES.md, every table in DATABASE.md, every module in ARCHITECTURE.md, and every doc the
spec requires exists. Fails CI when code changes without its documentation."""

import re
from pathlib import Path

import app.main as main
from app.core.config import Settings
from app.core.routes import api_routes
from app.core.rules_store import DEFAULT_RULES
from app.models import Base

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def _norm(p: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", p)


def test_every_api_route_is_documented() -> None:
    doc = {_norm(m) for m in re.findall(r"(/[A-Za-z0-9_\-./{}]+)", (DOCS / "API.md").read_text())}
    missing = []
    for r in api_routes(main.app):
        if not r.path.startswith("/api/v1/"):
            continue
        short = _norm(r.path[len("/api/v1") :])
        base = short.split(".")[0]
        if not (short in doc or any(d.startswith(base) for d in doc)):
            missing.append(r.path)
    assert missing == [], f"add these routes to docs/API.md: {sorted(set(missing))}"


def test_every_setting_is_in_env_example_with_its_default() -> None:
    env = {}
    for line in (ROOT / ".env.example").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip().lower()] = v.strip()
    missing = [f for f in Settings.model_fields if f not in env]
    assert missing == [], f"add to .env.example: {missing}"
    numeric = [
        f
        for f, info in Settings.model_fields.items()
        if isinstance(info.default, int) and not isinstance(info.default, bool)
    ]
    differ = [
        (f, env[f], Settings.model_fields[f].default)
        for f in numeric
        if env[f] != str(Settings.model_fields[f].default)
    ]
    assert differ == [], f".env.example numbers differ from the code defaults: {differ}"


def test_every_rule_key_is_in_rules_md() -> None:
    text = (DOCS / "RULES.md").read_text()
    assert [k for k in DEFAULT_RULES if f"`{k}`" not in text] == []


def test_every_table_is_in_database_md() -> None:
    text = (DOCS / "DATABASE.md").read_text()
    assert [t for t in Base.metadata.tables if t not in text] == []


def test_every_module_is_in_architecture_md() -> None:
    text = (DOCS / "ARCHITECTURE.md").read_text()
    mods = [
        p.name
        for p in (ROOT / "backend/app/modules").iterdir()
        if p.is_dir() and not p.name.startswith("__")
    ]
    assert [m for m in mods if m not in text] == []
    assert all((ROOT / "backend/app/modules" / m / "README.md").exists() for m in mods)


def test_required_docs_exist() -> None:
    need = [
        "README.md",
        "CHANGELOG.md",
        "docs/ARCHITECTURE.md",
        "docs/DATABASE.md",
        "docs/API.md",
        "docs/WORKFLOWS.md",
        "docs/RULES.md",
        "docs/ADDING_A_RULE.md",
        "docs/ROLES_AND_ACCESS.md",
        "docs/NOTIFICATIONS.md",
        "docs/TEMPLATES.md",
        "docs/DEPLOYMENT.md",
        "docs/SECURITY.md",
        "docs/TESTING.md",
        "docs/ASSUMPTIONS.md",
    ]
    assert [n for n in need if not (ROOT / n).exists()] == []
    assert len(list((DOCS / "DECISIONS").glob("*.md"))) >= 14
