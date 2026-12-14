"""Isolated SQLite fixtures for API and model tests."""

from collections.abc import Generator
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.config import get_settings
from app.core.security import hash_password
from app.main import create_app
from app.models import AuditLog, DataSource, Diagnosis, IngestionBatch, LabResult, Patient, PatientAssignment, User, UserRole, UserSession  # noqa: F401

TEST_PASSWORD = "Strong-test-password-47!"


@pytest.fixture(autouse=True)
def test_jwt_settings(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-key-with-more-than-32-bytes")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def create_user(db_session: Session, *, email: str, role: UserRole) -> User:
    user = User(
        full_name="Synthetic Test User",
        email=email,
        password_hash=hash_password(TEST_PASSWORD),
        role=role,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    if role in {UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER, UserRole.DATA_ANALYST}:
        for patient in db_session.query(Patient).all():
            db_session.add(PatientAssignment(patient_id=patient.id, user_id=user.id, assigned_by_id=user.id))
        db_session.commit()
    return user


def assign_test_patient(db_session: Session, patient: Patient) -> None:
    """Attach directly seeded synthetic patients to test reviewers/care managers."""
    for user in db_session.query(User).filter(User.role.in_([UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER, UserRole.DATA_ANALYST])).all():
        db_session.add(PatientAssignment(patient_id=patient.id, user_id=user.id, assigned_by_id=user.id))
    db_session.commit()


@pytest.fixture
def test_engine():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(test_engine) -> Generator[Session, None, None]:
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    with factory() as session:
        yield session


@pytest.fixture
def client(test_engine) -> Generator[TestClient, None, None]:
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)

    def override_get_db():
        with factory() as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application) as test_client:
        yield test_client
    application.dependency_overrides.clear()


@pytest.fixture(scope="session")
def postgres_engine():
    """Use an isolated temporary schema inside an explicitly named *_test database."""
    raw_url = os.environ.get("PREDICTMED_PG_TEST_URL")
    if not raw_url:
        pytest.skip("Set PREDICTMED_PG_TEST_URL to an isolated PostgreSQL *_test database")

    url = make_url(raw_url)
    if url.drivername != "postgresql+psycopg" or not (url.database or "").endswith("_test"):
        pytest.fail("PREDICTMED_PG_TEST_URL must use postgresql+psycopg and a database ending in _test")

    schema = f"pm_test_{uuid4().hex}"
    admin_engine = create_engine(url, pool_pre_ping=True)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"}, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()
