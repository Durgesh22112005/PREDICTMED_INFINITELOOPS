"""Patient, diagnosis, and patient history API contracts."""

from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator


class PatientCreate(BaseModel):
    patient_reference: str = Field(min_length=1, max_length=100)
    age: int = Field(ge=0, le=130)
    sex: str = Field(min_length=1, max_length=30)
    ckd_stage: str | None = Field(default=None, max_length=10)


class PatientUpdate(BaseModel):
    age: int | None = Field(default=None, ge=0, le=130)
    sex: str | None = Field(default=None, min_length=1, max_length=30)
    ckd_stage: str | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def validate_patch_fields(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one patient field to update")
        if any(getattr(self, field) is None for field in self.model_fields_set if field != "ckd_stage"):
            raise ValueError("Patient age and sex cannot be null")
        return self


class PatientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_reference: str
    age: int
    sex: str
    ckd_stage: str | None
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_timestamps_as_utc(self, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class DiagnosisCreate(BaseModel):
    code: str | None = Field(default=None, max_length=50)
    description: str = Field(min_length=1, max_length=2000)
    diagnosed_at: datetime | None = None
    source: str | None = Field(default=None, max_length=200)


class DiagnosisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str | None
    description: str
    diagnosed_at: datetime | None
    source: str | None
    created_at: datetime

    @field_serializer("diagnosed_at", "created_at")
    def serialize_diagnosis_timestamps_as_utc(self, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class PatientPage(BaseModel):
    items: list[PatientRead]
    total: int
    page: int
    page_size: int
    pages: int


class PatientHistory(BaseModel):
    patient: PatientRead
    diagnoses: list[DiagnosisRead]
    lab_results: list["LabResultRead"]


class PatientAssignmentCreate(BaseModel):
    user_id: UUID


class PatientAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    user_id: UUID
    assigned_by_id: UUID | None
    is_active: bool
    assigned_at: datetime
    revoked_at: datetime | None


from app.schemas.labs import LabResultRead  # noqa: E402

PatientHistory.model_rebuild()
