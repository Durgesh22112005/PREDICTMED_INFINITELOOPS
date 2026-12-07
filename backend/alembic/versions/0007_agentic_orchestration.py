"""Add deterministic agent and orchestration history."""

from typing import Sequence, Union

from alembic import op

from app.core.database import Base
from app.models import AgentDecision, AgentDefinition, AgentEvidence, AgentExecution, AgentStep, OrchestrationRun  # noqa: F401

revision: str = "0007_agentic_orchestration"
down_revision: Union[str, None] = "0006_dataset_version_unique"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    for name in ("agent_definitions", "orchestration_runs", "agent_executions", "agent_steps", "agent_evidence", "agent_decisions"):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    # Preserve review and execution audit history if a downgrade is requested.
    pass
