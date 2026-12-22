"""Regression checks for submission audit findings using isolated data."""
import pytest
import io
import json
import pandas as pd
from tests.conftest import TEST_PASSWORD
from tests.test_governance_api import auth
from app.models import UserRole
from app.core.config import get_settings


def fixture_frame():
    return pd.DataFrame({'group': [f'SYN-{i}' for i in range(60)],
                         'feature': [40 + i / 3 for i in range(60)], 'label': [i % 2 for i in range(60)]})


def import_frame(client, headers, frame, name='audit-fixture', mapping=None):
    return client.post('/api/v1/ml/datasets/import', headers=headers,
        files={'file': ('synthetic-software-audit.csv', frame.to_csv(index=False).encode(), 'text/csv')},
        data={'name': name, 'version': '1', 'feature_mapping': json.dumps(mapping or {'egfr_latest': 'feature'}),
              'target_label': 'label', 'label_definition': 'Synthetic software audit only; no clinical outcome',
              'horizon_days': '1', 'label_verification_status': 'verified', 'patient_group_column': 'group'})


def test_duplicate_ml_import_is_conflict_without_orphan(client, db_session, monkeypatch, tmp_path):
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path)); get_settings.cache_clear()
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-duplicate')
    client._transport.raise_server_exceptions = False
    assert import_frame(client, headers, fixture_frame()).status_code == 201
    assert import_frame(client, headers, fixture_frame()).status_code == 409
    assert len(list((tmp_path / 'datasets').glob('*.csv'))) == 1


def test_nonfinite_import_is_not_trainable(client, db_session, monkeypatch, tmp_path):
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path)); get_settings.cache_clear()
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-nonfinite')
    frame = fixture_frame(); frame.loc[0, 'feature'] = float('inf')
    imported = import_frame(client, headers, frame).json()
    assert imported['status'] == 'not_configured'
    assert imported['quality_report']['invalid_numeric_feature_counts']['egfr_latest'] == 1
    client._transport.raise_server_exceptions = False
    response = client.post('/api/v1/ml/train', headers=headers, json={'dataset_version_id': imported['id'], 'algorithm': 'logistic_regression'})
    assert response.status_code == 200
    assert response.json()['status'] == 'DATASET_NOT_CONFIGURED'
    assert response.json()['metrics'] is None


@pytest.mark.parametrize('mapping', [
    {'egfr_latest': 'label'}, {'egfr_latest': 'group'},
    {'egfr_latest': 'future_egfr'}, {'outcome_feature': 'feature'},
    {'egfr_latest': 'feature', 'egfr_slope_per_year': 'feature'},
])
def test_leaking_feature_mapping_is_rejected(client, db_session, monkeypatch, tmp_path, mapping):
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path)); get_settings.cache_clear()
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-target-mapping')
    response = import_frame(client, headers, fixture_frame(), mapping=mapping)
    assert response.status_code == 422, response.text
    assert not list(tmp_path.rglob('*.csv'))


def test_metadata_cannot_register_an_arbitrary_path(client, db_session, monkeypatch, tmp_path):
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path / 'allowed')); get_settings.cache_clear()
    headers = auth(client, db_session, UserRole.DATA_ANALYST, 'audit-path')
    source = tmp_path / 'outside-root-synthetic.csv'
    fixture_frame().to_csv(source, index=False)
    created = client.post('/api/v1/ml/datasets', headers=headers, json={
        'name': 'synthetic-metadata-path', 'version': '1',
        'label_definition': 'Synthetic audit data, not clinical', 'horizon_days': 1, 'label_verification_status': 'verified',
        'config': {'storage_path': str(source), 'feature_mapping': {'egfr_latest': 'feature'},
                   'target_label': 'label', 'patient_group_column': 'group'}})
    assert created.status_code == 422


