"""Add explicit patient-to-user assignments for patient-level authorization."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_patient_assignments"
down_revision: Union[str, None] = "0008_phase4_governance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "patient_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("patient_id", "user_id", name="uq_patient_assignments_patient_user"),
    )
    op.create_index("ix_patient_assignments_user_active", "patient_assignments", ["user_id", "is_active"])
    op.create_index("ix_patient_assignments_patient_active", "patient_assignments", ["patient_id", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_patient_assignments_patient_active", table_name="patient_assignments")
    op.drop_index("ix_patient_assignments_user_active", table_name="patient_assignments")
    op.drop_table("patient_assignments")
