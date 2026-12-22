"""Supported laboratory names, unit checks, and UTC parsing."""

from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation

import pandas as pd

_TEST_ALIASES = {
    "egfr": "eGFR",
    "estimated glomerular filtration rate": "eGFR",
    "serum creatinine": "serum_creatinine",
    "creatinine": "serum_creatinine",
    "serum_creatinine": "serum_creatinine",
    "bun": "BUN",
    "blood urea nitrogen": "BUN",
    "uacr": "UACR",
    "acr": "UACR",
    "urine albumin-to-creatinine ratio": "UACR",
    "potassium": "potassium",
    "sodium": "sodium",
    "bicarbonate": "bicarbonate",
    "serum albumin": "serum_albumin",
    "albumin": "serum_albumin",
    "hemoglobin": "hemoglobin",
    "phosphorus": "phosphorus",
    "calcium": "calcium",
    "cystatin c": "cystatin_c",
}

_ALLOWED_UNITS = {
    "eGFR": {"ml/min/1.73m2", "ml/min/1.73 m2", "ml/min/1.73m²", "ml/min/1.73 m²"},
    "serum_creatinine": {"mg/dl", "umol/l", "µmol/l", "μmol/l"},
    "BUN": {"mg/dl", "mmol/l"},
    "UACR": {"mg/g", "mg/mmol"},
    "potassium": {"mmol/l", "meq/l"},
    "sodium": {"mmol/l", "meq/l"},
    "bicarbonate": {"mmol/l", "meq/l"},
    "serum_albumin": {"g/dl", "g/l"},
    "hemoglobin": {"g/dl", "g/l"},
    "phosphorus": {"mg/dl", "mmol/l"},
    "calcium": {"mg/dl", "mmol/l"},
    "cystatin_c": {"mg/l"},
}


def normalize_test_name(value: str) -> str:
    canonical = _TEST_ALIASES.get(value.strip().casefold())
    if not canonical:
        raise ValueError(f"Unsupported test_name: {value}")
    return canonical


def validate_unit(test_name: str, unit: str) -> None:
    normalized = " ".join(unit.strip().casefold().split())
    if normalized not in _ALLOWED_UNITS[test_name]:
        raise ValueError(f"Unit '{unit}' is not supported for {test_name}")


def parse_positive_decimal(value: str | int | float | Decimal) -> Decimal:
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("test_value must be a valid number") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError("test_value must be a finite positive number")
    if parsed >= Decimal("1000000000") or parsed.as_tuple().exponent < -5 or len(parsed.as_tuple().digits) > 14:
        raise ValueError("test_value exceeds supported precision")
    return parsed


def parse_observed_at(value: str | datetime | date) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    else:
        raw = str(value).strip()
        if not raw:
            raise ValueError("observed_at is required")
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                date_value = date.fromisoformat(raw)
                parsed = datetime.combine(date_value, time.min)
            except ValueError:
                try:
                    stamp = pd.to_datetime(raw, errors="raise")
                    parsed = stamp.to_pydatetime()
                except (TypeError, ValueError) as exc:
                    raise ValueError("observed_at must be a valid ISO date or timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
