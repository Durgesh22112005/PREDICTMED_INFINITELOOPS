"""Domain enums for the initial schema."""

from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "ADMIN"
    CLINICAL_REVIEWER = "CLINICAL_REVIEWER"
    CARE_MANAGER = "CARE_MANAGER"
    DATA_ANALYST = "DATA_ANALYST"
