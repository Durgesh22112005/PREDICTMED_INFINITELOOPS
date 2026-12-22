"""Regression coverage for the Phase 3 completeness-review findings."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Patient, LabResult
from app.models.intelligence import DatasetVersion, ModelVersion, ModelEvaluation
from app.models.agent_orchestration import AgentDefinition, OrchestrationRun
from tests.test_agents_api import case_patient, auth


def test_evaluation_agent_failure_blocks_prediction(client, db_session, monkeypatch):
    from app.services import agents, model_deployment
    from app.api.v1.endpoints import intelligence
    patient = case_patient(db_session, 'SYN-EVALUATION-GATE')
    headers = auth(client, db_session)
    model = ModelVersion(algorithm='logistic_regression', version='qa', status='trained', metadata_json={'feature_mapping': {'egfr_latest': 'egfr'}})
    db_session.add(model); db_session.flush()
    db_session.add(ModelEvaluation(model_version_id=model.id, metrics={'accuracy': .9}, split_config={}))
    db_session.commit()
    monkeypatch.setattr(model_deployment, 'approved_model', lambda db: model)
    def fail(context):
        raise TimeoutError('Synthetic evaluation interruption')
    monkeypatch.setattr(agents.AGENTS['model_evaluation'], 'execute', fail)
    calls = []
    monkeypatch.setattr(intelligence, 'prediction', lambda *args: calls.append(True))
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id)})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['status'] == 'PARTIAL'
    assert calls == []
    statuses = {step['code']: step['status'] for step in result['steps']}
    assert statuses['model_evaluation'] == 'FAILED'
    assert statuses['prediction'] == 'SKIPPED'
    assert statuses['review_prioritization'] == 'COMPLETED'


@pytest.mark.parametrize('code', ['data_quality', 'trend_shift', 'feature_selection', 'model_evaluation', 'explanation', 'review_prioritization'])
def test_inactive_specialist_is_skipped_without_aborting_run(client, db_session, code):
    patient = case_patient(db_session, 'SYN-INACTIVE-SPECIALIST')
    headers = auth(client, db_session)
    client.get('/api/v1/agents', headers=headers)
    agent = db_session.scalar(select(AgentDefinition).where(AgentDefinition.code == code))
    agent.is_active = False
    db_session.commit()
    assert client.post(f'/api/v1/agents/{code}/execute', headers=headers, json={'patient_id': str(patient.id)}).status_code == 409
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id)})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['status'] == 'PARTIAL'
    assert len(result['summary']['agent_execution_ids']) == 6
    skipped = next(step for step in result['steps'] if step['code'] == code)
    assert skipped['status'] == 'SKIPPED'
    execution = client.get(f"/api/v1/agent-executions/{skipped['agent_execution_id']}", headers=headers).json()
    assert execution['output_data']['human_review_required'] is True
    assert 'inactive' in execution['output_data']['summary']
    assert len(result['steps']) == 9


def test_failure_and_legacy_history_derive_counts_from_persisted_steps(client, db_session, monkeypatch):
    from app.services import agents
    patient = case_patient(db_session, 'SYN-FAILED-HISTORY')
    headers = auth(client, db_session)
    original_step = agents._step
    def interrupt(db, run, order, code, *args, **kwargs):
        if code == 'prediction':
            raise RuntimeError('Synthetic outer orchestration failure')
        return original_step(db, run, order, code, *args, **kwargs)
    monkeypatch.setattr(agents, '_step', interrupt)
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id)})
    assert response.status_code == 201
    result = response.json()
    assert result['status'] == 'FAILED'
    assert len(result['summary']['steps']) > 1
    saved = db_session.get(OrchestrationRun, UUID(result['id']))
    saved.summary = {'status': 'FAILED', 'human_review_required': True}
    db_session.commit()
    history = client.get('/api/v1/orchestrations', headers=headers).json()[0]
    detail = client.get(f"/api/v1/orchestrations/{result['id']}", headers=headers).json()
    assert len(history['summary']['steps']) == len(detail['steps'])
    assert any(step['status'] == 'COMPLETED' for step in history['summary']['steps'])
    assert any(step['status'] == 'FAILED' for step in history['summary']['steps'])


@pytest.mark.parametrize('age_days, expected', [(60, 'STALE'), (5, 'FRESH')])
def test_single_observation_has_freshness_despite_insufficient_history(client, db_session, monkeypatch, age_days, expected):
    monkeypatch.setenv('DATA_FRESHNESS_DAYS', '30')
    get_settings.cache_clear()
    patient = Patient(patient_reference='SYN-ONE-OBSERVATION', age=50, sex='unspecified')
    db_session.add(patient); db_session.flush()
    db_session.add(LabResult(patient_id=patient.id, test_name='eGFR', test_value=50, unit='mL/min/1.73m2', observed_at=datetime.now(timezone.utc) - timedelta(days=age_days), source='SYNTHETIC QA'))
    db_session.commit()
    headers = auth(client, db_session)
    response = client.post('/api/v1/agents/trend_shift/execute', headers=headers, json={'patient_id': str(patient.id)})
    result = response.json()
    assert result['status'] == 'INSUFFICIENT_DATA'
    finding = result['output_data']['findings'][0]
    assert finding['status'] == 'INSUFFICIENT_HISTORY'
    assert finding['freshness_status'] == expected
    assert finding['days_since_latest'] >= age_days
    assert finding['freshness_days_configured'] == 30


def test_trained_approved_model_orchestration_produces_actual_shap(client, db_session, monkeypatch, tmp_path):
    from app.services.ml_training import train_verified_dataset
    from app.models.intelligence import Prediction, Explanation
    patient = case_patient(db_session, 'SYN-FULL-ML-ORCHESTRATION')
    headers = auth(client, db_session)
    fixture = Path(__file__).resolve().parents[2] / 'demo-data/ml-software-qa/software-only-ml-smoke.csv'
    source = tmp_path / "datasets" / fixture.name
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(fixture.read_bytes())
    dataset = DatasetVersion(name='isolated-software-qa', version='1', config={
        'storage_path': str(source), 'feature_mapping': {'egfr_latest': 'feature_latest', 'egfr_slope_per_year': 'feature_change'},
        'target_label': 'synthetic_label', 'patient_group_column': 'synthetic_group', 'time_column': 'time_recorded',
    }, label_definition='Synthetic software test rule, without a clinical outcome claim', horizon_days=1, label_verification_status='verified', status='configured')
    db_session.add(dataset); db_session.commit()
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path))
    get_settings.cache_clear()
    trained = train_verified_dataset(db_session, dataset, 'logistic_regression')
    approval = client.post('/api/v1/ml/model-approval', headers=headers, json={'model_version_id': trained['model_version_id'], 'note': 'Reviewed solely for isolated synthetic software verification'})
    assert approval.status_code == 200, approval.text
    response = client.post('/api/v1/orchestrations', headers=headers, json={'patient_id': str(patient.id), 'idempotency_key': 'full-real-shap-qa'})
    assert response.status_code == 201, response.text
    run = response.json()
    assert run['status'] == 'COMPLETED', run
    statuses = {step['code']: step['status'] for step in run['steps']}
    assert statuses['model_evaluation'] == 'COMPLETED'
    assert statuses['prediction'] == 'COMPLETED'
    assert statuses['explanation'] == 'COMPLETED'
    prediction = db_session.scalar(select(Prediction).where(Prediction.patient_id == patient.id))
    assert str(prediction.model_version_id) == trained['model_version_id']
    explanation = db_session.scalar(select(Explanation).where(Explanation.prediction_id == prediction.id))
    assert explanation.method == 'SHAP' and explanation.status == 'AVAILABLE'
    assert explanation.values['class_contributions']
    for contributions in explanation.values['class_contributions'].values():
        assert len(contributions) == 2
        assert all(item['source_lab_ids'] for item in contributions)
