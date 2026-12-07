from fastapi.testclient import TestClient

from app.models import UserRole
from tests.conftest import TEST_PASSWORD, create_user


def bearer(client: TestClient, db_session, role: UserRole = UserRole.CLINICAL_REVIEWER) -> str:
    user = create_user(db_session, email=f"{role.value.casefold()}@example.com", role=role)
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 200
    return f"Bearer {response.json()['access_token']}"


def test_patient_crud_search_filters_pagination_and_history(client: TestClient, db_session) -> None:
    auth = {"Authorization": bearer(client, db_session)}
    created = client.post(
        "/api/v1/patients",
        json={"patient_reference": "SYN-CKD-001", "age": 58, "sex": "unspecified", "ckd_stage": "G3a"},
        headers=auth,
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    retrieved = client.get(f"/api/v1/patients/{patient['id']}", headers=auth)
    assert retrieved.status_code == 200
    assert retrieved.json()["patient_reference"] == "SYN-CKD-001"

    search = client.get("/api/v1/patients/search?patient_reference=SYN-CKD-001", headers=auth)
    assert search.status_code == 200
    assert search.json()["id"] == patient["id"]

    listing = client.get("/api/v1/patients?search=CKD&ckd_stage=G3a&page=1&page_size=1", headers=auth)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["pages"] == 1

    updated = client.patch(
        f"/api/v1/patients/{patient['id']}", json={"age": 59}, headers=auth
    )
    assert updated.status_code == 200
    assert updated.json()["age"] == 59

    diagnosis = client.post(
        f"/api/v1/patients/{patient['id']}/diagnoses",
        json={"code": "N18.3", "description": "Synthetic CKD stage 3 diagnosis", "source": "synthetic"},
        headers=auth,
    )
    assert diagnosis.status_code == 201
    history = client.get(f"/api/v1/patients/{patient['id']}/history", headers=auth)
    assert history.status_code == 200
    assert history.json()["diagnoses"][0]["code"] == "N18.3"


def test_patient_reference_is_unique_and_age_is_valid(client: TestClient, db_session) -> None:
    auth = {"Authorization": bearer(client, db_session, UserRole.CARE_MANAGER)}
    payload = {"patient_reference": "SYN-UNIQUE", "age": 40, "sex": "unspecified"}
    assert client.post("/api/v1/patients", json=payload, headers=auth).status_code == 201
    assert client.post("/api/v1/patients", json=payload, headers=auth).status_code == 409
    assert client.post(
        "/api/v1/patients",
        json={"patient_reference": "SYN-AGE", "age": 140, "sex": "unspecified"},
        headers=auth,
    ).status_code == 422
