"""Isolated SQLite fixtures for API and model tests."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.config import get_settings
from app.core.security import hash_password
from app.main import create_app
from app.models import AuditLog, DataSource, Diagnosis, IngestionBatch, LabResult, Patient, User, UserRole, UserSession  # noqa: F401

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
    return user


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
