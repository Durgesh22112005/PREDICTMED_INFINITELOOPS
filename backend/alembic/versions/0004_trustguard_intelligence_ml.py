"""Additive TrustGuard, feature, dataset, model, and prediction tables.

Revision ID: 0004_phase2
Revises: 0003_backfill_lab_provenance
"""
from typing import Sequence, Union

from alembic import op

from app.core.database import Base
from app.models import (  # noqa: F401
    DataQualityReport, DatasetVersion, Explanation, FeatureDefinition,
    ModelEvaluation, ModelVersion, PatientFeature, Prediction,
    PredictionEvidence, QuarantinedRecord, ValidationIssue, ValidationRun,
)

revision: str = "0004_phase2"
down_revision: Union[str, None] = "0003_backfill_lab_provenance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    for name in (
        "validation_runs", "validation_issues", "data_quality_reports",
        "quarantined_records", "feature_definitions", "patient_features",
        "dataset_versions", "model_versions", "model_evaluations",
        "predictions", "prediction_evidence", "explanations",
    ):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    # Phase 2 records may contain review history or evaluation provenance.
    # Keep them on downgrade rather than deleting user data.
    pass
