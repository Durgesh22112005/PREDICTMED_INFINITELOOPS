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
    assert response.json()["output_data"]["human_review_required"] is True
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
    assert response.json()["attempt_count"] == 2
    repeated = client.post(f"/api/v1/agent-executions/{failed.id}/retry", headers=headers)
    assert repeated.json()["id"] == response.json()["id"]


def test_idempotency_is_scoped_to_patient_agent_and_caller(client, db_session):
    first = case_patient(db_session, 'SYN-IDEM-FIRST')
    second = case_patient(db_session, 'SYN-IDEM-SECOND')
    headers = auth(client, db_session)
    ids = []
    for patient, code in [(first, 'data_quality'), (second, 'data_quality'), (first, 'trend_shift')]:
        response = client.post(f'/api/v1/agents/{code}/execute', headers=headers, json={'patient_id': str(patient.id), 'idempotency_key': 'same-client-key'})
        assert response.status_code == 201, response.text
        ids.append(response.json()['id'])
        assert response.json()['patient_id'] == str(patient.id)
    assert len(set(ids)) == 3
    another = create_user(db_session, email='second-idem-reviewer@example.com', role=UserRole.CLINICAL_REVIEWER)
    token = client.post('/api/v1/auth/login', json={'email': another.email, 'password': TEST_PASSWORD}).json()['access_token']
    other_headers = {'Authorization': f'Bearer {token}'}
    other = client.post('/api/v1/agents/data_quality/execute', headers=other_headers, json={'patient_id': str(first.id), 'idempotency_key': 'same-client-key'})
    assert other.status_code == 201 and other.json()['id'] not in ids
    original = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(first.id), 'idempotency_key': 'shared-workflow-key'})
    different_patient = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(second.id), 'idempotency_key': 'shared-workflow-key'})
    different_caller = client.post('/api/v1/orchestrations', headers=other_headers, json={'patient_id': str(first.id), 'idempotency_key': 'shared-workflow-key'})
    assert len({original.json()['id'], different_patient.json()['id'], different_caller.json()['id']}) == 3


def test_reference_validation_pagination_and_unassigned_access(client, db_session):
    patient = case_patient(db_session, 'SYN-REF-FIRST')
    other = case_patient(db_session, 'SYN-REF-OTHER')
    headers = auth(client, db_session)
    validation = client.post(f'/api/v1/trustguard/validate?patient_id={other.id}', headers=headers).json()
    bad = client.post('/api/v1/agents/data_quality/execute', headers=headers, json={'patient_id': str(patient.id), 'validation_run_id': validation['id']})
    assert bad.status_code == 201 and bad.json()['status'] == 'FAILED'
    assert bad.json()['output_data']['human_review_required'] is True
    assert client.get(f"/api/v1/agent-executions/{bad.json()['id']}/evidence", headers=headers).json() == []
    for index in range(3):
        response = client.post('/api/v1/agents/trend_shift/execute', headers=headers, json={'patient_id': str(patient.id), 'idempotency_key': f'page-{index}'})
        assert response.status_code == 201
    page1 = client.get('/api/v1/agents/trend_shift/history?limit=2&offset=0', headers=headers).json()
    page2 = client.get('/api/v1/agents/trend_shift/history?limit=2&offset=2', headers=headers).json()
    assert len(page1) == 2 and len(page2) == 1
    assert not {row['id'] for row in page1} & {row['id'] for row in page2}
    assert client.get('/api/v1/agents/trend_shift/history?offset=-1', headers=headers).status_code == 422
    assert client.get(f'/api/v1/agent-executions/{uuid4()}', headers=headers).status_code == 404
    assert client.get(f'/api/v1/orchestrations/{uuid4()}', headers=headers).status_code == 404
    assert client.get('/api/v1/agents/missing-agent', headers=headers).status_code == 404
    assert client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(uuid4())}).status_code == 404
    hidden = case_patient(db_session, 'SYN-NOT-ASSIGNED')
    assert client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(hidden.id)}).status_code == 404
    assert client.get('/api/v1/agents').status_code == 401


def test_partial_orchestration_retains_independent_outputs_and_execution_references(client, db_session, monkeypatch):
    from app.services import agents
    patient = case_patient(db_session, 'SYN-PARTIAL-AGENT')
    headers = auth(client, db_session)
    def fail(context):
        raise TimeoutError('Synthetic dependency interruption')
    monkeypatch.setattr(agents.AGENTS['data_quality'], 'execute', fail)
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id), 'idempotency_key': 'qa-partial'})
    assert response.status_code == 201, response.text
    run = response.json()
    assert run['status'] == 'PARTIAL'
    assert run['human_review_required'] is True
    steps = {step['code']: step for step in run['steps']}
    assert steps['data_quality']['status'] == 'FAILED'
    assert steps['trend_shift']['status'] == 'COMPLETED'
    priority_id = steps['review_prioritization']['agent_execution_id']
    priority = client.get(f'/api/v1/agent-executions/{priority_id}', headers=headers).json()
    assert any('data_quality: FAILED' in item for item in priority['output_data']['recommendations'])
    assert any(item.startswith('agent_execution:') for item in priority['output_data']['evidence_refs'])


