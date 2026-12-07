"""Structured request and response schemas for deterministic agents."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentRunRequest(BaseModel):
    patient_id: UUID
    validation_run_id: UUID | None = None
    prediction_id: UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class AgentResult(BaseModel):
    status: str
    summary: str
    findings: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class OrchestrationRequest(BaseModel):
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


class AgentExecutionRead(BaseModel):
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

