"""Populate provenance fields for Week 1 observations without altering values."""

from typing import Sequence, Union

from alembic import op

revision: str = "0003_backfill_lab_provenance"
down_revision: Union[str, None] = "0002_phase1_core"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE lab_results SET "
        "original_test_name = test_name, "
        "original_value = CAST(test_value AS VARCHAR(100)), "
        "original_unit = unit, "
        "original_observed_at = CAST(observed_at AS VARCHAR(100)) "
        "WHERE original_value IS NULL"
    )


def downgrade() -> None:
    # Backfilled values are retained because they are useful provenance.
    pass
