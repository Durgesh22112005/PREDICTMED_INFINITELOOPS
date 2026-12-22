from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.models import LabResult, Patient, UserRole
from app.models.intelligence import DatasetVersion, ModelEvaluation, ModelVersion
from app.services.ml_training import train_verified_dataset
from app.core.config import get_settings
from tests.conftest import TEST_PASSWORD, create_user


def auth(client: TestClient, db_session, role: UserRole) -> dict[str, str]:
    user = create_user(db_session, email=f"{role.value.casefold()}@intelligence.example", role=role)
    result = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert result.status_code == 200
    return {"Authorization": f"Bearer {result.json()['access_token']}"}


def make_patient(db_session, reference="SYNTHETIC-INTELLIGENCE") -> Patient:
    patient = Patient(patient_reference=reference, age=50, sex="unspecified")
    db_session.add(patient)
    db_session.commit()
    return patient


def add_lab(db_session, patient_id, value, observed_at, name="eGFR", unit="mL/min/1.73m2") -> LabResult:
    row = LabResult(patient_id=patient_id, test_name=name, test_value=value, unit=unit,
                    observed_at=datetime.fromisoformat(observed_at).replace(tzinfo=timezone.utc),
                    source="SYNTHETIC_TEST", original_test_name=name, original_value=str(value),
                    original_unit=unit, original_observed_at=observed_at)
    db_session.add(row)
    db_session.commit()
    return row


