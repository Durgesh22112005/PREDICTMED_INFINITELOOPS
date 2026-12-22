"""Patient CRUD, search, diagnosis, and longitudinal history APIs."""

from datetime import datetime, timezone
from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.core.database import get_db
from app.models.diagnosis import Diagnosis
from app.models.enums import UserRole
from app.models.patient import Patient
from app.models.patient_assignment import PatientAssignment
from app.models.user import User
from app.schemas.labs import LabResultRead
from app.schemas.patients import (
    DiagnosisCreate,
    DiagnosisRead,
    PatientCreate,
    PatientAssignmentCreate,
    PatientAssignmentRead,
    PatientHistory,
    PatientPage,
    PatientRead,
    PatientUpdate,
)
from app.services.audit import write_audit
from app.services.patients import ensure_patient_access, get_patient_or_404, paginate_patients

router = APIRouter(prefix="/patients", tags=["patients"])
READ_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)
WRITE_ROLES = (UserRole.ADMIN, UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER)


@router.post("", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
def create_patient(
    details: PatientCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> PatientRead:
    if actor.role != UserRole.CLINICAL_REVIEWER and details.ckd_stage:
        raise HTTPException(403, "Only a clinical reviewer can record CKD stage")
    patient = Patient(
        patient_reference=details.patient_reference.strip(),
        age=details.age,
        sex=details.sex.strip(),
        ckd_stage=details.ckd_stage.strip() if details.ckd_stage else None,
    )
    db.add(patient)
    try:
        db.flush()
        if actor.role != UserRole.ADMIN:
            db.add(PatientAssignment(patient_id=patient.id, user_id=actor.id, assigned_by_id=actor.id))
        write_audit(db, actor=actor, action="patient.created", entity_type="patient", entity_id=patient.id)
        db.commit()
        db.refresh(patient)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Patient reference already exists") from exc
    return patient


@router.get("", response_model=PatientPage)
def list_patients(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    ckd_stage: str | None = Query(default=None, max_length=10),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> PatientPage:
    patients, total = paginate_patients(
        db,
        page=page,
        page_size=page_size,
        search=search,
        ckd_stage=ckd_stage,
        sort_by=sort_by,
        sort_order=sort_order,
        user=actor,
    )
    return PatientPage(items=patients, total=total, page=page, page_size=page_size, pages=ceil(total / page_size))


@router.get("/search", response_model=PatientRead)
def search_patient(
    patient_reference: str = Query(min_length=1, max_length=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> PatientRead:
    patient = db.scalar(select(Patient).where(Patient.patient_reference == patient_reference.strip()))
    if patient is None or (actor.role != UserRole.ADMIN and db.scalar(select(PatientAssignment.id).where(
        PatientAssignment.patient_id == patient.id,
        PatientAssignment.user_id == actor.id,
        PatientAssignment.is_active.is_(True),
    )) is None):
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.get("/{patient_id}", response_model=PatientRead)
def get_patient(
    patient_id: UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> PatientRead:
    return ensure_patient_access(db, actor, patient_id)


@router.patch("/{patient_id}", response_model=PatientRead)
def update_patient(
    patient_id: UUID,
    changes: PatientUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*WRITE_ROLES)),
) -> PatientRead:
    patient = ensure_patient_access(db, actor, patient_id)
    if "ckd_stage" in changes.model_fields_set and actor.role != UserRole.CLINICAL_REVIEWER:
        raise HTTPException(403, "Only a clinical reviewer can change CKD stage")
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(patient, field, value.strip() if isinstance(value, str) else value)
    write_audit(db, actor=actor, action="patient.updated", entity_type="patient", entity_id=patient.id)
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/{patient_id}/history", response_model=PatientHistory)
def patient_history(
    patient_id: UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*READ_ROLES)),
) -> PatientHistory:
    patient = ensure_patient_access(db, actor, patient_id)
    diagnoses = list(db.scalars(select(Diagnosis).where(Diagnosis.patient_id == patient_id).order_by(Diagnosis.diagnosed_at.asc().nullsfirst())))
    lab_results = sorted(patient.lab_results, key=lambda result: result.observed_at)
    return PatientHistory(patient=patient, diagnoses=diagnoses, lab_results=lab_results)


@router.post("/{patient_id}/diagnoses", response_model=DiagnosisRead, status_code=status.HTTP_201_CREATED)
def add_diagnosis(
    patient_id: UUID,
    details: DiagnosisCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.CLINICAL_REVIEWER)),
) -> DiagnosisRead:
    patient = ensure_patient_access(db, actor, patient_id)
    diagnosed_at = details.diagnosed_at
    if diagnosed_at is not None and diagnosed_at.tzinfo is None:
        diagnosed_at = diagnosed_at.replace(tzinfo=timezone.utc)
    elif diagnosed_at is not None:
        diagnosed_at = diagnosed_at.astimezone(timezone.utc)
    diagnosis = Diagnosis(
        patient_id=patient.id,
        code=details.code,
        description=details.description.strip(),
        diagnosed_at=diagnosed_at,
        source=details.source,
    )
    db.add(diagnosis)
    db.flush()
    write_audit(db, actor=actor, action="patient.diagnosis_added", entity_type="diagnosis", entity_id=diagnosis.id)
    db.commit()
    db.refresh(diagnosis)
    return diagnosis


