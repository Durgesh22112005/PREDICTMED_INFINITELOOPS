"""Negative paths and source access from the Phase 4 completeness audit."""
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models import AuditLog, LabResult, Patient, UserRole
from app.models.governance import CareGap
from app.models.intelligence import PatientFeature, Prediction, ValidationIssue, ValidationRun
from app.models.agent_orchestration import AgentExecution, OrchestrationRun
from app.services.agents import ensure_agent_definitions
from tests.test_governance_api import auth, patient


def make_case(client, headers, person, approve=False):
    case = client.post('/api/v1/review-cases', headers=headers, json={'patient_id': str(person.id)}).json()
    if approve:
        for status in ('IN_REVIEW', 'APPROVED'):
            response = client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=headers,
                                    json={'status': status, 'note': 'Synthetic human review'})
            assert response.status_code == 200, response.text
    return case


def gap_request(person, case, **extra):
    return {'patient_id': str(person.id), 'category': 'SOFTWARE_QA', 'description': 'Synthetic coordination',
            'evidence_type': 'review_case', 'evidence_ref': case['id'],
            'recommended_actions': ['Contact synthetic care team'], **extra}


def test_review_evidence_infers_dependency_and_rejects_conflicting_links(client, db_session):
    person = patient(db_session, 'SYN-GOV-LINK')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-link')
    pending = make_case(client, admin, person)
    assert client.post('/api/v1/care-gaps', headers=admin, json=gap_request(person, pending)).status_code == 409
    approved = make_case(client, admin, person, approve=True)
    conflicting = gap_request(person, approved, review_case_id=pending['id'])
    assert client.post('/api/v1/care-gaps', headers=admin, json=conflicting).status_code == 422
    created = client.post('/api/v1/care-gaps', headers=admin, json=gap_request(person, approved))
    assert created.status_code == 201, created.text
    assert created.json()['review_case_id'] == approved['id']
    path = '/api/v1/care-gaps/' + created.json()['id']
    assert client.post(path + '/approval', headers=admin, json={'decision': 'APPROVED', 'note': 'Human approved'}).status_code == 200
    assert client.patch(f"/api/v1/review-cases/{approved['id']}/status", headers=admin,
                        json={'status': 'ESCALATED', 'note': 'Revisit evidence'}).status_code == 200
    assert client.patch(path, headers=admin, json={'status': 'IN_PROGRESS'}).status_code == 409
    assert client.post(path + '/interventions', headers=admin, json={'description': 'Blocked pending review'}).status_code == 409


def test_legacy_evidence_only_gap_still_requires_approved_review(client, db_session):
    person = patient(db_session, 'SYN-GOV-LEGACY-LINK')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-legacy')
    case = make_case(client, admin, person)
    # Reproduce an older persisted gap without its explicit relationship.
    gap = CareGap(patient_id=person.id, category='LEGACY_QA', description='Legacy synthetic suggestion',
                  evidence_type='review_case', evidence_ref=case['id'], recommended_actions=['Review evidence'],
                  approval_status='APPROVED')
    db_session.add(gap); db_session.commit()
    path = f'/api/v1/care-gaps/{gap.id}'
    assert client.patch(path, headers=admin, json={'status': 'IN_PROGRESS'}).status_code == 409
    assert client.post(path + '/interventions', headers=admin, json={'description': 'Blocked legacy action'}).status_code == 409


def test_case_access_applies_to_gap_links_and_evidence_viewer(client, db_session):
    person = patient(db_session, 'SYN-GOV-CASE-SCOPE')
    first = auth(client, db_session, UserRole.CARE_MANAGER, 'regression-first')
    other = auth(client, db_session, UserRole.CARE_MANAGER, 'regression-other')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-scope-admin')
    case = make_case(client, first, person)
    assert client.post('/api/v1/care-gaps', headers=other, json=gap_request(person, case)).status_code == 403
    assert client.post('/api/v1/care-gaps', headers=other,
                       json=gap_request(person, case, review_case_id=case['id'])).status_code == 403
    # An old gap can be accessible while its source case remains restricted.
    from app.models import User
    other_user = db_session.scalar(select(User).where(User.email == 'phase4-regression-other@example.com'))
    gap = CareGap(patient_id=person.id, created_by=other_user.id, category='LEGACY_QA', description='Legacy scope fixture',
                  evidence_type='review_case', evidence_ref=case['id'], recommended_actions=['Review evidence'])
    db_session.add(gap); db_session.commit()
    assert client.get(f'/api/v1/care-gaps/{gap.id}/evidence', headers=other).status_code == 403
    assert client.get(f'/api/v1/care-gaps/{gap.id}/evidence', headers=first).status_code == 403
    assert client.get(f'/api/v1/care-gaps/{gap.id}/evidence', headers=admin).status_code == 200


def test_null_actions_rejected_before_commit_and_omission_preserves_actions(client, db_session):
    person = patient(db_session, 'SYN-GOV-NULL')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-null')
    case = make_case(client, admin, person, approve=True)
    gap = client.post('/api/v1/care-gaps', headers=admin, json=gap_request(person, case)).json()
    path = '/api/v1/care-gaps/' + gap['id']
    for value in (None, [], ['  ']):
        assert client.patch(path, headers=admin, json={'recommended_actions': value}).status_code == 422
        assert client.get(path, headers=admin).json()['recommended_actions'] == ['Contact synthetic care team']
    assert client.patch(path, headers=admin, json={'follow_up_at': None}).status_code == 200
    assert client.get(path, headers=admin).json()['recommended_actions'] == ['Contact synthetic care team']


@pytest.mark.parametrize('kind', ['lab_result', 'validation_issue', 'validation_run', 'patient_feature',
                                  'prediction', 'orchestration_run', 'agent_execution', 'review_case'])
