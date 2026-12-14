"""Opt-in PostgreSQL persistence checks, isolated to a temporary schema."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models import LabResult, Patient, User, UserRole

pytestmark = pytest.mark.postgres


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
