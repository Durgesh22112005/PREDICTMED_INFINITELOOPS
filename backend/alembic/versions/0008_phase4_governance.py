"""Add review, care coordination, monitoring, and audit correlation metadata."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

from app.core.database import Base
from app.models import CareGap, CareGapAction, DriftEvent, Intervention, ReviewAction, ReviewCase  # noqa: F401

revision: str = "0008_phase4_governance"
down_revision: Union[str, None] = "0007_agentic_orchestration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("audit_logs")}
    with op.batch_alter_table("audit_logs") as batch:
        if "correlation_id" not in columns:
            batch.add_column(sa.Column("correlation_id", sa.String(length=120), nullable=True))
            batch.create_index("ix_audit_logs_correlation_id", ["correlation_id"])
        if "metadata_json" not in columns:
            batch.add_column(sa.Column("metadata_json", sa.JSON(), nullable=True))
    op.execute("UPDATE audit_logs SET metadata_json = '{}' WHERE metadata_json IS NULL")
    with op.batch_alter_table("audit_logs") as batch:
        batch.alter_column("metadata_json", existing_type=sa.JSON(), nullable=False)
    for name in ("review_cases", "review_actions", "care_gaps", "care_gap_actions", "interventions", "drift_events"):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    # Governance and audit history are retained on downgrade.
    pass
