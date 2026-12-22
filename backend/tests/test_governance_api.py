"""Phase 4 governance APIs exercised against isolated SQLite fixtures."""

from datetime import datetime, timezone
from uuid import UUID
import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.models import AuditLog, LabResult, Patient, User, UserRole
from app.models.intelligence import DatasetVersion, PatientFeature
from app.models.governance import CareGapAction, DriftEvent, Intervention, ReviewAction
from tests.conftest import TEST_PASSWORD, create_user


def auth(client: TestClient, db_session, role: UserRole, suffix: str) -> dict[str, str]:
    user = create_user(db_session, email=f"phase4-{suffix}@example.com", role=role)
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def patient(db_session, ref: str = "SYN-PHASE4") -> Patient:
    row = Patient(patient_reference=ref, age=62, sex="unspecified", ckd_stage="G3a")
    db_session.add(row)
    db_session.commit()
    return row


def test_review_case_requires_human_reviewer_and_preserves_decision_history(client, db_session):
    person = patient(db_session)
    care = auth(client, db_session, UserRole.CARE_MANAGER, "care-review")
    clinical = auth(client, db_session, UserRole.CLINICAL_REVIEWER, "clinical-review")
    case_response = client.post("/api/v1/review-cases", headers=care,
                                json={"patient_id": str(person.id), "title": "Review synthetic record"})
    assert case_response.status_code == 201, case_response.text
    case_id = case_response.json()["id"]
    denied = client.patch(f"/api/v1/review-cases/{case_id}/status", headers=care,
                          json={"status": "APPROVED", "note": "not an authorized reviewer"})
    assert denied.status_code == 403
    assignee = create_user(db_session, email="phase4-assignee@example.com", role=UserRole.CLINICAL_REVIEWER)
    assigned = client.post(f"/api/v1/review-cases/{case_id}/assign", headers=clinical,
                           json={"reviewer_id": str(assignee.id), "note": "Assign synthetic test"})
    assert assigned.status_code == 200, assigned.text
    assigned_id = assigned.json()["assigned_reviewer_id"]
    reviewer_headers = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'email': assignee.email, 'password': TEST_PASSWORD}).json()['access_token']}"}
    in_review = client.patch(f"/api/v1/review-cases/{case_id}/status", headers=reviewer_headers,
                             json={"status": "IN_REVIEW", "note": "Evidence reviewed by assigned human reviewer"})
    assert in_review.status_code == 200, in_review.text
    approved = client.patch(f"/api/v1/review-cases/{case_id}/status", headers=reviewer_headers,
                            json={"status": "APPROVED", "note": "Human review decision recorded"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["summary"]["human_review_required"] is True
    history = client.get(f"/api/v1/review-cases/{case_id}/history", headers=reviewer_headers)
    assert history.status_code == 200
    assert [item["to_status"] for item in history.json() if item["to_status"]] == ["IN_REVIEW", "APPROVED"]
    assert all(item["actor_id"] == assigned_id for item in history.json() if item["action"] in {"STATUS_CHANGED", "DECISION"})
    assert db_session.scalar(select(ReviewAction).where(ReviewAction.review_case_id == UUID(case_id), ReviewAction.action == "DECISION")) is not None
    assert client.get(f"/api/v1/review-cases/{case_id}/evidence", headers=reviewer_headers).status_code == 200


def test_care_gap_requires_patient_evidence_and_intervention_human_approval(client, db_session):
    person = patient(db_session, "SYN-PHASE4-GAP")
    lab = LabResult(patient_id=person.id, test_name="eGFR", test_value=48, unit="mL/min/1.73m2",
                    observed_at=datetime(2025, 1, 1, tzinfo=timezone.utc), source="SYNTHETIC_PHASE4",
                    original_test_name="eGFR", original_value="48", original_unit="mL/min/1.73m2",
                    original_observed_at="2025-01-01T00:00:00Z")
    db_session.add(lab)
    db_session.commit()
    care = auth(client, db_session, UserRole.CARE_MANAGER, "care-gap")
    clinical = auth(client, db_session, UserRole.CLINICAL_REVIEWER, "clinical-gap")
    invalid = client.post("/api/v1/care-gaps", headers=care,
                          json={"patient_id": str(person.id), "category": "FOLLOW_UP", "description": "Follow up",
                                "evidence_type": "lab_result", "evidence_ref": "00000000-0000-0000-0000-000000000001",
                                "recommended_actions": ["Request a follow-up review"]})
    assert invalid.status_code == 422
    created = client.post("/api/v1/care-gaps", headers=care,
                          json={"patient_id": str(person.id), "category": "FOLLOW_UP", "description": "Follow up synthetic record",
                                "evidence_type": "lab_result", "evidence_ref": str(lab.id),
                                "recommended_actions": ["Request a follow-up review"]})
    assert created.status_code == 201, created.text
    gap_id = created.json()["id"]
    assigned = client.patch(f"/api/v1/care-gaps/{gap_id}", headers=clinical,
                            json={"assigned_to": str(auth_user_id(db_session, "phase4-care-gap@example.com")), "status": "ASSIGNED",
                                  "note": "Assigned to a care manager"})
    assert assigned.status_code == 200, assigned.text
    assert client.post(f"/api/v1/care-gaps/{gap_id}/approval", headers=clinical, json={"decision": "APPROVED", "note": "Reviewer approved suggestion"}).status_code == 200
    proposal = client.post(f"/api/v1/care-gaps/{gap_id}/interventions", headers=care,
                           json={"description": "Schedule a follow-up contact"})
    assert proposal.status_code == 201, proposal.text
    intervention_id = proposal.json()["id"]
    before_approval = client.post(f"/api/v1/care-gaps/{gap_id}/interventions/{intervention_id}/complete", headers=care,
                                  json={"note": "Completed without approval"})
    assert before_approval.status_code == 409
    approval = client.post(f"/api/v1/care-gaps/{gap_id}/interventions/{intervention_id}/decision", headers=clinical,
                           json={"decision": "APPROVED", "note": "Human-approved follow-up"})
    assert approval.status_code == 200 and approval.json()["approved_by"] is not None
    completed = client.post(f"/api/v1/care-gaps/{gap_id}/interventions/{intervention_id}/complete", headers=care,
                            json={"note": "Synthetic follow-up completed"})
    assert completed.status_code == 200 and completed.json()["status"] == "COMPLETED"
    history = client.get(f"/api/v1/care-gaps/{gap_id}/history", headers=care)
    assert history.status_code == 200
    assert {row["action"] for row in history.json()} >= {"CREATED", "UPDATED", "INTERVENTION_PROPOSED", "INTERVENTION_REVIEWED", "INTERVENTION_COMPLETED"}
    assert client.get(f"/api/v1/care-gaps/{gap_id}", headers=care).status_code == 200
    assert client.get("/api/v1/care-gaps?status_filter=ASSIGNED", headers=clinical).status_code == 200
    assert len(client.get(f"/api/v1/care-gaps/{gap_id}/interventions", headers=care).json()) == 1
    assert db_session.scalar(select(Intervention).where(Intervention.id == UUID(intervention_id))).status == "COMPLETED"
    assert db_session.scalar(select(CareGapAction).where(CareGapAction.care_gap_id == UUID(gap_id))) is not None


def auth_user_id(db_session, email: str):
    from app.models.user import User
    user = db_session.scalar(select(User).where(User.email == email))
    return user.id


def test_monitoring_summarizes_only_persisted_data_and_records_documented_drift(client, db_session, monkeypatch, tmp_path):
    analytics = auth(client, db_session, UserRole.DATA_ANALYST, "analytics")
    empty_data = client.get("/api/v1/monitoring/data", headers=analytics)
    empty_models = client.get("/api/v1/monitoring/models", headers=analytics)
    assert empty_data.status_code == 200 and empty_data.json()["patients"]["total"] == 0
    assert empty_models.status_code == 200
    assert empty_models.json()["calibration_monitoring"]["status"] == "UNAVAILABLE"
    assert empty_models.json()["degradation_claim"].startswith("No model degradation")

    dataset_dir = tmp_path / "datasets"
    dataset_dir.mkdir()
    csv_path = dataset_dir / "synthetic-reference.csv"
    pd.DataFrame({"egfr_latest": [10, 11, 12, 13, 14]}).to_csv(csv_path, index=False)
    monkeypatch.setenv("DATA_DIRECTORY", str(tmp_path))
    get_settings.cache_clear()
    dataset = DatasetVersion(name="synthetic-reference", version="1",
                             config={"storage_path": str(csv_path), "feature_mapping": {"egfr_latest": "egfr_latest"}},
                             label_verification_status="unverified", status="not_configured")
    db_session.add(dataset)
    for index, value in enumerate([100, 101, 102, 103, 104]):
        person = patient(db_session, f"SYN-PHASE4-DRIFT-{index}")
        db_session.add(PatientFeature(patient_id=person.id, feature_name="egfr_latest", value=value,
                                      status="available", definition_version="1", source_lab_ids=[]))
    db_session.commit()
    try:
        response = client.post("/api/v1/monitoring/drift-check", headers=analytics,
                               json={"dataset_version_id": str(dataset.id), "feature_name": "egfr_latest", "alpha": 0.05})
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "DISTRIBUTION_SHIFT_DETECTED"
        assert response.json()["model_degradation"] == "NOT_ASSESSED"
        assert db_session.scalar(select(DriftEvent).where(DriftEvent.id == UUID(response.json()["id"]))) is not None
        listed = client.get("/api/v1/monitoring/drift-events", headers=analytics)
        assert listed.status_code == 200 and len(listed.json()) == 1
        request = {"dataset_version_id": str(dataset.id), "feature_name": "egfr_latest", "alpha": 0.05}
        assert client.post("/api/v1/monitoring/drift-check", headers=analytics, json=request).json()['id'] == response.json()['id']
        pd.DataFrame({"egfr_latest": [100, 101, 102, 103, 104]}).to_csv(csv_path, index=False)
        changed = client.post("/api/v1/monitoring/drift-check", headers=analytics, json=request)
        assert changed.status_code == 201 and changed.json()['id'] != response.json()['id']
        assert changed.json()['status'] == 'NO_DISTRIBUTION_SHIFT_DETECTED'
        pd.DataFrame({"egfr_latest": [10, 11, 12, 13, float('inf')]}).to_csv(csv_path, index=False)
        insufficient = client.post("/api/v1/monitoring/drift-check", headers=analytics, json=request)
        assert insufficient.status_code == 409 and insufficient.json()['detail']['reference_count'] == 4
    finally:
        get_settings.cache_clear()


def test_correlation_id_is_recorded_without_authentication_secrets(client, db_session):
    response = client.post("/api/v1/auth/register", headers={"X-Correlation-ID": "phase4-registration-check"},
                           json={"full_name": "Synthetic Phase Four", "email": "phase4-correlation@example.com",
                                 "password": TEST_PASSWORD})
    assert response.status_code == 201, response.text
    assert response.headers["X-Correlation-ID"] == "phase4-registration-check"
    audit = db_session.scalar(select(AuditLog).where(AuditLog.action == "user.registered"))
    assert audit is not None and audit.correlation_id == "phase4-registration-check"
    assert "password" not in audit.metadata_json and "token" not in audit.metadata_json


def test_full_synthetic_patient_to_review_and_care_workflow(client, db_session):
    registration = client.post("/api/v1/auth/register", json={
        "full_name": "Synthetic Workflow Care Manager", "email": "phase4-e2e-care@example.com",
        "password": TEST_PASSWORD,
    })
    assert registration.status_code == 201, registration.text
    login = client.post("/api/v1/auth/login", json={"email": "phase4-e2e-care@example.com", "password": TEST_PASSWORD})
    assert login.status_code == 200
    care = {"Authorization": f"Bearer {login.json()['access_token']}"}
    reviewer = auth(client, db_session, UserRole.CLINICAL_REVIEWER, "e2e-reviewer")
    analyst = auth(client, db_session, UserRole.DATA_ANALYST, "e2e-analyst")
    admin = auth(client, db_session, UserRole.ADMIN, "e2e-admin")

    created_patient = client.post("/api/v1/patients", headers=care,
                                  json={"patient_reference": "SYN-PHASE4-E2E", "age": 58,
                                        "sex": "unspecified"})
    assert created_patient.status_code == 201, created_patient.text
    person = created_patient.json()
    reviewer_user = db_session.scalar(select(User).where(User.email == "phase4-e2e-reviewer@example.com"))
    analyst_user = db_session.scalar(select(User).where(User.email == "phase4-e2e-analyst@example.com"))
    assigned_reviewer = client.post(f"/api/v1/patients/{person['id']}/assignments", headers=admin,
                                    json={"user_id": str(reviewer_user.id)})
    assert assigned_reviewer.status_code == 201, assigned_reviewer.text
    assigned_analyst = client.post(f"/api/v1/patients/{person['id']}/assignments", headers=admin,
                                   json={"user_id": str(analyst_user.id)})
    assert assigned_analyst.status_code == 201, assigned_analyst.text
    csv_bytes = ("patient_reference,test_name,test_value,unit,observed_at,source\n"
                 "SYN-PHASE4-E2E,eGFR,52,mL/min/1.73m2,2025-01-01T00:00:00Z,SYNTHETIC_PHASE4_E2E\n").encode()
    ingestion = client.post("/api/v1/lab-results/ingest/csv", headers=reviewer,
                            files={"file": ("synthetic-e2e.csv", csv_bytes, "text/csv")})
    assert ingestion.status_code == 201 and ingestion.json()["accepted_records"] == 1
    assert ingestion.json()["failed_records"] == 0

    validation = client.post(f"/api/v1/trustguard/validate?patient_id={person['id']}", headers=analyst)
    assert validation.status_code == 201 and validation.json()["records_checked"] == 1
    timeline = client.get(f"/api/v1/intelligence/patients/{person['id']}/timeline", headers=reviewer)
    assert timeline.status_code == 200 and len(timeline.json()) == 1
    features = client.post(f"/api/v1/intelligence/patients/{person['id']}/features", headers=reviewer)
    assert features.status_code == 200 and features.json()["features"]["egfr_latest"]["value"] == 52

    training = client.post("/api/v1/ml/train", headers=analyst, json={"algorithm": "logistic_regression"})
    assert training.status_code == 200 and training.json()["status"] == "DATASET_NOT_CONFIGURED"
    prediction = client.post("/api/v1/ml/predictions", headers=reviewer, json={"patient_id": person["id"]})
    assert prediction.status_code == 201 and prediction.json()["status"] == "MODEL_NOT_TRAINED"
    assert prediction.json()["probability"] is None
    explanation = client.get(f"/api/v1/ml/predictions/{prediction.json()['id']}/explanation", headers=reviewer)
    assert explanation.status_code == 200 and explanation.json()["status"] == "EXPLANATION_UNAVAILABLE"

    orchestration = client.post("/api/v1/orchestrations", headers=reviewer,
                                json={"patient_id": person["id"], "idempotency_key": "phase4-e2e-synthetic"})
    assert orchestration.status_code == 201, orchestration.text
    assert orchestration.json()["summary"]["human_review_required"] is True
    assert len(orchestration.json()["summary"]["agent_execution_ids"]) == 6
    case = client.post("/api/v1/review-cases", headers=care,
                       json={"patient_id": person["id"], "orchestration_run_id": orchestration.json()["id"],
                             "prediction_id": prediction.json()["id"], "title": "Synthetic end-to-end review"})
    assert case.status_code == 201, case.text
    case_id = case.json()["id"]
    queue = client.get("/api/v1/review-cases?status_filter=PENDING", headers=reviewer)
    assert queue.status_code == 200 and any(item["id"] == case_id for item in queue.json())
    assert client.get(f"/api/v1/review-cases/{case_id}", headers=care).status_code == 200
    note = client.post(f"/api/v1/review-cases/{case_id}/notes", headers=care,
                       json={"note": "Synthetic context from the case creator"})
    assert note.status_code == 201 and note.json()["action"] == "NOTE"
    assigned = client.post(f"/api/v1/review-cases/{case_id}/assign", headers=reviewer,
                           json={"reviewer_id": str(auth_user_id(db_session, "phase4-e2e-reviewer@example.com")),
                                 "note": "Synthetic workflow reviewer assignment"})
    assert assigned.status_code == 200
    status_change = client.patch(f"/api/v1/review-cases/{case_id}/status", headers=reviewer,
                                 json={"status": "IN_REVIEW", "note": "Reviewing linked synthetic evidence"})
    assert status_change.status_code == 200
    evidence = client.get(f"/api/v1/review-cases/{case_id}/evidence", headers=reviewer)
    assert evidence.status_code == 200
    assert len(evidence.json()["timeline"]) == 1
    assert evidence.json()["orchestration"]["decision"]["requires_human_review"] is True
    approved = client.patch(f"/api/v1/review-cases/{case_id}/status", headers=reviewer,
                            json={"status": "APPROVED", "note": "Human review complete; not a diagnosis"})
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"

    gap = client.post("/api/v1/care-gaps", headers=care,
                      json={"patient_id": person["id"], "review_case_id": case_id,
                            "category": "FOLLOW_UP", "description": "Synthetic follow-up workflow",
                            "evidence_type": "review_case", "evidence_ref": case_id,
                            "recommended_actions": ["Schedule an authorized follow-up contact"]})
    assert gap.status_code == 201, gap.text
    gap_id = gap.json()["id"]
    gap_review = client.post(f"/api/v1/care-gaps/{gap_id}/approval", headers=reviewer,
                             json={"decision": "APPROVED", "note": "Human-reviewed care-gap suggestion"})
    assert gap_review.status_code == 200 and gap_review.json()["approval_status"] == "APPROVED"
    proposal = client.post(f"/api/v1/care-gaps/{gap_id}/interventions", headers=care,
                           json={"description": "Schedule a follow-up contact"})
    assert proposal.status_code == 201
    intervention_id = proposal.json()["id"]
    decision = client.post(f"/api/v1/care-gaps/{gap_id}/interventions/{intervention_id}/decision", headers=reviewer,
                           json={"decision": "APPROVED", "note": "Human-approved synthetic follow-up"})
    assert decision.status_code == 200 and decision.json()["approved_by"] is not None
    completion = client.post(f"/api/v1/care-gaps/{gap_id}/interventions/{intervention_id}/complete", headers=care,
                             json={"note": "Synthetic follow-up recorded"})
    assert completion.status_code == 200 and completion.json()["status"] == "COMPLETED"
    progress = client.patch(f"/api/v1/care-gaps/{gap_id}", headers=care,
                            json={"status": "IN_PROGRESS", "note": "Follow-up workflow started"})
    assert progress.status_code == 200 and progress.json()["status"] == "IN_PROGRESS"
    gap_complete = client.patch(f"/api/v1/care-gaps/{gap_id}", headers=care,
                                json={"status": "COMPLETED", "note": "Authorized follow-up complete"})
    assert gap_complete.status_code == 200 and gap_complete.json()["status"] == "COMPLETED"

    data_status = client.get("/api/v1/monitoring/data", headers=reviewer)
    model_status = client.get("/api/v1/monitoring/models", headers=analyst)
    audit = client.get("/api/v1/monitoring/audit-logs?limit=500", headers=admin)
    assert data_status.status_code == 200 and data_status.json()["patients"]["total"] == 1
    assert model_status.status_code == 200 and model_status.json()["prediction_distribution"]["total_in_recent_window"] == 1
    assert audit.status_code == 200
    actions = {entry["action"] for entry in audit.json()}
    assert {"auth.login", "patient.created", "lab.csv_ingested", "trustguard.validation_run",
            "intelligence.features_generated", "ml.training_unavailable", "ml.prediction_requested",
            "agent.execution", "orchestration.run", "review.decision", "care_gap.created",
            "care_gap.intervention_reviewed", "care_gap.intervention_completed"}.issubset(actions)


def test_suggested_gaps_have_resolvable_evidence_and_deduplicate_open_work(client, db_session):
    person = patient(db_session, "SYN-PHASE4-SUGGESTIONS")
    care = auth(client, db_session, UserRole.CARE_MANAGER, "suggestion-care")
    pending_case = client.post("/api/v1/review-cases", headers=care,
                               json={"patient_id": str(person.id), "title": "Synthetic open review"})
    assert pending_case.status_code == 201
    suggestions = client.post(f"/api/v1/care-gaps/suggest?patient_id={person.id}", headers=care)
    assert suggestions.status_code == 200, suggestions.text
    result = suggestions.json()
    assert {row["category"] for row in result} == {"MISSING_LAB_DATA", "INCOMPLETE_REVIEW"}
    assert all(row["evidence_ref"] == pending_case.json()["id"]
               for row in result if row["evidence_type"] == "review_case")
    assert any(row["evidence_type"] == "validation_run" for row in result)
    repeated = client.post(f"/api/v1/care-gaps/suggest?patient_id={person.id}", headers=care)
    assert repeated.status_code == 200 and repeated.json() == []
    queue = client.get(f"/api/v1/care-gaps?patient_id={person.id}", headers=care)
    assert queue.status_code == 200 and len(queue.json()) == 2

