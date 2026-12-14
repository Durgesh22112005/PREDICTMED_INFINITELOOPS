from fastapi.testclient import TestClient

from app.models import Patient, UserRole
from tests.conftest import TEST_PASSWORD, assign_test_patient, create_user


def clinical_auth(client: TestClient, db_session) -> dict[str, str]:
    user = create_user(db_session, email="clinical@example.com", role=UserRole.CLINICAL_REVIEWER)
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def patient_id(db_session) -> str:
    patient = Patient(patient_reference="SYN-LAB-001", age=63, sex="unspecified", ckd_stage="G3b")
    db_session.add(patient)
    db_session.commit()
    assign_test_patient(db_session, patient)
    return str(patient.id)


def test_manual_observation_and_lab_history(client: TestClient, db_session) -> None:
    headers = clinical_auth(client, db_session)
    patient = patient_id(db_session)
    response = client.post(
        "/api/v1/lab-results",
        json={
            "patient_id": patient,
            "test_name": "eGFR",
            "test_value": "42.10",
            "unit": "mL/min/1.73m2",
            "observed_at": "2025-01-20T10:15:00Z",
            "source": "synthetic-clinic",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["test_name"] == "eGFR"
    assert result["original_value"] == "42.10"
    assert result["source"] == "synthetic-clinic"
    assert result["observed_at"].endswith("Z") or result["observed_at"].endswith("+00:00")
    assert client.get(f"/api/v1/lab-results/{result['id']}", headers=headers).status_code == 200

    history = client.get(f"/api/v1/lab-results/patient/{patient}", headers=headers)
    assert history.status_code == 200
    assert history.json()["total"] == 1


def test_csv_ingestion_tracks_valid_and_failed_rows(client: TestClient, db_session) -> None:
    headers = clinical_auth(client, db_session)
    patient = patient_id(db_session)
    csv_data = (
        "patient_reference,test_name,test_value,unit,observed_at,source\n"
        "SYN-LAB-001,eGFR,42.10,mL/min/1.73m2,2025-01-20T10:15:00Z,synthetic-file\n"
        "UNKNOWN,creatinine,0.8,mg/dL,2025-01-21,synthetic-file\n"
        "SYN-LAB-001,UACR,25,mg/L,not-a-date,synthetic-file\n"
    )
    response = client.post(
        "/api/v1/lab-results/ingest/csv",
        files={"file": ("synthetic-labs.csv", csv_data.encode(), "text/csv")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["total_records"] == 3
    assert batch["accepted_records"] == 1
    assert batch["failed_records"] == 2
    assert batch["status"] == "COMPLETED_WITH_ERRORS"
    assert len(batch["error_report"]) == 2

    history = client.get(f"/api/v1/lab-results/patient/{patient}", headers=headers)
    assert history.json()["items"][0]["original_value"] == "42.10"
    details = client.get(f"/api/v1/lab-results/ingestion-batches/{batch['id']}", headers=headers)
    assert details.status_code == 200
    assert client.get("/api/v1/lab-results/ingestion-batches", headers=headers).json()["total"] == 1


def test_invalid_csv_is_retained_as_failed_batch(client: TestClient, db_session) -> None:
    headers = clinical_auth(client, db_session)
    response = client.post(
        "/api/v1/lab-results/ingest/csv",
        files={"file": ("invalid.csv", b"not,the,required,columns\n1,2,3,4\n", "text/csv")},
        headers=headers,
    )
    assert response.status_code == 201
    batch = response.json()
    assert batch["status"] == "FAILED"
    assert batch["failed_records"] == 1
    assert "Missing required columns" in batch["error_report"][0]["errors"][0]


def test_invalid_unit_is_rejected_for_manual_observation(client: TestClient, db_session) -> None:
    headers = clinical_auth(client, db_session)
    patient = patient_id(db_session)
    response = client.post(
        "/api/v1/lab-results",
        json={
            "patient_id": patient,
            "test_name": "UACR",
            "test_value": 50,
            "unit": "mg/L",
            "observed_at": "2025-01-20T10:15:00Z",
            "source": "synthetic-clinic",
        },
        headers=headers,
    )
    assert response.status_code == 422