def test_care_gap_evidence_source_types_and_role_checks(client, db_session, kind):
    person = patient(db_session, 'SYN-GOV-EVIDENCE-' + kind)
    admin = auth(client, db_session, UserRole.ADMIN, 'source-' + kind)
    analyst = auth(client, db_session, UserRole.DATA_ANALYST, 'source-analyst-' + kind)
    lab = LabResult(patient_id=person.id, test_name='eGFR', test_value=52, unit='mL/min/1.73m2',
                    observed_at=datetime.now(timezone.utc), source='SYNTHETIC_GOV_QA')
    run = ValidationRun(scope='all', missing_data_summary={'patients_missing_required_analytes': {
        str(person.id): ['eGFR'], 'SYN-OTHER-PRIVATE-ID': ['potassium']}})
    feature = PatientFeature(patient_id=person.id, feature_name='egfr_latest', value=52,
                             status='available', definition_version='1.1', source_lab_ids=[])
    prediction = Prediction(patient_id=person.id, status='NOT_CONFIGURED', result={'human_review_required': True})
    orchestration = OrchestrationRun(patient_id=person.id, idempotency_key='source-' + uuid4().hex,
                                     status='COMPLETED', summary={'human_review_required': True})
    db_session.add_all([lab, run, feature, prediction, orchestration]); db_session.flush()
    issue = ValidationIssue(run_id=run.id, lab_result_id=lab.id, category='data_entry', code='QA_ISSUE',
                            severity='warning', message='Synthetic source review')
    definitions = ensure_agent_definitions(db_session)
    execution = AgentExecution(patient_id=person.id, agent_id=definitions['trend_shift'].id,
                                orchestration_run_id=orchestration.id, status='COMPLETED',
                                output_data={'human_review_required': True})
    db_session.add_all([issue, execution]); db_session.commit()
    case = make_case(client, admin, person, approve=True)
    refs = {'lab_result': lab.id, 'validation_run': run.id, 'validation_issue': issue.id,
            'patient_feature': feature.id, 'prediction': prediction.id, 'orchestration_run': orchestration.id,
            'agent_execution': execution.id, 'review_case': case['id']}
    request = gap_request(person, case, evidence_type=kind, evidence_ref=str(refs[kind]))
    gap = client.post('/api/v1/care-gaps', headers=admin, json=request)
    assert gap.status_code == 201, gap.text
    path = '/api/v1/care-gaps/' + gap.json()['id'] + '/evidence'
    response = client.get(path, headers=admin)
    assert response.status_code == 200, response.text
    assert response.json()['record']['id'] == str(refs[kind])
    assert 'SYN-OTHER-PRIVATE-ID' not in response.text
    assert client.get(path, headers=analyst).status_code == 403
    assert db_session.scalar(select(AuditLog.id).where(AuditLog.action == 'care_gap.evidence_retrieved'))


def test_rejection_branches_and_escalated_review_block_action_approval(client, db_session):
    person = patient(db_session, 'SYN-GOV-REJECTIONS')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-rejection')
    case = make_case(client, admin, person)
    for status in ('IN_REVIEW', 'REJECTED', 'ESCALATED', 'APPROVED'):
        assert client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=admin,
                            json={'status': status, 'note': 'Synthetic decision branch'}).status_code == 200
    gap = client.post('/api/v1/care-gaps', headers=admin, json=gap_request(person, case)).json()
    path = '/api/v1/care-gaps/' + gap['id']
    assert client.post(path + '/approval', headers=admin, json={'decision': 'REJECTED', 'note': 'Rejected suggestion'}).status_code == 200
    assert client.post(path + '/interventions', headers=admin, json={'description': 'Rejected gap'}).status_code == 409
    gap = client.post('/api/v1/care-gaps', headers=admin, json=gap_request(person, case)).json()
    path = '/api/v1/care-gaps/' + gap['id']
    assert client.post(path + '/approval', headers=admin, json={'decision': 'APPROVED', 'note': 'Approved suggestion'}).status_code == 200
    action = client.post(path + '/interventions', headers=admin, json={'description': 'Synthetic proposed action'}).json()
    endpoint = path + '/interventions/' + action['id']
    client.patch(f"/api/v1/review-cases/{case['id']}/status", headers=admin, json={'status': 'ESCALATED', 'note': 'Review reopened'})
    assert client.post(endpoint + '/decision', headers=admin, json={'decision': 'APPROVED', 'note': 'Must wait for review'}).status_code == 409
    assert client.post(endpoint + '/decision', headers=admin, json={'decision': 'REJECTED', 'note': 'Resolve pending action'}).status_code == 200
    assert client.post(endpoint + '/complete', headers=admin, json={'note': 'Cannot complete rejection'}).status_code == 409
    assert client.patch(path, headers=admin, json={'status': 'CLOSED'}).status_code == 200


def test_admin_assignment_and_removal_in_care_team(client, db_session):
    person = patient(db_session, 'SYN-GOV-ADMIN-ASSIGNMENT')
    admin = auth(client, db_session, UserRole.ADMIN, 'regression-assignment')
    members = client.get(f'/api/v1/patients/{person.id}/care-team', headers=admin).json()
    admin_id = next(row['id'] for row in members if row['role'] == 'ADMIN')
    case = make_case(client, admin, person)
    path = f"/api/v1/review-cases/{case['id']}/assign"
    assert client.post(path, headers=admin, json={'reviewer_id': admin_id}).json()['assigned_reviewer_id'] == admin_id
    assert client.post(path, headers=admin, json={'reviewer_id': None}).json()['assigned_reviewer_id'] is None
