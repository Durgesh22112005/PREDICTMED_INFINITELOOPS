"""Track non-destructive quarantined observation corrections."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0005_quarantine_correction"
down_revision: Union[str, None] = "0004_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = {column["name"] for column in inspect(bind).get_columns("quarantined_records")}
    with op.batch_alter_table("quarantined_records") as batch:
        if "corrected_by" not in existing:
            batch.add_column(sa.Column("corrected_by", sa.Uuid(), nullable=True))
            batch.create_foreign_key("fk_quarantined_records_corrected_by_users", "users", ["corrected_by"], ["id"], ondelete="SET NULL")
        if "correction_provenance" not in existing:
            batch.add_column(sa.Column("correction_provenance", sa.JSON(), nullable=True))
    op.execute("UPDATE quarantined_records SET correction_provenance = '{}' WHERE correction_provenance IS NULL")
    with op.batch_alter_table("quarantined_records") as batch:
        batch.alter_column("correction_provenance", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    # Retain correction history on downgrade to avoid destroying audit data.
    pass
