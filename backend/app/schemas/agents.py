"""Structured request and response schemas for deterministic agents."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from app.schemas.common import UTCRead

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentRequest(BaseModel):
    @field_validator('idempotency_key', check_fields=False)
    @classmethod
    def valid_key(cls, value):
        if value is not None and not value.strip():
            raise ValueError('Idempotency key cannot be blank')
        return value.strip() if value is not None else None




class AgentRunRequest(AgentRequest):
    patient_id: UUID
    validation_run_id: UUID | None = None
    prediction_id: UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class AgentResult(BaseModel):
    human_review_required: Literal[True] = True
    status: str
    summary: str
    findings: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class OrchestrationRequest(AgentRequest):
    patient_id: UUID
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class AgentDefinitionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    name: str
    responsibility: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    is_active: bool


class AgentExecutionRead(UTCRead):
    human_review_required: Literal[True] = True
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    agent_id: UUID
    patient_id: UUID
    orchestration_run_id: UUID | None
    status: str
    input_data: dict[str, Any]
    output_data: dict[str, Any]
    error_details: dict[str, Any]
    retryable: bool
    attempt_count: int
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None


class AgentEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    agent_execution_id: UUID
    evidence_type: str
    evidence_ref: str
    details: dict[str, Any]



class OrchestrationStepRead(UTCRead):
    id: UUID
    order: int
    code: str
    status: str
    dependencies: list[str]
    reason: str | None
    agent_execution_id: UUID | None
    evidence_refs: list[str]
    duration_ms: int | None
    started_at: datetime | None
    completed_at: datetime | None


class OrchestrationRead(UTCRead):
    id: UUID
    patient_id: UUID
    patient_reference: str | None = None
    status: str
    workflow_version: str
    summary: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    human_review_required: Literal[True] = True
    steps: list[OrchestrationStepRead] = Field(default_factory=list)
    decision: dict[str, Any] | None = None
