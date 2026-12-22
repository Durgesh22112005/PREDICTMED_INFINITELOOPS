"""Consistent UTC timestamps across supported database engines."""
from datetime import datetime, timezone

from pydantic import BaseModel, field_serializer


def as_utc(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return value


class UTCRead(BaseModel):
    @field_serializer('*', check_fields=False)
    def serialize_datetime(self, value):
        return as_utc(value)
