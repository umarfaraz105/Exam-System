"""Unexpected server errors return JSON with a request reference (never a plain-text page)."""

from fastapi.testclient import TestClient

from app.main import app


def _boom() -> None:
    raise RuntimeError("simulated crash")


app.add_api_route("/__test_boom", _boom, methods=["GET"])


def test_unhandled_error_is_json_with_reference() -> None:
    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/__test_boom", headers={"x-request-id": "req-123"})
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert body["request_id"] == "req-123"
    assert "req-123" in body["detail"]
    assert r.headers["x-request-id"] == "req-123"