def test_trustguard_duplicate_validation_and_rbac(client, db_session):
    patient = make_patient(db_session)
    add_lab(db_session, patient.id, 40, "2025-01-01T00:00:00")
    add_lab(db_session, patient.id, 40, "2025-01-01T00:00:00")
    headers = auth(client, db_session, UserRole.DATA_ANALYST)
    response = client.post(f"/api/v1/trustguard/validate?patient_id={patient.id}", headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["records_checked"] == 2
    assert body["validation_status"] == "PASSED_WITH_WARNINGS", client.get("/api/v1/trustguard/issues", headers=headers).json()
    assert body["duplicate_summary"]["possible_duplicate_issues"] == 2
    runs = client.get("/api/v1/trustguard/runs", headers=headers)
    reports = client.get("/api/v1/trustguard/reports", headers=headers)
    assert runs.status_code == 200, runs.text
    assert reports.status_code == 200, reports.text
    assert any(run["id"] == body["id"] for run in runs.json())
    assert any(report["run_id"] == body["id"] for report in reports.json())
    issues = client.get("/api/v1/trustguard/issues", headers=headers)
    assert issues.status_code == 200
    assert all(issue["code"] == "POSSIBLE_DUPLICATE" for issue in issues.json())
    assert client.post("/api/v1/trustguard/validate", headers=auth(client, db_session, UserRole.CARE_MANAGER)).status_code == 403


def test_timeline_feature_slope_and_insufficient_history(client, db_session):
    patient = make_patient(db_session, "SYNTHETIC-SLOPE")
    add_lab(db_session, patient.id, 60, "2024-01-01T00:00:00")
    add_lab(db_session, patient.id, 55, "2024-07-01T00:00:00")
    add_lab(db_session, patient.id, 50, "2025-01-01T00:00:00")
    analyst_headers = auth(client, db_session, UserRole.DATA_ANALYST)
    assert client.get(f"/api/v1/intelligence/patients/{patient.id}/timeline", headers=analyst_headers).status_code == 403
    headers = auth(client, db_session, UserRole.CLINICAL_REVIEWER)
    timeline = client.get(f"/api/v1/intelligence/patients/{patient.id}/timeline", headers=headers)
    assert timeline.status_code == 200
    assert [float(row["value"]) for row in timeline.json()] == [60, 55, 50]
    features = client.post(f"/api/v1/intelligence/patients/{patient.id}/features", headers=headers)
    assert features.status_code == 200, features.text
    result = features.json()["features"]
    assert result["egfr_slope_per_year"]["status"] == "available"
    assert result["egfr_slope_per_year"]["value"] < 0
    assert result["egfr_measurement_count"]["value"] == 3
    assert result["egfr_slope_per_year"]["source_lab_ids"]


def test_synthetic_csv_demo_and_dataset_import_report(client, db_session, monkeypatch, tmp_path):
    for index in range(1, 6):
        make_patient(db_session, f"SYNTHETIC-DEMO-{index:03d}")
    headers = auth(client, db_session, UserRole.CLINICAL_REVIEWER)
    fixture = Path(__file__).parent / "fixtures" / "synthetic_demo_labs.csv"
    response = client.post("/api/v1/lab-results/ingest/csv", files={"file": (fixture.name, fixture.read_bytes(), "text/csv")}, headers=headers)
    assert response.status_code == 201, response.text
    assert response.json()["accepted_records"] == 18
    assert response.json()["failed_records"] == 2
    assert all("SYNTHETIC" in str(row["values"].get("source")) for row in response.json()["error_report"])

    admin_headers = auth(client, db_session, UserRole.DATA_ANALYST)
    from app.core.config import get_settings
    monkeypatch.setenv("DATA_DIRECTORY", str(tmp_path))
    get_settings.cache_clear()
    try:
        csv = b"patient_id,egfr,label,date\np1,50,0,2024-01-01\np2,40,1,2024-02-01\n"
        imported = client.post("/api/v1/ml/datasets/import", data={"name": "synthetic-interface-test", "version": "1", "feature_mapping": '{"egfr":"egfr"}', "target_label": "label", "label_definition": "synthetic test label", "horizon_days": "180", "label_verification_status": "unverified", "patient_group_column": "patient_id"}, files={"file": ("test.csv", csv, "text/csv")}, headers=admin_headers)
        assert imported.status_code == 201, imported.text
        from app.models.intelligence import ValidationRun
        scope = f"dataset:{imported.json()['id']}"
        assert ValidationRun.__table__.c.scope.type.length >= len(scope)
        assert db_session.query(ValidationRun).filter_by(scope=scope).one().records_checked == 2
        assert imported.json()["quality_report"]["ready_for_training"] is True
        assert imported.json()["status"] == "not_configured"
    finally:
        get_settings.cache_clear()


def test_training_prediction_and_explanation_do_not_claim_unavailable_outputs(client, db_session):
    patient = make_patient(db_session, "SYNTHETIC-NO-MODEL")
    reviewer = auth(client, db_session, UserRole.CLINICAL_REVIEWER)
    output = client.post("/api/v1/ml/predictions", json={"patient_id": str(patient.id)}, headers=reviewer)
    assert output.status_code == 201
    assert output.json()["status"] == "MODEL_NOT_TRAINED"
    assert output.json()["probability"] is None
    assert output.json()["explanation_status"] == "EXPLANATION_UNAVAILABLE"
    analysts = auth(client, db_session, UserRole.DATA_ANALYST)
    trained = client.post("/api/v1/ml/train", json={"algorithm": "random_forest"}, headers=analysts)
    assert trained.status_code == 200
    assert trained.json()["status"] == "DATASET_NOT_CONFIGURED"
    explanation = client.get(f"/api/v1/ml/predictions/{output.json()['id']}/explanation", headers=reviewer)
    assert explanation.status_code == 200
    assert explanation.json()["status"] == "EXPLANATION_UNAVAILABLE"


def test_dataset_metadata_creation_and_import_quality_report(client, db_session, monkeypatch, tmp_path):
    headers = auth(client, db_session, UserRole.DATA_ANALYST)
    manual = client.post("/api/v1/ml/datasets", headers=headers, json={"name": "metadata-only", "version": "1"})
    assert manual.status_code == 201, manual.text
    assert manual.json()["status"] == "not_configured"
    monkeypatch.setenv("DATA_DIRECTORY", str(tmp_path))
    get_settings.cache_clear()
    try:
        csv = b"patient_id,egfr,label,date\np1,50,0,2024-01-01\np2,40,1,2024-02-01\n"
        imported = client.post("/api/v1/ml/datasets/import", data={"name": "dataset-report-test", "version": "1", "feature_mapping": '{"egfr_latest":"egfr"}', "target_label": "label", "label_definition": "synthetic interface label", "horizon_days": "180", "label_verification_status": "unverified", "patient_group_column": "patient_id"}, files={"file": ("test.csv", csv, "text/csv")}, headers=headers)
        assert imported.status_code == 201, imported.text
        reports = client.get("/api/v1/trustguard/reports", headers=headers)
        assert reports.status_code == 200
        assert any(x["summary"].get("dataset_version_id") == imported.json()["id"] for x in reports.json())
    finally:
        get_settings.cache_clear()


def test_quarantine_correction_preserves_source_provenance(client, db_session):
    patient = make_patient(db_session, "SYNTHETIC-CORRECTION")
    bad = add_lab(db_session, patient.id, 25, "2025-01-01T00:00:00", name="UACR", unit="mg/L")
    headers = auth(client, db_session, UserRole.DATA_ANALYST)
    validated = client.post(f"/api/v1/trustguard/validate?patient_id={patient.id}", headers=headers)
    assert validated.status_code == 201
    quarantined = client.get("/api/v1/trustguard/quarantine", headers=headers).json()
    item = next(row for row in quarantined if row["lab_result_id"] == str(bad.id))
    corrected = client.post(f"/api/v1/trustguard/quarantine/{item['id']}/correct", headers=headers,
                            json={"test_name": "UACR", "test_value": "25", "unit": "mg/g", "observed_at": "2025-01-01T00:00:00Z"})
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["status"] == "released_after_revalidation"
    saved = db_session.get(LabResult, bad.id)
    db_session.refresh(saved)
    assert saved.original_unit == "mg/L"
    assert saved.unit == "mg/g"
    assert corrected.json()["correction_provenance"]["source_values_preserved"] is True


def test_trustguard_scoped_queries_cast_patient_ids_for_string_scopes():
    from sqlalchemy import String, cast, select
    from sqlalchemy.dialects import postgresql

    from app.models.patient_assignment import PatientAssignment
    from app.models.intelligence import ValidationRun

    assigned = select(cast(PatientAssignment.patient_id, String)).where(PatientAssignment.is_active.is_(True))
    query = select(ValidationRun).where(ValidationRun.scope.in_(assigned))
    sql = str(query.compile(dialect=postgresql.dialect()))
    assert "CAST(patient_assignments.patient_id AS VARCHAR)" in sql


def test_synthetic_generic_model_software_path_and_shap_fallback(client, db_session, monkeypatch, tmp_path):
    # The bundled generic A/B CSV is software-only, not CKD evidence or patient data.
    fixture = Path(__file__).resolve().parents[2] / "demo-data" / "ml-software-qa" / "software-only-ml-smoke.csv"
    csv_path = tmp_path / "datasets" / fixture.name
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(fixture.read_bytes())
    dataset = DatasetVersion(name="synthetic-software-only", version="1", config={
        "storage_path": str(csv_path), "feature_mapping": {"egfr_latest": "feature_latest", "egfr_slope_per_year": "feature_change"},
        "target_label": "synthetic_label", "patient_group_column": "synthetic_group", "time_column": "time_recorded",
    }, label_definition="Software QA class generated by documented rule; not a clinical outcome", horizon_days=1,
       label_verification_status="verified", status="configured")
    db_session.add(dataset)
    db_session.commit()
    monkeypatch.setenv("DATA_DIRECTORY", str(tmp_path))
    get_settings.cache_clear()
    try:
        trained = train_verified_dataset(db_session, dataset, "logistic_regression")
        assert trained["status"] == "TRAINED"
        assert trained["metrics"]["accuracy"] is not None
        model = db_session.get(ModelVersion, UUID(trained["model_version_id"]))
        evaluation = db_session.query(ModelEvaluation).filter_by(model_version_id=model.id).one()
        assert evaluation.metrics["confusion_matrix"]

        patient = make_patient(db_session, "SYNTHETIC-MODEL-INFERENCE")
        add_lab(db_session, patient.id, 35, "2025-01-01T00:00:00")
        add_lab(db_session, patient.id, 34, "2025-07-01T00:00:00")
        headers = auth(client, db_session, UserRole.CLINICAL_REVIEWER)
        before_approval = client.post("/api/v1/ml/predictions", json={"patient_id": str(patient.id)}, headers=headers)
        assert before_approval.json()["status"] == "MODEL_NOT_TRAINED"
        approval = client.post("/api/v1/ml/model-approval", headers=headers, json={"model_version_id": str(model.id), "note": "Software QA model reviewed for isolated synthetic testing"})
        assert approval.status_code == 200, approval.text
        newer = ModelVersion(dataset_version_id=dataset.id, algorithm="logistic_regression", version="newer-unapproved", status="trained", artifact_path=model.artifact_path, metadata_json=dict(model.metadata_json))
        db_session.add(newer)
        db_session.commit()
        predicted = client.post("/api/v1/ml/predictions", json={"patient_id": str(patient.id)}, headers=headers)
        assert predicted.status_code == 201, predicted.text
        assert predicted.json()["status"] == "PREDICTION_AVAILABLE"
        assert predicted.json()["model_version"] == str(model.id)
        assert predicted.json()["class_probabilities"]
        explanation = client.get(f"/api/v1/ml/predictions/{predicted.json()['id']}/explanation", headers=headers)
        assert explanation.status_code == 200
        assert explanation.json()["status"] in {"AVAILABLE", "EXPLANATION_UNAVAILABLE"}
        if explanation.json()["status"] == "AVAILABLE":
            assert explanation.json()["values"]["method"] == "SHAP"
    finally:
        get_settings.cache_clear()
