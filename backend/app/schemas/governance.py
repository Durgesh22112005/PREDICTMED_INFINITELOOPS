"""Validated API contracts for reviews, care gaps, interventions, and monitoring."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.schemas.common import UTCRead

from pydantic import BaseModel, ConfigDict, Field, field_validator




class NoteRequest(BaseModel):
    @field_validator('note', check_fields=False)
    @classmethod
    def require_nonblank_note(cls, value):
        if not value.strip():
            raise ValueError('A meaningful note is required')
        return value.strip()


ReviewStatus = Literal["PENDING", "IN_REVIEW", "APPROVED", "REJECTED", "ESCALATED"]
CareGapStatus = Literal["OPEN", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "CLOSED"]


class MeaningfulText(BaseModel):
    @field_validator('title', 'category', 'description', 'evidence_type', 'evidence_ref', 'recommended_actions', check_fields=False)
    @classmethod
    def meaningful_text(cls, value):
        if value is None:
            return value
        values = value if isinstance(value, list) else [value]
        if any(not item.strip() for item in values):
            raise ValueError('Text must contain meaningful content')
        return [item.strip() for item in values] if isinstance(value, list) else value.strip()


class ReviewCaseCreate(MeaningfulText):
    patient_id: UUID
    orchestration_run_id: UUID | None = None
    prediction_id: UUID | None = None
    title: str = Field(default="Clinical review", min_length=1, max_length=200)


class ReviewAssignment(BaseModel):
    reviewer_id: UUID | None = None
    care_manager_id: UUID | None = None
    note: str | None = Field(default=None, max_length=2000)


class ReviewStatusUpdate(NoteRequest):
    status: ReviewStatus
    note: str = Field(min_length=1, max_length=4000)


class ReviewNoteCreate(NoteRequest):
    note: str = Field(min_length=1, max_length=4000)


class ReviewCaseRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    patient_id: UUID
    created_by: UUID | None
    assigned_reviewer_id: UUID | None
    assigned_care_manager_id: UUID | None
    orchestration_run_id: UUID | None
    prediction_id: UUID | None
    status: str
    title: str
    summary: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class ReviewActionRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    review_case_id: UUID
    actor_id: UUID | None
    action: str
    from_status: str | None
    to_status: str | None
    note: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


class CareGapCreate(MeaningfulText):
    patient_id: UUID
    review_case_id: UUID | None = None
    category: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=4000)
    evidence_type: str = Field(min_length=1, max_length=60)
    evidence_ref: str = Field(min_length=1, max_length=160)
    recommended_actions: list[str] = Field(min_length=1, max_length=10)
    follow_up_at: datetime | None = None


class CareGapUpdate(MeaningfulText):
    status: CareGapStatus | None = None
    assigned_to: UUID | None = None
    follow_up_at: datetime | None = None
    recommended_actions: list[str] | None = Field(default=None, min_length=1, max_length=10)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator('recommended_actions')
    @classmethod
    def reject_explicit_null_actions(cls, value):
        # Omission means no change; explicit null would violate the read contract.
        if value is None:
            raise ValueError('Recommended actions cannot be null')
        return value


class CareGapRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    patient_id: UUID
    review_case_id: UUID | None
    created_by: UUID | None
    assigned_to: UUID | None
    category: str
    description: str
    evidence_type: str
    evidence_ref: str
    recommended_actions: list[str]
    status: str
    approval_status: str
    approved_by: UUID | None
    approved_at: datetime | None
    follow_up_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CareGapActionRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    care_gap_id: UUID
    actor_id: UUID | None
    action: str
    note: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


class InterventionCreate(MeaningfulText):
    description: str = Field(min_length=1, max_length=2000)


class InterventionDecision(NoteRequest):
    decision: Literal["APPROVED", "REJECTED"]
    note: str = Field(min_length=1, max_length=2000)


class InterventionCompletion(NoteRequest):
    note: str = Field(min_length=1, max_length=2000)


class InterventionRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    care_gap_id: UUID
    created_by: UUID | None
    approved_by: UUID | None
    completed_by: UUID | None
    kind: str
    description: str
    status: str
    approval_note: str | None
    completion_note: str | None
    approved_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class DriftCheckRequest(BaseModel):
    dataset_version_id: UUID
    feature_name: str = Field(min_length=1, max_length=100)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    model_version_id: UUID | None = None