def test_postgres_csv_overflow_is_reported_as_failed_row(postgres_engine):
    from uuid import uuid4
    from sqlalchemy.orm import sessionmaker
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.core.database import get_db
    from app.models import User, Patient
    from app.core.security import hash_password
    factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    with factory() as db:
        person = Patient(patient_reference='SYN-AUDIT-OVERFLOW-' + uuid4().hex[:8], age=50, sex='unspecified')
        user = User(full_name='Synthetic Overflow Audit Admin', email='overflow-' + uuid4().hex + '@example.com',
                    role=UserRole.ADMIN, password_hash=hash_password(TEST_PASSWORD))
        db.add_all([person, user]); db.commit(); reference = person.patient_reference; email = user.email
    app = create_app()
    def sessions():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = sessions
    with TestClient(app, raise_server_exceptions=False) as api:
        login = api.post('/api/v1/auth/login', json={'email': email, 'password': TEST_PASSWORD})
        headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
        data = ('patient_reference,test_name,test_value,unit,observed_at,source\n'
                + reference + ',eGFR,1000000000,mL/min/1.73m2,2025-01-01T00:00:00Z,SYNTHETIC_QA\n')
        response = api.post('/api/v1/lab-results/ingest/csv', headers=headers,
                            files={'file': ('synthetic-overflow.csv', data.encode(), 'text/csv')})
        assert response.status_code == 201, response.text
        assert response.json()['status'] == 'FAILED'
        assert response.json()['accepted_records'] == 0
        assert response.json()['failed_records'] == 1
        batches = api.get('/api/v1/lab-results/ingestion-batches', headers=headers).json()['items']
        assert any(row['file_name'] == 'synthetic-overflow.csv' and row['status'] == 'FAILED' for row in batches)


def test_revocation_hides_creator_patient_trustguard_history(client, db_session):
    from sqlalchemy import select
    from tests.test_governance_api import patient
    from app.models import User
    person = patient(db_session, 'SYN-AUDIT-REVOKED-HISTORY')
    admin = auth(client, db_session, UserRole.ADMIN, 'audit-revoke-admin')
    reviewer = auth(client, db_session, UserRole.CLINICAL_REVIEWER, 'audit-revoke-reviewer')
    run = client.post('/api/v1/trustguard/validate', params={'patient_id': str(person.id)}, headers=reviewer)
    assert run.status_code == 201
    actor = db_session.scalar(select(User).where(User.email == 'phase4-audit-revoke-reviewer@example.com'))
    assert client.delete(f'/api/v1/patients/{person.id}/assignments/{actor.id}', headers=admin).status_code == 204
    assert client.get(f'/api/v1/patients/{person.id}', headers=reviewer).status_code == 404
    assert not any(row['id'] == run.json()['id'] for row in client.get('/api/v1/trustguard/runs', headers=reviewer).json())
    assert not any(row['run_id'] == run.json()['id'] for row in client.get('/api/v1/trustguard/reports', headers=reviewer).json())


def test_expired_signed_session_and_cors_policy(client, db_session, monkeypatch):
    from datetime import datetime, timezone
    from sqlalchemy import select
    import jwt
    from app.models import User, UserSession
    from app.core.security import get_jwt_secret, JWT_ISSUER
    from app.main import create_app
    from fastapi.testclient import TestClient
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-expiry')
    user = db_session.scalar(select(User).where(User.email == 'phase4-audit-expiry@example.com'))
    assert user.password_hash.startswith('$argon2id$')
    session = db_session.scalar(select(UserSession).where(UserSession.user_id == user.id))
    now = int(datetime.now(timezone.utc).timestamp())
    expired = jwt.encode({'sub': str(user.id), 'jti': session.jti, 'ver': user.auth_version,
                          'iss': JWT_ISSUER, 'iat': now - 600, 'exp': now - 300}, get_jwt_secret(), algorithm='HS256')
    assert client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer ' + expired}).status_code == 401
    assert client.get('/api/v1/auth/me', headers=headers).status_code == 200
    monkeypatch.setenv('CORS_ORIGINS', 'http://127.0.0.1:5174'); get_settings.cache_clear()
    with TestClient(create_app()) as api:
        for origin, expected in [('http://127.0.0.1:5174', 200), ('https://untrusted.invalid', 400)]:
            response = api.options('/api/v1/auth/login', headers={'Origin': origin, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'Content-Type'})
            assert response.status_code == expected


