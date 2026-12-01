# ADR-0001 Modular monolith
Context: one college now, many later; small team. Decision: single FastAPI codebase, one package per module, strict module boundaries. Alternatives: microservices (ops overhead). Consequences: simple deploy; modules extractable later.
