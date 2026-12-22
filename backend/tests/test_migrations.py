"""Migration safety test against populated Week 1 tables."""

import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import get_settings


def test_foundation_migration_preserves_existing_rows(monkeypatch) -> None:
    temporary_directory = Path(".pytest_temp")
    temporary_directory.mkdir(exist_ok=True)
    database_path = temporary_directory / "migration_preservation.sqlite"
    database_path.unlink(missing_ok=True)
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{database_path.as_posix()}")
    get_settings.cache_clear()
    config = Config("alembic.ini")

    try:
        command.upgrade(config, "0001_initial_schema")
        with closing(sqlite3.connect(database_path)) as connection:
            connection.execute(
                "INSERT INTO users (id, full_name, email, password_hash, role, is_active) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("1" * 32, "Synthetic User", "legacy@example.test", "old-hash", "CARE_MANAGER", 1),
            )
            connection.execute(
                "INSERT INTO patients (id, patient_reference, age, sex, ckd_stage) VALUES (?, ?, ?, ?, ?)",
                ("2" * 32, "SYN-LEGACY", 55, "unspecified", "G3a"),
            )
            connection.execute(
                "INSERT INTO lab_results "
                "(id, patient_id, test_name, test_value, unit, observed_at, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("3" * 32, "2" * 32, "eGFR", 45.0, "mL/min/1.73m2", "2024-01-01T00:00:00+00:00", "legacy-source"),
            )
            connection.execute(
                "INSERT INTO audit_logs (id, action, entity_type, entity_id) VALUES (?, ?, ?, ?)",
                ("4" * 32, "legacy.event", "patient", "SYN-LEGACY"),
            )
            connection.commit()

        command.upgrade(config, "head")

        with closing(sqlite3.connect(database_path)) as connection:
            assert connection.execute("SELECT email, role, auth_version FROM users").fetchone() == (
                "legacy@example.test", "CARE_MANAGER", 0
            )
            assert connection.execute("SELECT patient_reference FROM patients").fetchone() == ("SYN-LEGACY",)
            lab_row = connection.execute(
                "SELECT source, original_test_name, original_value, original_unit, original_observed_at "
                "FROM lab_results"
            ).fetchone()
            assert lab_row[0] == "legacy-source"
            assert lab_row[1] == "eGFR"
            assert Decimal(lab_row[2]) == Decimal("45")
            assert lab_row[3] == "mL/min/1.73m2"
            assert "2024-01-01" in lab_row[4]
            assert connection.execute("SELECT action FROM audit_logs").fetchone() == ("legacy.event",)
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0012_review_coordination",)
            intelligence_tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"validation_runs", "patient_features", "dataset_versions", "predictions", "explanations", "agent_definitions", "orchestration_runs", "agent_executions", "agent_steps", "agent_evidence", "agent_decisions", "review_cases", "review_actions", "care_gaps", "care_gap_actions", "interventions", "drift_events", "patient_assignments"}.issubset(intelligence_tables)
            assert {"corrected_by", "correction_provenance"}.issubset({row[1] for row in connection.execute("PRAGMA table_info(quarantined_records)")})
    finally:
        get_settings.cache_clear()
        database_path.unlink(missing_ok=True)
        temporary_directory.rmdir()
