"""Integration tests for API health checks."""

from __future__ import annotations

from fastapi.testclient import TestClient

from drama_engine.api.main import app


def test_health_endpoint_returns_ok() -> None:
    """GET /health returns the expected liveness payload."""

    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
