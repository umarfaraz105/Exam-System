"""Docs-vs-code consistency check. Run from the repository root:  python scripts/check_docs.py

Fails (exit 1) when: a required doc or module README is missing; an .env.example key is not a setting; a rule key,
migration, or API route is not mentioned in its document. Routes documented with shorthand such as
`.{csv,pdf}` or `a|b` in API.md are matched by their stem. FastAPI's own /docs, /redoc and /openapi.json are skipped.
"""

from __future__ import annotations

import logging
import os
import re
import sys

sys.path.insert(0, "backend")
logging.disable(logging.CRITICAL)

REQUIRED = [
    "README.md",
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
    "CHANGELOG.md",
]
SKIP = {"/docs", "/docs/oauth2-redirect", "/openapi.json", "/redoc"}


def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def norm(p: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", p.split("?")[0].rstrip("/"))


def documented_routes(text: str) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)]
        if len(cells) < 4:
            continue
        methods = [
            m
            for m in re.split(r"\s*[/,]\s*|\s+or\s+", cells[1])
            if m in ("GET", "POST", "PUT", "DELETE", "PATCH")
        ]
        for path in re.findall(r"(/[A-Za-z0-9_\-./{}\\|*,]+)", cells[2]):
            for alt in re.split(r"\\\|", path):
                for m in methods or ["ANY"]:
                    out.add((m, norm(alt)))
    return out


def main() -> int:
    problems: list[str] = []
    for d in REQUIRED:
        if not os.path.exists(d):
            problems.append(f"missing doc: {d}")
    if not os.path.isdir("docs/DECISIONS") or not os.listdir("docs/DECISIONS"):
        problems.append("docs/DECISIONS is empty")
    for m in sorted(os.listdir("backend/app/modules")):
        p = f"backend/app/modules/{m}"
        if (
            os.path.isdir(p)
            and not m.startswith("__")
            and not os.path.exists(p + "/README.md")
        ):
            problems.append(f"module README missing: {m}")

    from app.core.config import Settings
    from app.core.routes import api_routes
    from app.core.rules_store import DEFAULT_RULES
    from app.main import app

    env = [
        ln.split("=")[0].strip().lower()
        for ln in read(".env.example").splitlines()
        if "=" in ln and not ln.startswith("#")
    ]
    for k in env:
        if k not in Settings.model_fields:
            problems.append(f".env.example key is not a setting: {k}")
    for k in Settings.model_fields:
        if k not in env:
            problems.append(f"setting missing from .env.example: {k}")

    rules = read("docs/RULES.md")
    problems += [
        f"rule key not in docs/RULES.md: {k}" for k in DEFAULT_RULES if k not in rules
    ]
    db = read("docs/DATABASE.md")
    for f in sorted(os.listdir("backend/alembic/versions")):
        if f[:4].isdigit() and f[:4] not in db:
            problems.append(f"migration {f[:4]} not mentioned in docs/DATABASE.md")

    documented = documented_routes(read("docs/API.md"))
    for r in api_routes(app):
        path = norm(r.path.replace("/api/v1", ""))
        if path in SKIP:
            continue
        for m in r.methods:
            if m in ("HEAD", "OPTIONS"):
                continue
            hit = any(dm in (m, "ANY") and dp == path for dm, dp in documented)
            if not hit and re.search(
                r"\.(csv|pdf|zip|\{\})$", path
            ):  # `.{fmt}` routes are documented per format
                hit = any(dp.startswith(path.rsplit(".", 1)[0]) for _, dp in documented)
            if not hit and re.search(
                r"/\{[^}]+\}$", path
            ):  # `/x/{name}` documented as `/x/{a|b|c}`
                hit = any(
                    dm in (m, "ANY") and dp.startswith(path.rsplit("/", 1)[0] + "/{")
                    for dm, dp in documented
                )
            if not hit:
                problems.append(f"route not in docs/API.md: {m} {path}")

    for p in problems:
        print("PROBLEM:", p)
    print(f"{len(problems)} problem(s)" if problems else "docs consistent with code")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
