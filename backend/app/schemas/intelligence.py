"""API schemas for Phase 2 management and intelligence endpoints."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.schemas.common import UTCRead

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ValidationRunRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    scope: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    records_checked: int
    issues_found: int
    validation_status: str
    data_quality_score: float | None
    missing_data_summary: dict[str, Any]
    duplicate_summary: dict[str, Any]
    unit_validation_summary: dict[str, Any]
    freshness_status: str


class ValidationIssueRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    run_id: UUID
    lab_result_id: UUID
    category: str
    code: str
    severity: str
    message: str
    details: dict[str, Any]
    status: str
    created_at: datetime


class QuarantineRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lab_result_id: UUID
    reason: str
    status: str
    revalidated_at: datetime | None
    correction_provenance: dict[str, Any]


class ObservationCorrection(BaseModel):
    test_name: str = Field(min_length=1, max_length=100)
    test_value: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=40)
    observed_at: str = Field(min_length=1, max_length=100)


class QuarantineCorrectionRead(QuarantineRead):
    corrected_by: UUID | None


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    version: str = Field(min_length=1, max_length=40)
    config: dict[str, Any] = Field(default_factory=dict)
    label_definition: str | None = Field(default=None, max_length=2000)
    horizon_days: int | None = Field(default=None, ge=1, le=3650)
    label_verification_status: Literal["verified", "unverified"] = "unverified"

    @field_validator('config')
    @classmethod
    def metadata_cannot_register_files(cls, value):
        if {'storage_path', 'source_sha256'} & value.keys():
            raise ValueError('Upload a CSV to register dataset files; metadata cannot set storage paths')
        return value


class DatasetRead(UTCRead):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    version: str
    config: dict[str, Any]
    label_definition: str | None
    horizon_days: int | None
    label_verification_status: str
    status: str
    created_at: datetime


class DatasetImportRead(DatasetRead):
    quality_report: dict[str, Any]


class ModelTrainRequest(BaseModel):
    dataset_version_id: UUID | None = None
    algorithm: str = Field(default="logistic_regression", pattern="^(logistic_regression|random_forest|compare)$")


class PredictionRequest(BaseModel):
    patient_id: UUID



class ModelApproval(BaseModel):
    model_version_id: UUID
    note: str = Field(min_length=10, max_length=2000)
