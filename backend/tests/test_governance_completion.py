"""Governance scope, decisions, monitoring privacy, and audit filtering."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select

from app.models import Patient, User, UserRole
from app.models.governance import ReviewCase
from app.models.intelligence import ValidationRun
from tests.test_governance_api import auth, patient


def test_review_coordination_assignment_scopes_notes_evidence_and_summary(client, db_session):
    person = patient(db_session, "SYN-COORDINATION")
    admin = auth(client, db_session, UserRole.ADMIN, "scope-admin")
    first = auth(client, db_session, UserRole.CARE_MANAGER, "scope-first")
    second = auth(client, db_session, UserRole.CARE_MANAGER, "scope-second")
    case = client.post('/api/v1/review-cases', headers=first, json={'patient_id': str(person.id)}).json()
    path = f"/api/v1/review-cases/{case['id']}"
    for suffix in ('', '/notes', '/history', '/evidence'):
        assert client.get(path + suffix, headers=second).status_code == 403
    assert client.get('/api/v1/review-cases', headers=second).json() == []
    assert client.get('/api/v1/care-workflow/summary', headers=second).json()['reviews'] == {}
    user = db_session.scalar(select(User).where(User.email == 'phase4-scope-second@example.com'))
    assert client.post(path + '/assign', headers=first, json={'care_manager_id': str(user.id)}).status_code == 403
    assigned = client.post(path + '/assign', headers=admin, json={'care_manager_id': str(user.id)})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()['assigned_care_manager_id'] == str(user.id)
    assert client.post(path + '/notes', headers=second, json={'note': 'Synthetic coordination note'}).status_code == 201
    assert client.get(path + '/notes', headers=second).json()[0]['note'] == 'Synthetic coordination note'
    assert client.get('/api/v1/care-workflow/summary', headers=second).json()['reviews'] == {'PENDING': 1}
    assert client.post(path + '/assign', headers=admin, json={'care_manager_id': None}).status_code == 200
    assert client.get(path + '/notes', headers=second).status_code == 403
    assert client.post(path + '/assign', headers=admin, json={}).status_code == 422
    assert db_session.get(ReviewCase, UUID(case['id'])) is not None


def test_admin_human_decision_and_complete_followup_history(client, db_session):
    person = patient(db_session, "SYN-ADMIN-REVIEW")
    admin = auth(client, db_session, UserRole.ADMIN, "decision-admin")
    care = auth(client, db_session, UserRole.CARE_MANAGER, "decision-care")
    case = client.post('/api/v1/review-cases', headers=care, json={'patient_id': str(person.id)}).json()
    path = f"/api/v1/review-cases/{case['id']}"
    for status in ('IN_REVIEW', 'APPROVED'):
        assert client.patch(path + '/status', headers=admin, json={'status': status, 'note': 'Admin human evidence decision'}).status_code == 200
    assert client.get(path + '/evidence', headers=admin).json()['prediction'] is None
    gap = client.post('/api/v1/care-gaps', headers=care, json={'patient_id': str(person.id), 'review_case_id': case['id'], 'category': 'COORDINATION', 'description': 'Synthetic followup', 'evidence_type': 'review_case', 'evidence_ref': case['id'], 'recommended_actions': ['Contact care team']}).json()
    path = f"/api/v1/care-gaps/{gap['id']}"
    assert client.post(path + '/approval', headers=care, json={'decision': 'APPROVED', 'note': 'Unauthorized'}).status_code == 403
    assert client.post(path + '/approval', headers=admin, json={'decision': 'APPROVED', 'note': 'Admin reviewed proposal'}).status_code == 200
    action = client.post(path + '/interventions', headers=care, json={'description': 'Contact synthetic care team'}).json()
    endpoint = path + f"/interventions/{action['id']}"
    assert client.patch(path, headers=care, json={'status': 'CLOSED'}).status_code == 409
    assert client.post(endpoint + '/decision', headers=admin, json={'decision': 'APPROVED', 'note': 'Admin approved coordination'}).status_code == 200
    assert client.post(endpoint + '/complete', headers=care, json={'note': 'Recorded synthetic contact'}).status_code == 200
    for status in ('IN_PROGRESS', 'COMPLETED', 'CLOSED'):
        assert client.patch(path, headers=care, json={'status': status, 'note': 'Synthetic transition'}).status_code == 200
    assert client.post(path + '/interventions', headers=care, json={'description': 'Closed gap'}).status_code == 409
    history = client.get(path + '/history', headers=care).json()
    assert {'SUGGESTION_REVIEWED', 'INTERVENTION_REVIEWED', 'INTERVENTION_COMPLETED'} <= {row['action'] for row in history}
    assert all(row['actor_id'] and row['created_at'] for row in history)


def test_monitoring_privacy_role_matrix_and_audit_filters(client, db_session):
    person = patient(db_session, 'SYN-MONITORING-PRIVACY')
    actors = {role: auth(client, db_session, role, 'monitor-' + role.value.lower()) for role in UserRole}
    db_session.add(ValidationRun(scope=str(person.id), validation_status='COMPLETED', records_checked=0,
                                 issues_found=0, started_at=datetime.now(timezone.utc)))
    db_session.commit()
    for role, headers in actors.items():
        assert client.get('/api/v1/monitoring/data', headers=headers).status_code == (403 if role == UserRole.CARE_MANAGER else 200)
        expected = 200 if role in {UserRole.ADMIN, UserRole.DATA_ANALYST} else 403
        for endpoint in ('models', 'drift-events'):
            assert client.get('/api/v1/monitoring/' + endpoint, headers=headers).status_code == expected
        assert client.get('/api/v1/monitoring/audit-logs', headers=headers).status_code == (200 if role == UserRole.ADMIN else 403)
    response = client.get('/api/v1/monitoring/data', headers=actors[UserRole.DATA_ANALYST])
    assert str(person.id) not in response.text and person.patient_reference not in response.text
    admin = actors[UserRole.ADMIN]
    created = client.post('/api/v1/review-cases', headers={**admin, 'X-Correlation-ID': 'governance-filter-check'}, json={'patient_id': str(person.id)})
    assert created.status_code == 201
    logs = client.get('/api/v1/monitoring/audit-logs', headers=admin, params={'action': 'review.created', 'correlation_id': 'governance-filter-check', 'limit': 1}).json()
    assert len(logs) == 1 and logs[0]['actor_name']
    assert client.get('/api/v1/monitoring/audit-logs', headers=admin, params={'actor_id': logs[0]['actor_id'], 'since': '2100-01-01T00:00:00Z'}).json() == []
    assert client.get('/api/v1/monitoring/audit-logs', headers=admin, params={'correlation_id': 'unmatched'}).json() == []

