"""Ensure dataset names and versions are unique."""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import inspect

revision: str = "0006_dataset_version_unique"
down_revision: Union[str, None] = "0005_quarantine_correction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    existing = inspect(op.get_bind()).get_unique_constraints("dataset_versions")
    if not any(set(item.get("column_names") or []) == {"name", "version"} for item in existing):
        with op.batch_alter_table("dataset_versions") as batch:
            batch.create_unique_constraint("uq_dataset_versions_name_version", ["name", "version"])


def downgrade() -> None:
    # Keep the uniqueness guard to avoid reintroducing ambiguous dataset versions.
    pass
