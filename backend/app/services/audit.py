"""Small helper for structured audit events."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.user import User
from app.core.correlation import get_correlation_id


def write_audit(
    db: Session,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: UUID | str,
    description: str | None = None,
    metadata: dict | None = None,
    correlation_id: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            description=description,
            correlation_id=correlation_id or get_correlation_id(),
            metadata_json=metadata or {},
        )
    )
