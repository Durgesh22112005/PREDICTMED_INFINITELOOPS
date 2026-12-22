"""Transparent longitudinal CKD features; no clinical thresholds or labels."""

from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean, pstdev
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.lab_result import LabResult
from app.models.patient import Patient
from app.models.intelligence import FeatureDefinition, PatientFeature, QuarantinedRecord
from app.models.user import User
from app.services.audit import write_audit

FEATURE_VERSION = "1.1"
ANALYTES = {"eGFR": "egfr", "serum_creatinine": "creatinine", "BUN": "bun", "UACR": "uacr"}


def _definition(analyte: str, suffix: str) -> str:
    label = {"eGFR": "eGFR", "serum_creatinine": "serum creatinine", "BUN": "BUN", "UACR": "UACR"}[analyte]
    definitions = {
        "measurement_count": f"Count of source-preserved {label} observations.",
        "latest": f"Latest {label} value in the observed unit.",
        "previous": f"Previous chronologically ordered {label} value in the same unit.",
        "recent_change": f"Latest minus previous {label} value, only when units match.",
        "baseline_deviation": f"Latest minus earliest {label} value, only when units match.",
        "slope_per_year": f"Least-squares {label} change per 365.25 days, only when units match.",
        "variability": f"Population standard deviation of same-unit {label} observations.",
        "mean_interval_days": f"Mean elapsed days between chronologically ordered {label} observations.",
        "max_gap_days": f"Largest elapsed gap in days between {label} observations.",
        "observation_frequency_per_year": f"Observed intervals per 365.25 days for {label}.",
        "days_since_latest": f"Elapsed days since latest {label} observation at calculation time.",
    }
    return definitions[suffix]


def derive_patient_features(db: Session, patient_id: UUID, actor_id: UUID | None = None) -> dict:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise LookupError("Patient not found")
    rows = list(db.scalars(select(LabResult).where(LabResult.patient_id == patient_id, ~select(QuarantinedRecord.id).where(QuarantinedRecord.lab_result_id == LabResult.id, QuarantinedRecord.status != "released_after_revalidation").exists()).order_by(LabResult.observed_at, LabResult.id)))
    grouped: dict[str, list[LabResult]] = defaultdict(list)
    for row in rows:
        if row.test_name in ANALYTES:
            grouped[row.test_name].append(row)
    out: dict[str, dict] = {}
    for analyte, prefix in ANALYTES.items():
        series = grouped[analyte]
        same_unit = bool(series) and len({x.unit.casefold() for x in series}) == 1
        dates = [_utc(x.observed_at) for x in series]
        values = [float(x.test_value) for x in series] if same_unit else []
        refs = [str(x.id) for x in series]
        gaps = [(b - a).total_seconds() / 86400 for a, b in zip(dates, dates[1:])]
        base = f"{prefix}_"
        _put(out, base + "measurement_count", len(series), "available", refs)
        if not series:
            continue
        latest_age = max(0.0, (datetime.now(timezone.utc) - dates[-1]).total_seconds() / 86400)
        _put(out, base + "days_since_latest", round(latest_age, 3), "available", [refs[-1]])
        if not same_unit:
            for suffix in ("latest", "previous", "recent_change", "baseline_deviation", "slope_per_year", "variability", "mean_interval_days", "max_gap_days", "observation_frequency_per_year"):
                _put(out, base + suffix, None, "MIXED_UNITS", refs)
            continue
        _put(out, base + "latest", values[-1], "available", [refs[-1]])
        has_previous = len(values) >= 2
        _put(out, base + "previous", values[-2] if has_previous else None, "available" if has_previous else "INSUFFICIENT_HISTORY", refs[-2:] if has_previous else refs)
        _put(out, base + "recent_change", values[-1] - values[-2] if has_previous else None, "available" if has_previous else "INSUFFICIENT_HISTORY", refs[-2:] if has_previous else refs)
        _put(out, base + "baseline_deviation", values[-1] - values[0] if has_previous else None, "available" if has_previous else "INSUFFICIENT_HISTORY", refs)
        slope = _slope(values, dates)
        _put(out, base + "slope_per_year", slope, "available" if slope is not None else "INSUFFICIENT_HISTORY", refs)
        _put(out, base + "variability", pstdev(values) if has_previous else None, "available" if has_previous else "INSUFFICIENT_HISTORY", refs)
        _put(out, base + "mean_interval_days", mean(gaps) if gaps else None, "available" if gaps else "INSUFFICIENT_HISTORY", refs)
        _put(out, base + "max_gap_days", max(gaps) if gaps else None, "available" if gaps else "INSUFFICIENT_HISTORY", refs)
        duration = (dates[-1] - dates[0]).total_seconds() / 86400 if has_previous else 0
        frequency = (len(values) - 1) * 365.25 / duration if duration > 0 else None
        _put(out, base + "observation_frequency_per_year", frequency, "available" if frequency is not None else "INSUFFICIENT_HISTORY", refs)

    db_features: dict[str, tuple[str, str]] = {}
    for analyte, prefix in ANALYTES.items():
        for suffix in ("measurement_count", "latest", "previous", "recent_change", "baseline_deviation", "slope_per_year", "variability", "mean_interval_days", "max_gap_days", "observation_frequency_per_year", "days_since_latest"):
            name = prefix + "_" + suffix
            db_features[name] = (analyte, suffix)
    generated_rows = []
    for name, (analyte, suffix) in db_features.items():
        definition = db.scalar(select(FeatureDefinition).where(FeatureDefinition.name == name))
        if definition is None:
            db.add(FeatureDefinition(name=name, version=FEATURE_VERSION, definition=_definition(analyte, suffix)))
        feature = out.get(name)
        if feature is not None:
            row = PatientFeature(patient_id=patient_id, feature_name=name, value=feature["value"], status=feature["status"], definition_version=FEATURE_VERSION, source_lab_ids=feature["source_lab_ids"])
            db.add(row)
            generated_rows.append(row)
    write_audit(db, actor=db.get(User, actor_id) if actor_id else None, action="intelligence.features_generated", entity_type="patient",
                entity_id=patient_id, metadata={"feature_version": FEATURE_VERSION, "feature_count": len(out)})
    db.commit()
    return {"patient_id": str(patient_id), "features": out, "definition_version": FEATURE_VERSION, "generation_references": [f"patient_feature:{row.id}" for row in generated_rows],
            "note": "Unresolved quarantined observations are excluded. Descriptive features only; trends require same-unit observations and are not a clinical assessment or risk prediction."}


def _put(target: dict, name: str, value, status: str, refs: list[str]) -> None:
    target[name] = {"value": value, "status": status, "source_lab_ids": refs}


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _slope(values: list[float], dates: list[datetime]) -> float | None:
    if len(values) < 2:
        return None
    start = dates[0]
    x = [(date - start).total_seconds() / 86400 for date in dates]
    center_x, center_y = mean(x), mean(values)
    denominator = sum((item - center_x) ** 2 for item in x)
    if denominator == 0:
        return None
    return sum((a - center_x) * (b - center_y) for a, b in zip(x, values)) / denominator * 365.25
