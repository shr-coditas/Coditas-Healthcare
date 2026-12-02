"""M0-AC3: GET /health returns 200 with the database connectivity status."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.api import health
from app.main import app


def test_m0_ac3_health_reports_database_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "database_is_reachable", lambda engine: True)
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_m0_ac3_health_reports_database_unavailable_with_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "database_is_reachable", lambda engine: False)
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unavailable"}


def test_m0_ac3_health_allows_dashboard_origin() -> None:
    response = TestClient(app).get("/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


@pytest.mark.db
def test_m0_ac3_health_against_real_database(test_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "get_engine", lambda: test_engine)
    assert TestClient(app).get("/health").json()["database"] == "ok"
