"""Explicit approved model selection."""
from alembic import op
import sqlalchemy as sa
revision = "0010_approved_model"
down_revision = "0009_patient_assignments"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("model_deployments", sa.Column("slot", sa.String(40), primary_key=True), sa.Column("model_version_id", sa.Uuid(), sa.ForeignKey("model_versions.id"), nullable=False), sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False), sa.Column("note", sa.Text(), nullable=False), sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))

def downgrade():
    op.drop_table("model_deployments")
