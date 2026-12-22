"""TrustGuard, feature, dataset, model, and prediction records."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ValidationRun(Base):
    __tablename__ = "validation_runs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    scope: Mapped[str] = mapped_column(String(80), nullable=False, default="all")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    records_checked: Mapped[int] = mapped_column(default=0, nullable=False)
    issues_found: Mapped[int] = mapped_column(default=0, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(40), nullable=False, default="INSUFFICIENT_DATA")
    data_quality_score: Mapped[float | None] = mapped_column()
    missing_data_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    duplicate_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    unit_validation_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    freshness_status: Mapped[str] = mapped_column(String(40), nullable=False, default="NOT_CONFIGURED")
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    __table_args__ = (Index("ix_validation_issues_lab_status", "lab_result_id", "status"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"), nullable=False)
    lab_result_id: Mapped[UUID] = mapped_column(ForeignKey("lab_results.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)  # data_entry | clinical_review
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class DataQualityReport(Base):
    __tablename__ = "data_quality_reports"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"), nullable=False, unique=True)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class QuarantinedRecord(Base):
    __tablename__ = "quarantined_records"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    lab_result_id: Mapped[UUID] = mapped_column(ForeignKey("lab_results.id", ondelete="CASCADE"), nullable=False, unique=True)
    issue_id: Mapped[UUID | None] = mapped_column(ForeignKey("validation_issues.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="quarantined")
    revalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    correction_provenance: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FeatureDefinition(Base):
    __tablename__ = "feature_definitions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    units: Mapped[str | None] = mapped_column(String(80))


class PatientFeature(Base):
    __tablename__ = "patient_features"
    __table_args__ = (Index("ix_patient_features_patient_feature", "patient_id", "feature_name"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    feature_name: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[float | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="available")
    definition_version: Mapped[str] = mapped_column(String(40), nullable=False)
    source_lab_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_dataset_versions_name_version"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    label_definition: Mapped[str | None] = mapped_column(Text)
    horizon_days: Mapped[int | None] = mapped_column()
    label_verification_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unverified")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="not_configured")
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="SET NULL"))
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="not_trained")
    artifact_path: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    model_version_id: Mapped[UUID] = mapped_column(ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    split_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (Index("ix_predictions_patient_created", "patient_id", "created_at"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    model_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PredictionEvidence(Base):
    __tablename__ = "prediction_evidence"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    prediction_id: Mapped[UUID] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False)
    feature_name: Mapped[str] = mapped_column(String(100), nullable=False)
    feature_value: Mapped[float | None] = mapped_column()
    source_lab_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class Explanation(Base):
    __tablename__ = "explanations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    prediction_id: Mapped[UUID] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="EXPLANATION_UNAVAILABLE")
    method: Mapped[str | None] = mapped_column(String(80))
    values: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class ModelDeployment(Base):
    __tablename__ = "model_deployments"
    slot: Mapped[str] = mapped_column(String(40), primary_key=True)
    model_version_id: Mapped[UUID] = mapped_column(ForeignKey("model_versions.id"), nullable=False)
    approved_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
