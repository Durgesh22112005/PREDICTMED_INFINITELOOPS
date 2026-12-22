"""Add explicit review coordination ownership without changing existing records."""
from alembic import op
import sqlalchemy as sa

revision = "0012_review_coordination"
down_revision = "0011_validation_scope"
branch_labels = None
depends_on = None


def upgrade():
    # Earlier repository migrations create tables from current model metadata.
    # Fresh installations may therefore already contain this additive column.
    if "assigned_care_manager_id" in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("review_cases")}:
        return
    with op.batch_alter_table("review_cases") as batch:
        batch.add_column(sa.Column("assigned_care_manager_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_review_coordination_user", "users", ["assigned_care_manager_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_review_cases_assigned_care_manager_id", ["assigned_care_manager_id"])


def downgrade():
    with op.batch_alter_table("review_cases") as batch:
        batch.drop_index("ix_review_cases_assigned_care_manager_id")
        batch.drop_constraint("fk_review_coordination_user", type_="foreignkey")
        batch.drop_column("assigned_care_manager_id")
