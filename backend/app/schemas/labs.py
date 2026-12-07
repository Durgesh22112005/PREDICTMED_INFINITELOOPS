"""Laboratory observation and ingestion API contracts."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class LabObservationCreate(BaseModel):
    patient_id: UUID
    test_name: str = Field(min_length=1, max_length=100)
    test_value: Decimal = Field(gt=0, max_digits=14, decimal_places=5)
    unit: str = Field(min_length=1, max_length=40)
    observed_at: datetime
    source: str = Field(min_length=1, max_length=200)


class LabResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    test_name: str
    test_value: Decimal
    unit: str
    observed_at: datetime
    source: str
    original_test_name: str | None
    original_value: str | None
    original_unit: str | None
    original_observed_at: str | None
    data_source_id: UUID | None
    ingestion_batch_id: UUID | None
    created_at: datetime

    @field_serializer("observed_at", "created_at")
    def serialize_timestamps_as_utc(self, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class LabResultPage(BaseModel):
    items: list[LabResultRead]
    total: int
    page: int
    page_size: int
    pages: int


class IngestionBatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    data_source_id: UUID
    initiated_by: UUID
    file_name: str
    status: Literal["PROCESSING", "COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED"]
    total_records: int
    accepted_records: int
    failed_records: int
    error_report: list[dict] | None
    created_at: datetime
    completed_at: datetime | None

    @field_serializer("created_at", "completed_at")
    def serialize_batch_timestamps_as_utc(self, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class IngestionBatchPage(BaseModel):
    items: list[IngestionBatchRead]
    total: int
    page: int
    page_size: int
    pages: int