@router.get("/{patient_id}/assignments", response_model=list[PatientAssignmentRead])
def list_patient_assignments(
    patient_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[PatientAssignment]:
    get_patient_or_404(db, patient_id)
    return list(db.scalars(select(PatientAssignment).where(PatientAssignment.patient_id == patient_id).order_by(PatientAssignment.assigned_at)))


@router.post("/{patient_id}/assignments", response_model=PatientAssignmentRead, status_code=status.HTTP_201_CREATED)
def assign_patient(
    patient_id: UUID,
    details: PatientAssignmentCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> PatientAssignment:
    get_patient_or_404(db, patient_id)
    user = db.get(User, details.user_id)
    if user is None or not user.is_active or user.role not in {UserRole.CLINICAL_REVIEWER, UserRole.CARE_MANAGER, UserRole.DATA_ANALYST}:
        raise HTTPException(status_code=422, detail="Assignment target must be an active reviewer, care manager, or data analyst")
    assignment = db.scalar(select(PatientAssignment).where(
        PatientAssignment.patient_id == patient_id, PatientAssignment.user_id == user.id
    ))
    if assignment is None:
        assignment = PatientAssignment(patient_id=patient_id, user_id=user.id, assigned_by_id=actor.id)
        db.add(assignment)
    else:
        assignment.is_active = True
        assignment.revoked_at = None
        assignment.assigned_at = datetime.now(timezone.utc)
        assignment.assigned_by_id = actor.id
    write_audit(db, actor=actor, action="patient.assignment_created", entity_type="patient", entity_id=patient_id,
                metadata={"assigned_user_id": str(user.id)})
    db.commit()
    db.refresh(assignment)
    return assignment


@router.delete("/{patient_id}/assignments/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_patient_assignment(
    patient_id: UUID,
    user_id: UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN)),
) -> None:
    get_patient_or_404(db, patient_id)
    assignment = db.scalar(select(PatientAssignment).where(
        PatientAssignment.patient_id == patient_id, PatientAssignment.user_id == user_id,
        PatientAssignment.is_active.is_(True),
    ))
    if assignment is None:
        raise HTTPException(status_code=404, detail="Patient assignment not found")
    assignment.is_active = False
    assignment.revoked_at = datetime.now(timezone.utc)
    write_audit(db, actor=actor, action="patient.assignment_revoked", entity_type="patient", entity_id=patient_id,
                metadata={"assigned_user_id": str(user_id)})
    db.commit()


@router.get("/{patient_id}/care-team")
def care_team(patient_id: UUID, db: Session = Depends(get_db), actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.CLINICAL_REVIEWER))):
    ensure_patient_access(db, actor, patient_id)
    assigned_users = select(PatientAssignment.user_id).where(
        PatientAssignment.patient_id == patient_id, PatientAssignment.is_active.is_(True))
    users = db.scalars(select(User).where(User.is_active.is_(True),
        (User.role == UserRole.ADMIN) | ((User.id.in_(assigned_users)) &
        User.role.in_([UserRole.CARE_MANAGER, UserRole.CLINICAL_REVIEWER]))).order_by(User.full_name, User.id))
    return [{"id": str(user.id), "full_name": user.full_name, "role": user.role} for user in users]
