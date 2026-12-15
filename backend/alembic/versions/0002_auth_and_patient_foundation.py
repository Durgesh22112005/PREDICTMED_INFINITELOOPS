"""Add Phase 1 identity, patient history, and ingestion provenance tables.

The upgrade is additive: it retains existing users, patients, lab results,
and audit records while widening the supported user role check.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase1_core"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("user_role", type_="check")
        batch.create_check_constraint(
            "user_role",
            "role IN ('ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER', 'DATA_ANALYST')",
        )
        batch.add_column(sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False))

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("jti", sa.String(length=36), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("jti"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_user_active", "user_sessions", ["user_id", "revoked_at"])

    op.create_table(
        "diagnoses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("diagnosed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_diagnoses_patient_date", "diagnoses", ["patient_id", "diagnosed_at"])

    op.create_table(
        "data_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "source_type", name="uq_data_sources_name_type"),
    )

    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("data_source_id", sa.Uuid(), nullable=False),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("total_records", sa.Integer(), nullable=False),
        sa.Column("accepted_records", sa.Integer(), nullable=False),
        sa.Column("failed_records", sa.Integer(), nullable=False),
        sa.Column("error_report", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('PROCESSING', 'COMPLETED', 'COMPLETED_WITH_ERRORS', 'FAILED')", name="ck_ingestion_batches_status"),
        sa.CheckConstraint("total_records >= 0 AND accepted_records >= 0 AND failed_records >= 0", name="ck_ingestion_batches_counts"),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["initiated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ingestion_batches_created_status", "ingestion_batches", ["created_at", "status"])

    with op.batch_alter_table("lab_results") as batch:
        batch.add_column(sa.Column("original_test_name", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("original_value", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("original_unit", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("original_observed_at", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("data_source_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("ingestion_batch_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_lab_results_data_source", "data_sources", ["data_source_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key("fk_lab_results_ingestion_batch", "ingestion_batches", ["ingestion_batch_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_lab_results_data_source_id", "lab_results", ["data_source_id"])
    op.create_index("ix_lab_results_ingestion_batch_id", "lab_results", ["ingestion_batch_id"])
    op.execute(
        "UPDATE lab_results SET "
        "original_test_name = test_name, "
        "original_value = CAST(test_value AS VARCHAR(100)), "
        "original_unit = unit, "
        "original_observed_at = CAST(observed_at AS VARCHAR(100)) "
        "WHERE original_value IS NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_lab_results_ingestion_batch_id", table_name="lab_results")
    op.drop_index("ix_lab_results_data_source_id", table_name="lab_results")
    with op.batch_alter_table("lab_results") as batch:
        batch.drop_constraint("fk_lab_results_ingestion_batch", type_="foreignkey")
        batch.drop_constraint("fk_lab_results_data_source", type_="foreignkey")
        batch.drop_column("ingestion_batch_id")
        batch.drop_column("data_source_id")
        batch.drop_column("original_observed_at")
        batch.drop_column("original_unit")
        batch.drop_column("original_value")
        batch.drop_column("original_test_name")
    op.drop_index("ix_ingestion_batches_created_status", table_name="ingestion_batches")
    op.drop_table("ingestion_batches")
    op.drop_table("data_sources")
    op.drop_index("ix_diagnoses_patient_date", table_name="diagnoses")
    op.drop_table("diagnoses")
    op.drop_index("ix_user_sessions_user_active", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("auth_version")
        batch.drop_constraint("user_role", type_="check")
        batch.create_check_constraint(
            "user_role", "role IN ('ADMIN', 'CLINICAL_REVIEWER', 'CARE_MANAGER')"
        )
