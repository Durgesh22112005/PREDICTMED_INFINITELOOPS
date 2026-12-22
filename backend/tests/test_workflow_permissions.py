"""Permission boundaries and quarantine eligibility for the role workflow."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select

from app.models import UserRole, Patient, LabResult
from app.models.intelligence import QuarantinedRecord, ModelDeployment
from app.services.intelligence import derive_patient_features
from tests.conftest import TEST_PASSWORD, create_user


def login(client, db, role):
    user = create_user(db, email=f"workflow-{role.value.lower()}@example.com", role=role)
    token = client.post('/api/v1/auth/login', json={'email': user.email, 'password': TEST_PASSWORD}).json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def test_diagnosis_permissions_and_governance_decision_permissions(client, db_session):
    person = Patient(patient_reference='ROLE-BOUNDARY', age=45, sex='unspecified')
    db_session.add(person)
    db_session.commit()
    admin = login(client, db_session, UserRole.ADMIN)
    care = login(client, db_session, UserRole.CARE_MANAGER)
    clinical = login(client, db_session, UserRole.CLINICAL_REVIEWER)
    path = f'/api/v1/patients/{person.id}'
    for headers in (admin, care):
        assert client.patch(path, headers=headers, json={'ckd_stage': 'G3a'}).status_code == 403
        assert client.post(path + '/diagnoses', headers=headers, json={'description': 'Synthetic diagnosis'}).status_code == 403
        assert client.post('/api/v1/ml/predictions', headers=headers, json={'patient_id': str(person.id)}).status_code == 403
    assert client.patch(path, headers=care, json={'age': 46}).status_code == 200
    assert client.patch(path, headers=clinical, json={'ckd_stage': 'G3a'}).status_code == 200
    case = client.post('/api/v1/review-cases', headers=care, json={'patient_id': str(person.id)}).json()
    assert client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=care, json={'status': 'IN_REVIEW', 'note': 'Attempted care decision'}).status_code == 403
    assert client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=admin, json={'status': 'ESCALATED', 'note': 'Admin escalates for clinical evidence review'}).status_code == 200
    assert client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=clinical, json={'status': 'IN_REVIEW', 'note': 'Clinical evidence reviewed'}).status_code == 200


def test_analyst_scopes_are_minimal_and_assignment_scoped(client, db_session):
    person = Patient(patient_reference='ANALYST-SCOPE', age=60, sex='unspecified')
    db_session.add(person)
    db_session.commit()
    analyst = login(client, db_session, UserRole.DATA_ANALYST)
    hidden = Patient(patient_reference='UNASSIGNED', age=70, sex='unspecified')
    db_session.add(hidden)
    db_session.commit()
    response = client.get('/api/v1/trustguard/patient-scopes', headers=analyst)
    assert response.status_code == 200
    assert response.json() == [{'id': str(person.id), 'patient_reference': person.patient_reference}]
    assert client.get(f'/api/v1/patients/{person.id}', headers=analyst).status_code == 403
    assert client.post('/api/v1/trustguard/validate', headers=analyst).status_code == 403
    assert client.post(f'/api/v1/trustguard/validate?patient_id={hidden.id}', headers=analyst).status_code == 404


def test_unresolved_quarantine_is_excluded_then_release_restores_eligibility(client, db_session):
    person = Patient(patient_reference='QUARANTINE-BOUNDARY', age=60, sex='unspecified')
    db_session.add(person)
    db_session.flush()
    for value, month in [(40, 1), (999, 6)]:
        db_session.add(LabResult(patient_id=person.id, test_name='eGFR', test_value=value, unit='mL/min/1.73m2', observed_at=datetime(2025, month, 1, tzinfo=timezone.utc), source='SYNTHETIC', original_test_name='eGFR', original_value=str(value), original_unit='mL/min/1.73m2', original_observed_at='2025-01-01'))
    db_session.flush()
    blocked = db_session.scalar(select(LabResult).where(LabResult.test_value == 999))
    quarantine = QuarantinedRecord(lab_result_id=blocked.id, reason='Synthetic unresolved issue')
    db_session.add(quarantine)
    db_session.commit()
    features = derive_patient_features(db_session, person.id)['features']
    assert features['egfr_latest']['value'] == 40
    assert str(blocked.id) not in features['egfr_latest']['source_lab_ids']
    assert features['egfr_measurement_count']['value'] == 1
    clinical = login(client, db_session, UserRole.CLINICAL_REVIEWER)
    timeline = client.get(f'/api/v1/intelligence/patients/{person.id}/timeline', headers=clinical).json()
    assert next(row for row in timeline if row['id'] == str(blocked.id))['eligible_for_features'] is False
    quarantine.status = 'released_after_revalidation'
    db_session.commit()
    assert derive_patient_features(db_session, person.id)['features']['egfr_latest']['value'] == 999


def test_model_approval_is_clinical_and_rejects_missing_models(client, db_session):
    admin = login(client, db_session, UserRole.ADMIN)
    analyst = login(client, db_session, UserRole.DATA_ANALYST)
    reviewer = login(client, db_session, UserRole.CLINICAL_REVIEWER)
    payload = {'model_version_id': str(UUID(int=1)), 'note': 'Review for synthetic software QA'}
    for headers in (admin, analyst):
        assert client.post('/api/v1/ml/model-approval', headers=headers, json=payload).status_code == 403
    assert client.post('/api/v1/ml/model-approval', headers=reviewer, json=payload).status_code == 422
    assert db_session.query(ModelDeployment).count() == 0


def test_followup_timestamp_roundtrip_and_blank_decision_notes(client, db_session):
    person = Patient(patient_reference='FOLLOWUP-TIME-QA', age=45, sex='unspecified')
    db_session.add(person)
    db_session.commit()
    reviewer = login(client, db_session, UserRole.CLINICAL_REVIEWER)
    case = client.post('/api/v1/review-cases', headers=reviewer, json={'patient_id': str(person.id)}).json()
    path = f"/api/v1/review-cases/{case['id']}/status"
    assert client.patch(path, headers=reviewer, json={'status': 'IN_REVIEW', 'note': '   '}).status_code == 422
    for status in ['IN_REVIEW', 'APPROVED']:
        assert client.patch(path, headers=reviewer, json={'status': status, 'note': 'Synthetic time roundtrip review'}).status_code == 200
    response = client.post('/api/v1/care-gaps', headers=reviewer, json={
        'patient_id': str(person.id), 'review_case_id': case['id'], 'category': 'QA_FOLLOW_UP',
        'description': 'Synthetic timestamp test', 'evidence_type': 'review_case', 'evidence_ref': case['id'],
        'recommended_actions': ['Demonstration follow-up'], 'follow_up_at': '2026-12-20T10:00:00+05:30',
    })
    assert response.status_code == 201, response.text
    assert response.json()['follow_up_at'] == '2026-12-20T04:30:00Z'
    saved = client.get(f"/api/v1/care-gaps/{response.json()['id']}", headers=reviewer).json()
    assert saved['follow_up_at'] == '2026-12-20T04:30:00Z'
