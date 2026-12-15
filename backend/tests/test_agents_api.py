from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import LabResult, Patient, UserRole
from app.models.agent_orchestration import AgentDefinition, AgentExecution, OrchestrationRun
from tests.conftest import TEST_PASSWORD, create_user


def auth(client: TestClient, db_session) -> dict[str, str]:
    user = create_user(db_session, email="reviewer-agents@example.com", role=UserRole.CLINICAL_REVIEWER)
    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def case_patient(db_session, ref="SYNTHETIC-AGENT-CASE") -> Patient:
    patient = Patient(patient_reference=ref, age=52, sex="unspecified")
    db_session.add(patient)
    db_session.commit()
    for value, date in ((60, "2024-01-01"), (56, "2024-07-01"), (51, "2025-01-01")):
        db_session.add(LabResult(patient_id=patient.id, test_name="eGFR", test_value=value,
                                 unit="mL/min/1.73m2", observed_at=datetime.fromisoformat(date).replace(tzinfo=timezone.utc),
                                 source="SYNTHETIC_PHASE3_TEST", original_test_name="eGFR",
                                 original_value=str(value), original_unit="mL/min/1.73m2", original_observed_at=date))
    db_session.commit()
    return patient


def test_each_specialist_agent_has_structured_history_and_evidence(client: TestClient, db_session):
    patient = case_patient(db_session)
    headers = auth(client, db_session)
    definitions = client.get("/api/v1/agents", headers=headers)
    assert definitions.status_code == 200
    assert {x["code"] for x in definitions.json()} == {"data_quality", "trend_shift", "feature_selection", "model_evaluation", "explanation", "review_prioritization"}
    data_quality_execution_id = None
    for code in ("data_quality", "trend_shift", "feature_selection", "model_evaluation", "explanation", "review_prioritization"):
        response = client.post(f"/api/v1/agents/{code}/execute", headers=headers,
                               json={"patient_id": str(patient.id), "idempotency_key": f"single:{code}"})
        assert response.status_code == 201, response.text
        execution = response.json()
        if code == "data_quality":
            data_quality_execution_id = execution["id"]
        assert execution["status"] not in {"RUNNING", "FAILED"}
        assert execution["completed_at"] is not None
        assert execution["output_data"]["status"] == execution["status"]
        evidence = client.get(f"/api/v1/agent-executions/{execution['id']}/evidence", headers=headers)
        assert evidence.status_code == 200
        if code == "trend_shift":
            assert any(x["evidence_type"] == "lab_result" for x in evidence.json())
    history = client.get(f"/api/v1/agents/trend_shift/history?patient_id={patient.id}", headers=headers)
    assert history.status_code == 200 and len(history.json()) == 1
    repeated = client.post("/api/v1/agents/data_quality/execute", headers=headers,
                           json={"patient_id": str(patient.id), "idempotency_key": "single:data_quality"})
    assert repeated.status_code == 201
    assert repeated.json()["id"] == data_quality_execution_id


def test_failed_agent_execution_is_recorded_without_claiming_success(client: TestClient, db_session):
    patient = case_patient(db_session, "SYNTHETIC-AGENT-FAILURE")
    headers = auth(client, db_session)
    response = client.post("/api/v1/agents/data_quality/execute", headers=headers,
                           json={"patient_id": str(patient.id), "validation_run_id": str(uuid4())})
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "FAILED"
    assert response.json()["output_data"] == {}
    assert response.json()["error_details"]["error_type"] == "ValueError"


def test_orchestration_order_skips_prediction_and_deduplicates(client: TestClient, db_session):
    patient = case_patient(db_session, "SYNTHETIC-ORCHESTRATION")
    headers = auth(client, db_session)
    request = {"patient_id": str(patient.id), "idempotency_key": "synthetic-orchestration-key"}
    first = client.post("/api/v1/orchestrations", headers=headers, json=request)
    assert first.status_code == 201, first.text
    result = first.json()
    assert result["status"] == "COMPLETED"
    codes = [step["code"] for step in result["steps"]]
    assert codes == ["trustguard", "feature_engineering", "data_quality", "trend_shift", "feature_selection", "model_evaluation", "prediction", "explanation", "review_prioritization"]
    prediction_step = next(step for step in result["steps"] if step["code"] == "prediction")
    assert prediction_step["status"] == "SKIPPED"
    assert "No trained model" in prediction_step["reason"]
    assert result["summary"]["human_review_required"] is True
    second = client.post("/api/v1/orchestrations", headers=headers, json=request)
    assert second.status_code == 201
    assert second.json()["id"] == result["id"]
    assert len(list(db_session.scalars(select(OrchestrationRun)))) == 1
    executions = list(db_session.scalars(select(AgentExecution).where(AgentExecution.orchestration_run_id == UUID(result["id"]))))
    assert len(executions) == 6
    detail = client.get(f"/api/v1/orchestrations/{result['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["decision"]["requires_human_review"] is True
    history = client.get(f"/api/v1/orchestrations?patient_id={patient.id}", headers=headers)
    assert len(history.json()) == 1
    evidence = client.get(f"/api/v1/orchestrations/{result['id']}/evidence", headers=headers)
    assert evidence.status_code == 200
    assert any(item["evidence_type"] == "lab_result" for item in evidence.json())


def test_orchestration_requires_authenticated_patient_role(client: TestClient, db_session):
    patient = case_patient(db_session, "SYNTHETIC-AGENT-RBAC")
    user = create_user(db_session, email="analyst-agents@example.com", role=UserRole.DATA_ANALYST)
    token = client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD}).json()["access_token"]
    response = client.post("/api/v1/orchestrations", headers={"Authorization": f"Bearer {token}"}, json={"patient_id": str(patient.id)})
    assert response.status_code == 403


def test_retryable_agent_execution_can_be_retried(client: TestClient, db_session):
    patient = case_patient(db_session, "SYNTHETIC-AGENT-RETRY")
    user = create_user(db_session, email="retry-reviewer@example.com", role=UserRole.CLINICAL_REVIEWER)
    headers = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'email': user.email, 'password': TEST_PASSWORD}).json()['access_token']}"}
    client.get("/api/v1/agents", headers=headers)
    definition = db_session.scalar(select(AgentDefinition).where(AgentDefinition.code == "data_quality"))
    failed = AgentExecution(agent_id=definition.id, patient_id=patient.id, requested_by=user.id, status="FAILED",
                            input_data={"patient_id": str(patient.id)}, output_data={}, error_details={"error_type": "TimeoutError"}, retryable=True)
    db_session.add(failed)
    db_session.commit()
    response = client.post(f"/api/v1/agent-executions/{failed.id}/retry", headers=headers)
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "COMPLETED"
    assert response.json()["input_data"]["retry_of_execution"] == str(failed.id)
