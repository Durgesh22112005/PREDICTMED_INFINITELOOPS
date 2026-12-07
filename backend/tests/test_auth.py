from fastapi.testclient import TestClient

from app.models import UserRole
from tests.conftest import TEST_PASSWORD, create_user


def register(client: TestClient, email: str = "reviewer@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Synthetic Reviewer", "email": email, "password": TEST_PASSWORD, "role": "ADMIN"},
    )
    assert response.status_code == 201
    return response.json()


def login(client: TestClient, email: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_registration_login_current_user_and_logout(client: TestClient) -> None:
    created = register(client)
    assert created["role"] == "CARE_MANAGER"
    assert "password_hash" not in created

    token = login(client, created["email"])
    headers = {"Authorization": f"Bearer {token}"}
    current = client.get("/api/v1/auth/me", headers=headers)
    assert current.status_code == 200
    assert current.json()["id"] == created["id"]

    logout = client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 204
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_duplicate_registration_and_invalid_login(client: TestClient) -> None:
    register(client)
    duplicate = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Other User", "email": "reviewer@example.com", "password": TEST_PASSWORD},
    )
    assert duplicate.status_code == 409
    assert client.post(
        "/api/v1/auth/login", json={"email": "reviewer@example.com", "password": "incorrect-password"}
    ).status_code == 401


def test_invalid_jwt_is_rejected(client: TestClient) -> None:
    response = client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


def test_profile_can_be_updated_without_exposing_credentials(client: TestClient) -> None:
    user = register(client, "profile@example.com")
    token = login(client, user["email"])
    headers = {"Authorization": f"Bearer {token}"}
    updated = client.patch("/api/v1/users/me", json={"full_name": "Updated Synthetic Name"}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Updated Synthetic Name"
    assert "password_hash" not in updated.json()
    assert client.patch("/api/v1/users/me", json={"email": None}, headers=headers).status_code == 422


def test_role_based_access_and_admin_account_controls(client: TestClient, db_session) -> None:
    admin = create_user(db_session, email="admin@example.com", role=UserRole.ADMIN)
    analyst = create_user(db_session, email="analyst@example.com", role=UserRole.DATA_ANALYST)
    admin_token = login(client, admin.email)
    analyst_token = login(client, analyst.email)

    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 403
    assert client.post(
        "/api/v1/patients",
        json={"patient_reference": "SYN-DENY", "age": 45, "sex": "unspecified"},
        headers={"Authorization": f"Bearer {analyst_token}"},
    ).status_code == 403

    created = client.post(
        "/api/v1/users",
        json={"full_name": "Synthetic Analyst", "email": "new-analyst@example.com", "password": TEST_PASSWORD, "role": "DATA_ANALYST"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert created.status_code == 201
    assert created.json()["role"] == "DATA_ANALYST"
    assert client.get("/api/v1/users", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200
    assert client.get(
        f"/api/v1/users/{created.json()['id']}", headers={"Authorization": f"Bearer {admin_token}"}
    ).status_code == 200

    role_change = client.patch(
        f"/api/v1/users/{analyst.id}/role",
        json={"role": "CARE_MANAGER"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert role_change.status_code == 200
    assert role_change.json()["role"] == "CARE_MANAGER"

    disabled = client.patch(
        f"/api/v1/users/{analyst.id}/status",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {analyst_token}"}).status_code == 401
    enabled = client.patch(
        f"/api/v1/users/{analyst.id}/status",
        json={"is_active": True},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert enabled.status_code == 200
    assert enabled.json()["is_active"] is True
