"""Pandas-based CSV laboratory ingestion with row-level error reporting."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import PurePath

import pandas as pd
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.models.data_source import DataSource
from app.models.ingestion_batch import IngestionBatch
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.patient_assignment import PatientAssignment
from app.models.enums import UserRole
from app.models.user import User
from app.services.audit import write_audit
from app.services.lab_validation import normalize_test_name, parse_observed_at, parse_positive_decimal, validate_unit

REQUIRED_COLUMNS = {"patient_reference", "test_name", "test_value", "unit", "observed_at", "source"}


def _get_csv_source(db: Session, actor: User) -> DataSource:
    source = db.scalar(select(DataSource).where(DataSource.name == "CSV upload", DataSource.source_type == "CSV"))
    if source is None:
        source = DataSource(name="CSV upload", source_type="CSV", created_by=actor.id)
        db.add(source)
        db.flush()
    return source


def _new_batch(db: Session, upload: UploadFile, actor: User) -> IngestionBatch:
    source = _get_csv_source(db, actor)
    batch = IngestionBatch(
        data_source_id=source.id,
        initiated_by=actor.id,
        file_name=PurePath(upload.filename or "upload.csv").name[:255],
        status="PROCESSING",
        total_records=0,
        accepted_records=0,
        failed_records=0,
    )
    db.add(batch)
    db.flush()
    return batch


def _fail_batch(db: Session, batch: IngestionBatch, message: str) -> IngestionBatch:
    batch.status = "FAILED"
    batch.total_records = max(1, batch.total_records)
    batch.accepted_records = 0
    batch.failed_records = batch.total_records
    batch.error_report = [{"row_number": 0, "errors": [message]}]
    batch.completed_at = datetime.now(timezone.utc)
    write_audit(db, actor=db.get(User, batch.initiated_by), action="lab.csv_ingestion_failed",
                entity_type="ingestion_batch", entity_id=batch.id,
                metadata={"status": batch.status, "accepted_records": 0, "failed_records": batch.failed_records})
    db.commit()
    db.refresh(batch)
    return batch


def process_csv_upload(db: Session, actor: User, upload: UploadFile) -> IngestionBatch:
    batch = _new_batch(db, upload, actor)
    db.commit()
    db.refresh(batch)

    batch_id = batch.id
    try:
        return _process_csv_rows(db, actor, upload, batch)
    except (SQLAlchemyError, OSError):
        db.rollback()
        batch = db.get(IngestionBatch, batch_id)
        if batch.status != "PROCESSING":
            return batch
        return _fail_batch(db, batch, "Import could not be stored; no observation rows from this batch were committed")


def _process_csv_rows(db: Session, actor: User, upload: UploadFile, batch: IngestionBatch) -> IngestionBatch:
    max_bytes = get_settings().max_csv_upload_bytes
    content = upload.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        return _fail_batch(db, batch, f"File exceeds the {max_bytes}-byte upload limit")
    if not (upload.filename or "").casefold().endswith(".csv"):
        return _fail_batch(db, batch, "Upload must be a .csv file")
    try:
        frame = pd.read_csv(BytesIO(content), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except (UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError, ValueError):
        return _fail_batch(db, batch, "CSV could not be parsed as UTF-8 with a valid header")

    frame.columns = [str(column).strip().lstrip("\ufeff").casefold() for column in frame.columns]
    missing = sorted(REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        batch.total_records = 1
        batch.failed_records = 1
        batch.status = "FAILED"
        batch.error_report = [{"row_number": 0, "errors": [f"Missing required columns: {', '.join(missing)}"]}]
        batch.completed_at = datetime.now(timezone.utc)
        write_audit(db, actor=actor, action="lab.csv_ingestion_failed", entity_type="ingestion_batch",
                    entity_id=batch.id, metadata={"status": batch.status, "missing_column_count": len(missing),
                                                  "accepted_records": 0, "failed_records": 1})
        db.commit()
        db.refresh(batch)
        return batch

    batch.total_records = len(frame.index)
    references = {str(value).strip() for value in frame["patient_reference"] if str(value).strip()}
    patients = {
        patient.patient_reference: patient.id
        for patient in db.scalars(select(Patient).where(Patient.patient_reference.in_(references)))
    } if references else {}
    allowed_patient_ids = None
    if actor.role != UserRole.ADMIN:
        allowed_patient_ids = set(db.scalars(select(PatientAssignment.patient_id).where(
            PatientAssignment.user_id == actor.id,
            PatientAssignment.is_active.is_(True),
            PatientAssignment.patient_id.in_(patients.values()),
        ))) if patients else set()
    issues: list[dict] = []
    accepted: list[LabResult] = []

    for index, row in frame.iterrows():
        values = {key: str(row.get(key, "")) for key in REQUIRED_COLUMNS}
        errors: list[str] = []
        limits = {"test_name": 100, "test_value": 100, "unit": 40, "observed_at": 100, "source": 200}
        for key, limit in limits.items():
            if len(values[key]) > limit:
                errors.append(f"{key} exceeds {limit} characters")
        patient_reference = values["patient_reference"].strip()
        patient_id = patients.get(patient_reference)
        if patient_id is None:
            errors.append("Unknown or missing patient_reference")
        elif allowed_patient_ids is not None and patient_id not in allowed_patient_ids:
            errors.append("User is not assigned to this patient")
        try:
            canonical_test = normalize_test_name(values["test_name"])
            validate_unit(canonical_test, values["unit"])
            decimal_value = parse_positive_decimal(values["test_value"])
            observed_at = parse_observed_at(values["observed_at"])
        except ValueError as exc:
            errors.append(str(exc))
            canonical_test = values["test_name"][:100]
            decimal_value = None
            observed_at = None
        if not values["source"].strip():
            errors.append("source is required")
        if errors:
            issues.append({"row_number": int(index) + 2, "errors": errors, "values": values})
            continue
        accepted.append(
            LabResult(
                patient_id=patient_id,
                test_name=canonical_test,
                test_value=decimal_value,
                unit=values["unit"],
                observed_at=observed_at,
                source=values["source"],
                original_test_name=values["test_name"],
                original_value=values["test_value"],
                original_unit=values["unit"],
                original_observed_at=values["observed_at"],
                data_source_id=batch.data_source_id,
                ingestion_batch_id=batch.id,
            )
        )

    db.add_all(accepted)
    batch.accepted_records = len(accepted)
    batch.failed_records = len(issues)
    batch.error_report = issues or None
    batch.status = "COMPLETED_WITH_ERRORS" if issues and accepted else "FAILED" if issues else "COMPLETED"
    batch.completed_at = datetime.now(timezone.utc)
    write_audit(db, actor=actor, action="lab.csv_ingested", entity_type="ingestion_batch", entity_id=batch.id,
                metadata={"status": batch.status, "total_records": batch.total_records,
                          "accepted_records": batch.accepted_records, "failed_records": batch.failed_records})
    db.commit()
    db.refresh(batch)
    return batch


def ensure_manual_source(db: Session, actor: User, source_name: str) -> DataSource:
    source = db.scalar(
        select(DataSource).where(DataSource.name == source_name, DataSource.source_type == "MANUAL")
    )
    if source is None:
        source = DataSource(name=source_name, source_type="MANUAL", created_by=actor.id)
        db.add(source)
        db.flush()
    return source
