"""Opt-in PostgreSQL persistence checks, isolated to a temporary schema."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.models import LabResult, Patient, User, UserRole
from app.models import PatientAssignment
from app.models.agent_orchestration import AgentExecution, OrchestrationRun
from app.core.database import get_db
from app.core.security import hash_password
from app.main import create_app
from tests.conftest import TEST_PASSWORD

pytestmark = pytest.mark.postgres


def test_postgres_concurrent_governance_decisions_record_one_transition(postgres_api):
    from app.models.governance import ReviewAction, CareGapAction
    from sqlalchemy import func
    client, factory = postgres_api
    with factory() as db:
        user = User(full_name='Synthetic Governance Concurrency Admin', email='gov-' + uuid4().hex + '@example.com',
                    password_hash=hash_password(TEST_PASSWORD), role=UserRole.ADMIN)
        person = Patient(patient_reference='PG-GOV-' + uuid4().hex[:10], age=50, sex='unspecified')
        db.add_all([user, person]); db.commit(); email = user.email; pid = str(person.id)
    login = client.post('/api/v1/auth/login', json={'email': email, 'password': TEST_PASSWORD})
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    case = client.post('/api/v1/review-cases', headers=headers, json={'patient_id': pid}).json()
    case_path = '/api/v1/review-cases/' + case['id']
    assert client.patch(case_path + '/status', headers=headers, json={'status': 'IN_REVIEW', 'note': 'Begin synthetic review'}).status_code == 200

    def compete(method, path, payload):
        barrier = Barrier(2)
        def request(_):
            barrier.wait(timeout=10)
            return getattr(client, method)(path, headers=headers, json=payload).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(request, range(2))) == [200, 409]
    compete('patch', case_path + '/status', {'status': 'APPROVED', 'note': 'Concurrent human approval'})
    gap = client.post('/api/v1/care-gaps', headers=headers, json={'patient_id': pid, 'category': 'QA',
        'description': 'Concurrent synthetic gap', 'evidence_type': 'review_case', 'evidence_ref': case['id'],
        'recommended_actions': ['Synthetic contact']}).json()
    gap_path = '/api/v1/care-gaps/' + gap['id']
    compete('post', gap_path + '/approval', {'decision': 'APPROVED', 'note': 'Concurrent gap approval'})
    action = client.post(gap_path + '/interventions', headers=headers, json={'description': 'Synthetic action'}).json()
    action_path = gap_path + '/interventions/' + action['id']
    compete('post', action_path + '/decision', {'decision': 'APPROVED', 'note': 'Concurrent action approval'})
    compete('post', action_path + '/complete', {'note': 'Concurrent action completion'})
    with factory() as db:
        from uuid import UUID
        assert db.scalar(select(func.count()).select_from(ReviewAction).where(
            ReviewAction.review_case_id == UUID(case['id']), ReviewAction.action == 'DECISION')) == 1
        for action in ('SUGGESTION_REVIEWED', 'INTERVENTION_REVIEWED', 'INTERVENTION_COMPLETED'):
            assert db.scalar(select(func.count()).select_from(CareGapAction).where(
                CareGapAction.care_gap_id == UUID(gap['id']), CareGapAction.action == action)) == 1


def test_postgres_concurrent_drift_comparisons_share_one_event(postgres_api, monkeypatch, tmp_path):
    from app.models.intelligence import DatasetVersion, PatientFeature
    from app.models.governance import DriftEvent
    from app.models import AuditLog
    from app.core.config import get_settings
    from sqlalchemy.orm import Session
    from sqlalchemy import func
    client, factory = postgres_api
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path)); get_settings.cache_clear()
    path = tmp_path / 'datasets' / 'concurrent-reference.csv'
    path.parent.mkdir(); path.write_text('egfr\n40\n41\n42\n43\n44\n45\n')
    with factory() as db:
        user = User(full_name='Synthetic Drift Concurrency Admin', email='drift-' + uuid4().hex + '@example.com',
                    password_hash=hash_password(TEST_PASSWORD), role=UserRole.ADMIN)
        dataset = DatasetVersion(name='Concurrent QA reference', version=uuid4().hex,
            config={'storage_path': str(path), 'feature_mapping': {'egfr_latest': 'egfr'}})
        db.add_all([user, dataset]); db.flush()
        for index in range(5):
            person = Patient(patient_reference='PG-DRIFT-' + uuid4().hex[:10], age=50, sex='unspecified')
            db.add(person); db.flush()
            db.add(PatientFeature(patient_id=person.id, feature_name='egfr_latest', value=40 + index,
                                  definition_version='1.1', status='available', source_lab_ids=[]))
        db.commit(); email = user.email; did = str(dataset.id)
    login = client.post('/api/v1/auth/login', json={'email': email, 'password': TEST_PASSWORD})
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    # Ensure both requests see the absent event before either inserts it.
    original_scalar = Session.scalar
    barrier = Barrier(2)
    def synchronized_scalar(session, statement, *args, **kwargs):
        result = original_scalar(session, statement, *args, **kwargs)
        if (result is None and getattr(statement, 'column_descriptions', [{}])[0].get('entity') is DriftEvent
                and 'comparison_key =' in str(statement)):
            barrier.wait(timeout=10)
        return result
    monkeypatch.setattr(Session, 'scalar', synchronized_scalar)
    def compare(_):
        return client.post('/api/v1/monitoring/drift-check', headers=headers,
                           json={'dataset_version_id': did, 'feature_name': 'egfr_latest'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(compare, range(2)))
    assert [row.status_code for row in responses] == [201, 201]
    assert responses[0].json()['id'] == responses[1].json()['id']
    with factory() as db:
        from uuid import UUID
        assert db.scalar(select(func.count()).select_from(DriftEvent).where(DriftEvent.dataset_version_id == UUID(did))) == 1
        assert db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == 'monitoring.distribution_compared', AuditLog.entity_id == responses[0].json()['id'])) == 1


def test_postgres_governance_additive_migration_preserves_cases(postgres_engine):
    """Exercise the real existing-database migration branch in the isolated schema."""
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text
    from app.models.governance import ReviewCase
    factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    with factory() as db:
        person = Patient(patient_reference='PG-GOV-MIG-' + uuid4().hex[:8], age=50, sex='unspecified')
        db.add(person); db.flush()
        case = ReviewCase(patient_id=person.id, title='Preserve synthetic governance record')
        db.add(case); db.commit(); case_id = case.id
    path = Path('alembic/versions/0012_review_coordination_assignment.py')
    spec = importlib.util.spec_from_file_location('governance_migration_test', path)
    migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
    with postgres_engine.begin() as connection:
        connection.execute(text('ALTER TABLE review_cases DROP COLUMN assigned_care_manager_id'))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert 'assigned_care_manager_id' in {column['name'] for column in inspect(connection).get_columns('review_cases')}
    with factory() as db:
        preserved = db.get(ReviewCase, case_id)
        assert preserved.title == 'Preserve synthetic governance record'
        assert preserved.assigned_care_manager_id is None


def test_postgres_persists_user_patient_and_lab(postgres_engine) -> None:
    factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    reference = f"PG-SYN-{uuid4().hex[:10]}"
    with factory() as session:
        user = User(
            full_name="PostgreSQL Integration Demo",
            email=f"pg-{uuid4().hex[:12]}@example.com",
            password_hash="test-only-placeholder-hash",
            role=UserRole.CLINICAL_REVIEWER,
        )
        session.add(user)
        session.flush()
        patient = Patient(patient_reference=reference, age=52, sex="unspecified", ckd_stage="G3a")
        session.add(patient)
        session.flush()
        lab = LabResult(
            patient_id=patient.id,
            test_name="eGFR",
            test_value=Decimal("42.10000"),
            unit="mL/min/1.73m2",
            observed_at=datetime(2026, 1, 15, tzinfo=timezone.utc),
            source="SYNTHETIC_POSTGRES_INTEGRATION_TEST",
            original_test_name="eGFR",
            original_value="42.1",
            original_unit="mL/min/1.73m2",
            original_observed_at="2026-01-15T00:00:00Z",
        )
        session.add(lab)
        session.commit()
        patient_id = patient.id

    with factory() as session:
        stored_patient = session.scalar(select(Patient).where(Patient.patient_reference == reference))
        assert stored_patient is not None
        assert stored_patient.id == patient_id
        stored_lab = session.scalar(select(LabResult).where(LabResult.patient_id == patient_id))
        assert stored_lab is not None
        assert stored_lab.test_value == Decimal("42.10000")
        assert stored_lab.source == "SYNTHETIC_POSTGRES_INTEGRATION_TEST"


def seed_agent_patient(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        actor = User(full_name='Isolated PostgreSQL QA Reviewer', email=f'pg-agent-{uuid4().hex}@example.com', password_hash=hash_password(TEST_PASSWORD), role=UserRole.CLINICAL_REVIEWER)
        patient = Patient(patient_reference=f'PG-SYN-AGENT-{uuid4().hex[:10]}', age=50, sex='unspecified')
        db.add_all([actor, patient]); db.flush()
        db.add(PatientAssignment(patient_id=patient.id, user_id=actor.id, assigned_by_id=actor.id))
        for value, month in [(60, 1), (55, 6), (50, 12)]:
            db.add(LabResult(patient_id=patient.id, test_name='eGFR', test_value=value, unit='mL/min/1.73m2', observed_at=datetime(2025, month, 1, tzinfo=timezone.utc), source='SYNTHETIC_POSTGRES_QA'))
        db.commit()
        return factory, actor.id, patient.id


@pytest.fixture
def postgres_api(postgres_engine):
    factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    application = create_app()
    def sessions():
        with factory() as db:
            yield db
    application.dependency_overrides[get_db] = sessions
    with TestClient(application) as client:
        yield client, factory
    application.dependency_overrides.clear()


def test_postgres_agent_http_workflow_history_evidence_and_idempotency(postgres_engine, postgres_api):
    client, factory = postgres_api
    _, uid, pid = seed_agent_patient(postgres_engine)
    with factory() as db:
        email = db.get(User, uid).email
    login = client.post('/api/v1/auth/login', json={'email': email, 'password': TEST_PASSWORD})
    assert login.status_code == 200
    headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    definitions = client.get('/api/v1/agents', headers=headers)
    assert definitions.status_code == 200 and len(definitions.json()) == 6
    request = {'patient_id': str(pid), 'idempotency_key': 'pg-agent-request'}
    execution = client.post('/api/v1/agents/trend_shift/execute', headers=headers, json=request)
    assert execution.status_code == 201 and execution.json()['status'] == 'COMPLETED'
    assert client.post('/api/v1/agents/trend_shift/execute', headers=headers, json=request).json()['id'] == execution.json()['id']
    assert client.get(f"/api/v1/agent-executions/{execution.json()['id']}/evidence", headers=headers).json()
    workflow = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(pid), 'idempotency_key': 'pg-workflow'})
    assert workflow.status_code == 201 and workflow.json()['status'] == 'COMPLETED', workflow.text
    assert len(workflow.json()['steps']) == 9
    assert workflow.json()['human_review_required'] is True
    assert client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(pid), 'idempotency_key': 'pg-workflow'}).json()['id'] == workflow.json()['id']
    history = client.get('/api/v1/orchestrations', params={'patient_id': str(pid), 'offset': 0, 'limit': 10}, headers=headers)
    assert history.status_code == 200 and history.json()[0]['patient_id'] == str(pid)
    assert len(history.json()[0]['summary']['steps']) == 9
    assert client.get(f"/api/v1/orchestrations/{workflow.json()['id']}/evidence", headers=headers).json()


def test_postgres_concurrent_duplicate_requests_create_one_execution(postgres_engine):
    from app.services.agents import orchestrate, execute_agent
    from app.schemas.agents import AgentRunRequest
    factory, uid, pid = seed_agent_patient(postgres_engine)
    barrier = Barrier(4)
    def run_workflow(_):
        with factory() as db:
            actor = db.get(User, uid)
            barrier.wait(timeout=20)
            return orchestrate(db, pid, actor, 'simultaneous-workflow').id
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(run_workflow, range(4)))
    assert len(set(ids)) == 1
    with factory() as db:
        runs = list(db.scalars(select(OrchestrationRun).where(OrchestrationRun.patient_id == pid)))
        assert len(runs) == 1 and runs[0].status == 'COMPLETED'
        assert len(list(db.scalars(select(AgentExecution).where(AgentExecution.orchestration_run_id == runs[0].id)))) == 6
    barrier = Barrier(4)
    def run_individual(_):
        with factory() as db:
            actor = db.get(User, uid)
            barrier.wait(timeout=20)
            return execute_agent(db, 'trend_shift', AgentRunRequest(patient_id=pid), actor, idempotency_key='simultaneous-agent').id
    with ThreadPoolExecutor(max_workers=4) as pool:
        execution_ids = list(pool.map(run_individual, range(4)))
    assert len(set(execution_ids)) == 1
    with factory() as db:
        rows = list(db.scalars(select(AgentExecution).where(AgentExecution.patient_id == pid, AgentExecution.orchestration_run_id.is_(None))))
        assert len(rows) == 1 and rows[0].status == 'COMPLETED'


def test_postgres_trained_model_orchestration_with_real_shap(postgres_api, monkeypatch, tmp_path):
    from tests.test_agent_acceptance import test_trained_approved_model_orchestration_produces_actual_shap
    client, factory = postgres_api
    with factory() as db:
        test_trained_approved_model_orchestration_produces_actual_shap(client, db, monkeypatch, tmp_path)