def test_dataset_digest_and_managed_paths_enforced(client, db_session, monkeypatch, tmp_path):
    from pathlib import Path
    from app.models.intelligence import DatasetVersion
    from app.services.dataset_validation import managed_model_path, DatasetValidationError
    monkeypatch.setenv('DATA_DIRECTORY', str(tmp_path)); get_settings.cache_clear()
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-integrity')
    imported = import_frame(client, headers, fixture_frame()).json()
    source = Path(imported['config']['storage_path'])
    source.write_text(source.read_text() + '\n', encoding='utf-8')
    response = client.post('/api/v1/ml/train', headers=headers,
        json={'dataset_version_id': imported['id'], 'algorithm': 'logistic_regression'})
    assert response.status_code == 200
    assert response.json()['status'] == 'DATASET_NOT_CONFIGURED'
    assert 'changed' in response.json()['reason']
    outside = tmp_path / 'outside.csv'
    fixture_frame().to_csv(outside, index=False)
    dataset = DatasetVersion(name='legacy-outside', version='1', status='configured',
        label_definition='Synthetic only', horizon_days=1, label_verification_status='verified',
        config={'storage_path': str(outside), 'feature_mapping': {'egfr_latest': 'feature'},
                'target_label': 'label', 'patient_group_column': 'group'})
    db_session.add(dataset); db_session.commit()
    response = client.post('/api/v1/ml/train', headers=headers,
        json={'dataset_version_id': str(dataset.id), 'algorithm': 'logistic_regression'})
    assert response.json()['status'] == 'DATASET_NOT_CONFIGURED'
    artifact = tmp_path / 'outside.joblib'; artifact.write_bytes(b'Never unpickle this')
    with pytest.raises(DatasetValidationError):
        managed_model_path(artifact)


@pytest.mark.parametrize('text', ['1000000000', '1e9', 'Infinity', 'NaN', '0.000001'])
def test_decimal_values_fit_postgresql_contract(text):
    from app.services.lab_validation import parse_positive_decimal
    with pytest.raises(ValueError):
        parse_positive_decimal(text)


def test_decimal_upper_boundary_is_accepted():
    from decimal import Decimal
    from app.services.lab_validation import parse_positive_decimal
    assert parse_positive_decimal('999999999.99999') == Decimal('999999999.99999')


def test_timeline_and_validation_reports_use_utc(client, db_session):
    from tests.test_governance_api import patient
    from tests.test_intelligence_workflows import add_lab
    person = patient(db_session, 'SYN-UTC-SUBMISSION')
    add_lab(db_session, person.id, '50', '2025-01-01T00:00:00')
    headers = auth(client, db_session, UserRole.ADMIN, 'audit-utc')
    timeline = client.get(f'/api/v1/intelligence/patients/{person.id}/timeline', headers=headers).json()
    assert timeline and timeline[0]['observed_at'].endswith(('Z', '+00:00'))
    run = client.post('/api/v1/trustguard/validate', params={'patient_id': str(person.id)}, headers=headers).json()
    assert run['started_at'].endswith(('Z', '+00:00'))
    reports = client.get('/api/v1/trustguard/reports', headers=headers).json()
    assert all(row['created_at'].endswith(('Z', '+00:00')) for row in reports)


def test_csv_database_failure_rolls_back_observations_and_finishes_batch(client, db_session, monkeypatch):
    from io import BytesIO
    from fastapi import UploadFile
    from sqlalchemy import select, func
    from sqlalchemy.exc import DataError
    from app.models import User, LabResult, IngestionBatch
    from tests.test_governance_api import patient
    from app.services import ingestion
    person = patient(db_session, 'SYN-STORE-FAILURE')
    auth(client, db_session, UserRole.ADMIN, 'audit-storage')
    actor = db_session.scalar(select(User).where(User.email == 'phase4-audit-storage@example.com'))
    original = ingestion._process_csv_rows
    def fail_storage(db, *args):
        raise DataError('insert', {}, Exception('synthetic storage error'))
    monkeypatch.setattr(ingestion, '_process_csv_rows', fail_storage)
    result = ingestion.process_csv_upload(db_session, actor,
        UploadFile(filename='synthetic.csv', file=BytesIO(b'anything')))
    assert result.status == 'FAILED' and result.accepted_records == 0
    assert result.completed_at is not None
    assert db_session.scalar(select(func.count()).select_from(LabResult).where(LabResult.ingestion_batch_id == result.id)) == 0
    assert db_session.get(IngestionBatch, result.id).status == 'FAILED'
