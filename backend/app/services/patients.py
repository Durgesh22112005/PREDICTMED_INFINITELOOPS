"""Patient access and paginated query helpers."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.patient import Patient


def get_patient_or_404(db: Session, patient_id: UUID) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def paginate_patients(
    db: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
    ckd_stage: str | None,
    sort_by: str,
    sort_order: str,
) -> tuple[list[Patient], int]:
    sort_columns = {
        "created_at": Patient.created_at,
        "patient_reference": Patient.patient_reference,
        "age": Patient.age,
        "ckd_stage": Patient.ckd_stage,
    }
    if sort_by not in sort_columns:
        raise HTTPException(status_code=422, detail="Unsupported sort_by field")
    statement = select(Patient)
    count_statement = select(func.count()).select_from(Patient)
    if search:
        condition = Patient.patient_reference.ilike(f"%{search.strip()}%")
        statement = statement.where(condition)
        count_statement = count_statement.where(condition)
    if ckd_stage:
        condition = Patient.ckd_stage == ckd_stage
        statement = statement.where(condition)
        count_statement = count_statement.where(condition)
    total = db.scalar(count_statement) or 0
    order_column = sort_columns[sort_by]
    statement = statement.order_by(order_column.desc() if sort_order == "desc" else order_column.asc())
    rows = list(db.scalars(statement.offset((page - 1) * page_size).limit(page_size)))
    return rows, total
