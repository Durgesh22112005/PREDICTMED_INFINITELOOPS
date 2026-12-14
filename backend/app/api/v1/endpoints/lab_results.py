"""Laboratory observation and CSV ingestion APIs."""

from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.ingestion_batch import IngestionBatch
from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.user import User
from app.schemas.labs import (
    IngestionBatchPage,
    IngestionBatchRead,
    LabObservationCreate,
    LabResultPage,
    LabResultRead,
)
from app.services.patients import ensure_patient_access
from app.services.audit import write_audit
from app.services.ingestion import ensure_manual_source, process_csv_upload
from app.services.lab_validation import normalize_test_name, parse_observed_at, parse_positive_decimal, validate_unit

router = APIRouter(prefix="/lab-results", tags=["laboratory observations"])
READ_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)
WRITE_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER)


@router.post("", response_model=LabResultRead, status_code=status.HTTP_201_CREATED)
def create_observation(
    details: LabObservationCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> LabResultRead:
    patient = ensure_patient_access(db, actor, details.patient_id)
    try:
        canonical_test = normalize_test_name(details.test_name)
        validate_unit(canonical_test, details.unit)
        test_value = parse_positive_decimal(details.test_value)
        observed_at = parse_observed_at(details.observed_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    source = ensure_manual_source(db, actor, details.source.strip())
    result = LabResult(
        patient_id=patient.id,
        test_name=canonical_test,
        test_value=test_value,
        unit=details.unit,
        observed_at=observed_at,
        source=details.source.strip(),
        original_test_name=details.test_name,
        original_value=str(details.test_value),
        original_unit=details.unit,
        original_observed_at=details.observed_at.isoformat(),
        data_source_id=source.id,
    )
    db.add(result)
    db.flush()
    write_audit(db, actor=actor, action="lab.observation_created", entity_type="lab_result", entity_id=result.id)
    db.commit()
    db.refresh(result)
    return result


@router.get("/ingestion-batches", response_model=IngestionBatchPage)
def list_ingestion_batches(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> IngestionBatchPage:
    statement = select(IngestionBatch)
    count_statement = select(func.count()).select_from(IngestionBatch)
    if actor.role != UserRole.ADMIN:
        statement = statement.where(IngestionBatch.initiated_by == actor.id)
        count_statement = count_statement.where(IngestionBatch.initiated_by == actor.id)
    total = db.scalar(count_statement) or 0
    items = list(
        db.scalars(
            statement
            .order_by(IngestionBatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return IngestionBatchPage(items=items, total=total, page=page, page_size=page_size, pages=ceil(total / page_size))


@router.get("/ingestion-batches/{batch_id}", response_model=IngestionBatchRead)
def get_ingestion_batch(
    batch_id: UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> IngestionBatchRead:
    batch = db.get(IngestionBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Ingestion batch not found")
    if actor.role != UserRole.ADMIN and batch.initiated_by != actor.id:
        raise HTTPException(status_code=404, detail="Ingestion batch not found")
    return batch


@router.post("/ingest/csv", response_model=IngestionBatchRead, status_code=status.HTTP_201_CREATED)
def ingest_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> IngestionBatchRead:
    return process_csv_upload(db, actor, file)


@router.get("/patient/{patient_id}", response_model=LabResultPage)
def patient_lab_history(
    patient_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    test_name: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> LabResultPage:
    ensure_patient_access(db, actor, patient_id)
    statement = select(LabResult).where(LabResult.patient_id == patient_id)
    count_statement = select(func.count()).select_from(LabResult).where(LabResult.patient_id == patient_id)
    if test_name:
        statement = statement.where(LabResult.test_name.ilike(test_name.strip()))
        count_statement = count_statement.where(LabResult.test_name.ilike(test_name.strip()))
    total = db.scalar(count_statement) or 0
    items = list(
        db.scalars(
            statement.order_by(LabResult.observed_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    )
    return LabResultPage(items=items, total=total, page=page, page_size=page_size, pages=ceil(total / page_size))


@router.get("/{lab_result_id}", response_model=LabResultRead)
def get_observation(
    lab_result_id: UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> LabResultRead:
    result = db.get(LabResult, lab_result_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Laboratory observation not found")
    ensure_patient_access(db, actor, result.patient_id)
    return result