def test_failed_preparation_does_not_stop_remaining_agents(client, db_session, monkeypatch):
    from app.services import agents
    patient = case_patient(db_session, 'SYN-PARTIAL-PREP')
    headers = auth(client, db_session)
    def fail(*args, **kwargs):
        raise TimeoutError('Synthetic TrustGuard unavailability')
    monkeypatch.setattr(agents, 'run_validation', fail)
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id)})
    assert response.status_code == 201, response.text
    run = response.json()
    assert run['status'] == 'PARTIAL'
    assert run['summary']['human_review_required'] is True
    assert len(run['summary']['agent_execution_ids']) == 6
    assert next(step for step in run['steps'] if step['code'] == 'trustguard')['status'] == 'FAILED'


def test_individual_agents_only_prepare_required_dependencies(client, db_session, monkeypatch):
    from app.services import agents
    patient = case_patient(db_session, 'SYN-INDEPENDENT-AGENT')
    headers = auth(client, db_session)
    def fail(*args, **kwargs):
        raise TimeoutError('Unrelated dependency must not be called')
    monkeypatch.setattr(agents, 'derive_patient_features', fail)
    for code in ['data_quality', 'trend_shift', 'model_evaluation', 'explanation']:
        response = client.post(f'/api/v1/agents/{code}/execute', headers=headers, json={'patient_id': str(patient.id)})
        assert response.status_code == 201
        assert response.json()['status'] != 'FAILED', response.text
        assert response.json()['output_data']['human_review_required'] is True


def test_quarantine_excluded_from_trend_and_missing_metric_fails_configured_gate(client, db_session):
    from app.models.intelligence import QuarantinedRecord, ModelVersion, ModelEvaluation
    from app.services.agents import TrendShiftAgent, ModelEvaluationAgent, AgentContext
    patient = case_patient(db_session, 'SYN-TREND-ELIGIBILITY')
    latest = db_session.scalar(select(LabResult).where(LabResult.patient_id == patient.id).order_by(LabResult.observed_at.desc()))
    db_session.add(QuarantinedRecord(lab_result_id=latest.id, reason='Synthetic unresolved issue'))
    db_session.commit()
    trend = TrendShiftAgent().execute(AgentContext(db_session, patient))
    assert f'lab_result:{latest.id}' not in trend.evidence_refs
    assert trend.findings[0]['observation_count'] == 2
    model = ModelVersion(algorithm='logistic_regression', version='qa', status='trained', metadata_json={'evaluation_gates': {'accuracy': .8}})
    db_session.add(model); db_session.flush()
    evaluation = ModelEvaluation(model_version_id=model.id, metrics={}, split_config={})
    db_session.add(evaluation); db_session.commit()
    result = ModelEvaluationAgent().execute(AgentContext(db_session, patient, model=model, evaluation=evaluation))
    assert result.status == 'GATE_FAILED'
    assert result.human_review_required is True


def test_replay_rejects_changed_evidence_and_completed_retry(client, db_session):
    patient = case_patient(db_session, 'SYN-REPLAY-REFERENCES')
    headers = auth(client, db_session)
    request = {'patient_id': str(patient.id), 'idempotency_key': 'same-evidence-request'}
    first = client.post('/api/v1/agents/data_quality/execute', headers=headers, json=request)
    assert first.status_code == 201
    changed = client.post('/api/v1/agents/data_quality/execute', headers=headers, json={**request, 'validation_run_id': str(uuid4())})
    assert changed.status_code == 409
    assert client.post(f"/api/v1/agent-executions/{first.json()['id']}/retry", headers=headers).status_code == 409
    assert client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id), 'idempotency_key': '   '}).status_code == 422


def test_failed_feature_preparation_keeps_quality_trend_and_human_review(client, db_session, monkeypatch):
    from app.services import agents
    patient = case_patient(db_session, 'SYN-PARTIAL-FEATURES')
    headers = auth(client, db_session)
    def fail(*args, **kwargs):
        raise TimeoutError('Synthetic feature generation failure')
    monkeypatch.setattr(agents, 'derive_patient_features', fail)
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id)})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['status'] == 'PARTIAL'
    statuses = {step['code']: step['status'] for step in result['steps']}
    assert statuses['feature_engineering'] == 'FAILED'
    assert statuses['data_quality'] == 'COMPLETED'
    assert statuses['trend_shift'] == 'COMPLETED'
    assert statuses['feature_selection'] == 'INSUFFICIENT_DATA'
    assert result['summary']['human_review_required'] is True
