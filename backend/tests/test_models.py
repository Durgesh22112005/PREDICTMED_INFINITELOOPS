from datetime import datetime, timezone
from decimal import Decimal

from app.models import AuditLog, LabResult, Patient, User, UserRole


def test_initial_models_and_relationships(db_session) -> None:
    user = User(full_name="Synthetic Reviewer", email="reviewer@example.test", password_hash="not-a-real-password-hash", role=UserRole.CLINICAL_REVIEWER)
    patient = Patient(patient_reference="SYN-001", age=62, sex="unspecified", ckd_stage="G3a")
    result = LabResult(test_name="eGFR", test_value=Decimal("48.5"), unit="mL/min/1.73m2", observed_at=datetime(2025, 1, 1, tzinfo=timezone.utc), source="synthetic-fixture")
    patient.lab_results.append(result)
    user.audit_logs.append(AuditLog(action="fixture.created", entity_type="patient", entity_id="SYN-001"))
    db_session.add_all([user, patient])
    db_session.commit()

    assert patient.id is not None
    assert result.patient_id == patient.id
    assert result.patient.patient_reference == "SYN-001"
    assert user.audit_logs[0].actor_id == user.id
