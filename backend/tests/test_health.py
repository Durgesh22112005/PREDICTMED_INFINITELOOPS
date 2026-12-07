from fastapi.testclient import TestClient
from sqlalchemy import text


def test_application_starts_and_openapi_is_available(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "/api/v1/health" in response.json()["paths"]


def test_health_endpoint_returns_status_and_version(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.0.0"}


def test_database_health_executes_query(client: TestClient) -> None:
    response = client.get("/api/v1/health/db")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_sqlalchemy_session_lifecycle(db_session) -> None:
    assert db_session.execute(text("SELECT 1")).scalar_one() == 1
