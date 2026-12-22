"""Allow dataset-prefixed UUID validation scopes."""
from alembic import op
import sqlalchemy as sa

revision = "0011_validation_scope"
down_revision = "0010_approved_model"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("validation_runs") as batch:
        batch.alter_column("scope", existing_type=sa.String(40), type_=sa.String(80), existing_nullable=False)


def downgrade():
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM validation_runs WHERE length(scope) > 40")).scalar():
        raise RuntimeError("Cannot narrow validation scopes while dataset references exceed 40 characters")
    with op.batch_alter_table("validation_runs") as batch:
        batch.alter_column("scope", existing_type=sa.String(80), type_=sa.String(40), existing_nullable=False)
